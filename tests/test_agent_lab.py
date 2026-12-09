from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from app.agent import engine
from app.agent.models import LabRun, AISettings
from app.savant import catalog
from app.savant.models import SavantIntegration
from test_admin_access import browser, PAYLOAD
from test_savant_integration import local_key

ACTION={'contract_available':True,'value_required':False,'value_schema':None,'execution_modes':['individual','batch'],'description':'Ligar'}
IND={'method':'POST','path':'/api/v1/devices/{device_id}/actions','body_schema':{'type':'object','required':['action'],'properties':{'action':{'type':'string'},'value':{}},'additionalProperties':False}}
BATCH={'method':'POST','path':'/api/v1/actions/batch','body_schema':{'type':'object','required':['request_id','actions'],'properties':{'request_id':{'type':'string'},'actions':{'type':'array','minItems':1,'maxItems':100}}}}
CAT={'schema_version':1,'version':'v1','rooms':[],'devices':[{'id':'device-one','name':'Luz','room_name':'Sala','actions':['turn_on','turn_off']},{'id':'device-two','name':'Luz 2','room_name':'Sala','actions':['turn_on']}],'scenes':[], 'action_schemas':{'turn_on':ACTION,'turn_off':ACTION},'operations':{'individual':IND,'batch':BATCH}}

def plan(*actions):
    return {'kind':'actions','reply':'','actions':[{'target':d,'action':a,'value_json':v} for d,a,v in actions],'scene':''}


def test_compile_single_and_batch():
    req,_=engine.compile_plan(CAT,plan(('d1','turn_on','null')),'Ligar luz','request-1')
    assert req==[('/api/v1/devices/device-one/actions',{'action':'turn_on'},'individual')]
    req,_=engine.compile_plan(CAT,plan(('d1','turn_on','null'),('d2','turn_on','null')),'Ligar luzes','request-1')
    assert req[0][0]=='/api/v1/actions/batch' and len(req[0][1]['actions'])==2


@pytest.mark.parametrize('bad',[plan(('d3','turn_on','null')),plan(('d1','nope','null')),plan(('d1','turn_on','20')),plan(('d1','turn_on','null'),('d1','turn_off','null')),plan(('d1','turn_on','null'),('d1','turn_on','null'))])
def test_invalid_plan(bad):
    with pytest.raises(engine.AgentError): engine.compile_plan(CAT,bad,'Ligar luz','request-1')


def test_lab_real_dispatch_contract_and_duplicate(browser,local_key,monkeypatch):
    client,factory=browser
    assert client.get('/admin/ai').status_code==401
    client.post('/admin/setup',json=PAYLOAD)
    cid=client.post('/admin/clients',json={'name':'Alpha','slug':'alpha','timezone':'UTC'}).json()['client']['id']
    client.post(f'/admin/clients/{cid}/savant',json={'base_url':'https://example.com','token':'savant-token'})
    monkeypatch.setattr(catalog,'fetch_catalog',lambda *a: CAT)
    assert client.post(f'/admin/clients/{cid}/savant/sync',json={}).status_code==200
    saved=client.post('/admin/ai',json={'model':'test-model','effort':'low','api_key':'test-secret'})
    assert saved.status_code==200 and 'test-secret' not in saved.text
    calls=[]
    def fake_model(key,model,effort,cat,message):
        assert key=='test-secret' and model=='test-model' and cat==CAT
        return plan(('d1','turn_on','null')),{'total_tokens':120}
    def fake_dispatch(url,token,req):
        assert url=='https://example.com' and token=='savant-token' and req[0][0]=='/api/v1/devices/device-one/actions'
        calls.append(req);return 'accepted','Encaminhado.'
    monkeypatch.setattr(engine,'model_plan',fake_model);monkeypatch.setattr(engine,'dispatch',fake_dispatch)
    body={'client_id':cid,'request_id':str(uuid4()),'message':'Acenda a luz'}
    assert client.post('/admin/lab/run',json=body,headers={'Origin':'https://evil.example'}).status_code==403
    r=client.post('/admin/lab/run',json=body);assert r.status_code==200,r.text
    assert r.json()['status']=='accepted' and r.json()['metrics']['total_tokens']==120 and not r.json()['physical_confirmation']
    assert client.post('/admin/lab/run',json=body).json()==r.json()
    assert len(calls)==1
    with factory() as db:
        assert db.get(AISettings,1).encrypted_key!='test-secret'
        assert db.get(LabRun,body['request_id']).status=='accepted'
    other=client.post('/admin/clients',json={'name':'Beta','slug':'beta','timezone':'UTC'}).json()['client']['id']
    assert client.post('/admin/lab/run',json={**body,'client_id':other}).status_code==409
    assert client.post('/admin/lab/run',json={**body,'client_id':other,'request_id':str(uuid4())}).status_code==422
    client.post('/admin/logout',json={})
    assert client.post('/admin/lab/run',json=body).status_code==401


def test_http_dispatch(monkeypatch):
    real=httpx.Client
    def handler(req):
        assert req.headers['authorization']=='Bearer token' and req.method=='POST'
        return httpx.Response(202,json={'accepted':True,'delivery':'sent_not_confirmed','action':'turn_on'})
    monkeypatch.setattr(engine.httpx,'Client',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    assert engine.dispatch('https://example.com','token',[('/api/v1/devices/device-one/actions',{'action':'turn_on'},'individual')])[0]=='accepted'
