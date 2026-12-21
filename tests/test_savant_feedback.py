from copy import deepcopy
from datetime import datetime, timezone, timedelta
from urllib.parse import quote
from uuid import uuid4
import httpx
import pytest
from app.agent import engine
from app.savant import feedback, catalog
from test_agent_lab import CAT, plan
from test_admin_access import browser, PAYLOAD
from test_savant_integration import local_key

def sample():
    c=deepcopy(CAT)
    c['operations']['state']={'available':True,'method':'GET','path':feedback.TEMPLATE,'collection':{'method':'GET','path':feedback.COLLECTION}}
    c['operations']['batch_status']={'method':'GET','path':'/api/v1/actions/batch/{job_id}'}
    for d in c['devices']:
        d.update(category='light',profile='dimmer')
        d['state_read']={'available':True,'queryable':True,'feedback_mapped':True,'method':'GET','path':feedback.TEMPLATE.replace('{device_id}',quote(d['id'],safe='')),'properties':['power','brightness']}
        d['actions'].append('set_brightness')
    c['action_schemas']['set_brightness']={'contract_available':True,'value_required':True,'description':'Intensidade','value_schema':{'type':'integer','minimum':0,'maximum':100},'execution_modes':['individual','batch']}
    return c

def record(id='device-one',power='on',brightness=40,stamp=None,**kwargs):
    ts=(stamp or datetime.now(timezone.utc)).isoformat()
    return {'device_id':id,'queryable':True,'feedback_mapped':True,'feedback_received':True,'supported':True,'available':True,'connected':True,'source':'savant_host','physical_confirmation':False,'state':{'power':power,'brightness':brightness},'status':'reported','observed_at':ts,'observed_fields_at':{'brightness':ts,'power':ts},**kwargs}

def prepare(c,kind,*actions):
    p=plan(*actions);p['kind']=kind
    return engine.compile_plan(c,p,'pedido','req-1')[0]

def transport(monkeypatch,handler):
    real=httpx.Client
    monkeypatch.setattr(httpx,'Client',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    monkeypatch.setattr(engine.time,'sleep',lambda _:None)

def test_query_state_uses_get_only(monkeypatch):
    c=sample(); calls=[]
    def handler(r):
        calls.append((r.method,r.url.path))
        assert r.headers['authorization']=='Bearer token'
        return httpx.Response(200,json=record())
    transport(monkeypatch,handler)
    req=prepare(c,'state',('d1','read','null'))
    status,answer,rows=engine.dispatch_with_feedback('https://example.com','token',req,c,'Luz acesa?')
    assert status=='reply' and 'ligado' in answer and '40%' in answer
    assert calls==[('GET','/api/v1/devices/device-one/state')]
    assert rows[0]['status']=='reported'

def test_collection_filters_extraneous_devices(monkeypatch):
    c=sample()
    transport(monkeypatch,lambda r:httpx.Response(200,json={'devices':[record(),record('device-two'),record('other-tenant')]}))
    rows=feedback.read(c,'https://example.com','token',c['devices'])
    assert set(rows)=={'device-one','device-two'}

def test_no_feedback_is_not_off(monkeypatch):
    c=sample()
    row=record();row.update(status='no_feedback',available=False,feedback_received=False,state={'power':None})
    transport(monkeypatch,lambda r:httpx.Response(200,json=row))
    status,answer,details=engine.dispatch_with_feedback('https://example.com','token',prepare(c,'state',('d1','read','null')),c,'estado')
    assert 'sem feedback' in answer and 'desligado' not in answer
    assert details[0]['state']=={}

def test_catalog_path_injection_rejected():
    c=sample();c['devices'][0]['state_read']['path']='https://evil.example/'
    with pytest.raises(engine.AgentError):prepare(c,'state',('d1','read','null'))

def test_relative_reads_then_posts_once_then_reads(monkeypatch):
    c=sample(); calls=[]
    def handler(r):
        calls.append(r.method)
        if r.method=='GET':
            return httpx.Response(200,json=record(brightness=50 if 'POST' in calls else 40))
        import json
        assert json.loads(r.content)=={'action':'set_brightness','value':50}
        return httpx.Response(202,json={'accepted':True,'delivery':'sent_not_confirmed','action':'set_brightness'})
    transport(monkeypatch,handler)
    status,answer,rows=engine.dispatch_with_feedback('https://example.com','token',prepare(c,'relative_actions',('d1','set_brightness','10')),c,'aumenta 10')
    assert status=='accepted' and rows[0]['status']=='reported_match'
    assert calls==['GET','POST','GET'] and 'não confirmação física' in answer

def test_relative_missing_state_blocks_all(monkeypatch):
    c=sample(); calls=[]
    def handler(r):
        calls.append(r.method)
        return httpx.Response(200,json={'device_id':'device-one','status':'unsupported','available':False})
    transport(monkeypatch,handler)
    status,answer,_=engine.dispatch_with_feedback('https://example.com','token',prepare(c,'relative_actions',('d1','set_brightness','10')),c,'aumenta 10')
    assert status=='blocked' and calls==['GET'] and 'Nenhum comando enviado' in answer

@pytest.mark.parametrize('power,age,expected',[('off',0,'reported_mismatch'),('on',120,'previous'),('on',0,'reported_match')])
def test_after_individual_never_reposts(monkeypatch,power,age,expected):
    c=sample(); calls=[]
    def handler(r):
        calls.append(r.method)
        if r.method=='POST':return httpx.Response(202,json={'accepted':True,'delivery':'sent_not_confirmed','action':'turn_on'})
        return httpx.Response(200,json=record(power=power,stamp=datetime.now(timezone.utc)-timedelta(seconds=age)))
    transport(monkeypatch,handler)
    status,answer,rows=engine.dispatch_with_feedback('https://example.com','token',prepare(c,'actions',('d1','turn_on','null')),c,'ligar')
    assert status=='accepted' and rows[0]['status']==expected and calls.count('POST')==1

def test_pending_job_does_not_claim_feedback(monkeypatch):
    c=sample(); calls=[]
    def handler(r):
        calls.append((r.method,r.url.path))
        return httpx.Response(202 if r.method=='POST' else 200,json={'job_id':'a'*32,'state':'queued'})
    transport(monkeypatch,handler)
    status,answer,rows=engine.dispatch_with_feedback('https://example.com','token',prepare(c,'actions',('d1','turn_on','null'),('d2','turn_on','null')),c,'ligar')
    assert status=='accepted' and all(x['status']=='delivery_pending' for x in rows)
    assert len([x for x in calls if x[0]=='POST'])==1
    assert 'não foi confirmado' in answer and all('/state' not in x[1] for x in calls)

def test_latest_catalog_in_lab(browser,local_key,monkeypatch):
    c=sample();client,_=browser
    client.post('/admin/setup',json=PAYLOAD)
    cid=client.post('/admin/clients',json={'name':'Alpha','slug':'alpha','timezone':'UTC'}).json()['client']['id']
    client.post(f'/admin/clients/{cid}/savant',json={'base_url':'https://example.com','token':'savant-token'})
    monkeypatch.setattr(catalog,'fetch_catalog',lambda *a:c)
    assert client.post(f'/admin/clients/{cid}/savant/sync',json={}).status_code==200
    client.post('/admin/ai',json={'model':'test-model','effort':'low','api_key':'test-secret'})
    new=deepcopy(c);new['version']='v2';new['devices'][0]['name']='Nome novo'
    monkeypatch.setattr(catalog,'fetch_catalog',lambda *a:new)
    def fake_plan(key,model,effort,cat,message):
        assert cat['version']=='v2'
        p=plan(('d1','read','null'));p['kind']='state';return p,{}
    monkeypatch.setattr(engine,'model_plan',fake_plan)
    monkeypatch.setattr(feedback,'read',lambda *a:{'device-one':record()})
    from app.agent import response
    monkeypatch.setattr(response,'compose',lambda *a:a[7])
    r=client.post('/admin/lab/run',json={'request_id':str(uuid4()),'client_id':cid,'message':'Está ligado?'})
    assert r.status_code==200,r.text
    data=r.json();assert data['status']=='reply' and 'Nome novo' in data['reply'] and data['feedback'][0]['status']=='reported'

def test_scene_info_get_only(monkeypatch):
    c=sample()
    c['scenes']=[{'id':'scene-id','name':'Noite','enabled':True,'revision':1}]
    c['operations']['scenes']={'get':{'method':'GET','path':'/api/v1/scenes/{scene_id}'}}
    calls=[]
    def handler(r):
        calls.append(r.method)
        return httpx.Response(200,json={'id':'scene-id','name':'Noite','enabled':True,'actions':[{'device_id':'device-one','action':'turn_on'}],'schedules':[{'kind':'weekly','time':'19:00','days':[0,1]}]})
    transport(monkeypatch,handler)
    p={'kind':'scene_info','scene':'s1','reply':'','actions':[]}
    req,_=engine.compile_plan(c,p,'Detalhe a cena','id')
    status,answer,_=engine.dispatch_with_feedback('https://example.com','token',req,c,'Detalhe a cena')
    assert status=='reply' and 'Noite' in answer and '19:00' in answer and calls==['GET']

def test_legacy_dispatch_never_posts_internal_read(monkeypatch):
    c=sample()
    def handler(r):pytest.fail('Legacy dispatch must not call HTTP with a state plan')
    transport(monkeypatch,handler)
    assert engine.dispatch('https://example.com','token',list(prepare(c,'state',('d1','read','null'))))[0]=='blocked'

def test_shared_engine_dispatch_supports_state(monkeypatch):
    c=sample()
    def handler(r):
        assert r.method=='GET'
        return httpx.Response(200,json=record())
    transport(monkeypatch,handler)
    assert engine.dispatch('https://example.com','token',prepare(c,'state',('d1','read','null')))[0]=='reply'
