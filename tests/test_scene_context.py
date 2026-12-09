from copy import deepcopy
from datetime import datetime, timezone
from uuid import uuid4
import json
import httpx
import pytest
from app.agent import engine
from app.savant import catalog
from test_agent_lab import CAT, plan
from test_admin_access import browser, PAYLOAD
from test_savant_integration import local_key


def scene_catalog():
    cat=deepcopy(CAT)
    base={'type':'object','additionalProperties':False,'properties':{'name':{'type':'string'},'actions':{'type':'array','minItems':1},'end_actions':{'type':'array'},'schedules':{'type':'array'},'temporary':{'type':'boolean'},'enabled':{'type':'boolean'},'request_id':{'type':'string'}}}
    update=deepcopy(base);update['properties'].pop('request_id');update['properties']['revision']={'type':'integer'};update['required']=['revision']
    cat['operations']['scenes']={'create':{'method':'POST','path':'/api/v1/scenes','body_schema':{**base,'required':['actions','request_id']}},'update':{'method':'PUT','path':'/api/v1/scenes/{scene_id}','body_schema':update},'delete':{'method':'DELETE','path':'/api/v1/scenes/{scene_id}','body_schema':{'type':'object','properties':{'revision':{'type':'integer'}},'required':['revision'],'additionalProperties':False}}}
    cat['scenes']=[{'id':'a'*32,'name':'Cinema','revision':2,'enabled':True,'schedules':[]}]
    return cat


def create_plan(**kw):
    return {**plan(('d1','turn_on','null')),'kind':'scene_create','scene_config_json':json.dumps({'name':'Reunião temporária','temporary':True,'schedules':[{'kind':'after','seconds':180}]}),**kw}


def test_relative_scene_is_only_created():
    t=engine.request_context.set({'timezone':'America/Sao_Paulo'})
    try:
        start=datetime.now(timezone.utc)
        req,labels=engine.compile_plan(scene_catalog(),create_plan(),'Ligue daqui a 3 minutos','req-1')
        path,body,kind=req[0]
        assert len(req)==1 and path=='/api/v1/scenes' and kind=='scene_create'
        assert body['actions']==[{'device_id':'device-one','action':'turn_on'}]
        assert 178<=(datetime.fromisoformat(body['schedules'][0]['at'])-start).total_seconds()<=181
        assert body['schedules'][0]['timezone']=='America/Sao_Paulo' and body['temporary']
    finally: engine.request_context.reset(t)


def test_update_delete_revision():
    cat=scene_catalog()
    update={'kind':'scene_update','scene':'s1','actions':[],'reply':'','scene_config_json':'{"name":"Cinema novo"}'}
    req,_=engine.compile_plan(cat,update,'Renomeie cinema','x')
    assert req[0]==('/api/v1/scenes/'+'a'*32,{'revision':2,'name':'Cinema novo'},'scene_update')
    req,_=engine.compile_plan(cat,{**update,'kind':'scene_delete','scene_config_json':''},'Exclua cinema','x')
    assert req[0][1]=={'revision':2}


@pytest.mark.parametrize('config',[{'temporary':True,'schedules':[]},{'name':'X','schedules':[{'kind':'after','seconds':-1}]},{'name':'X','schedules':[{'kind':'once','at':'2000-01-01T10:00:00+00:00'}]},{'name':'X','schedules':[{'kind':'weekly','time':'28:00'}]}])
def test_bad_schedule(config):
    with pytest.raises(engine.AgentError):engine.compile_plan(scene_catalog(),create_plan(scene_config_json=json.dumps(config)),'agende','r')


def test_scene_confirmation(monkeypatch):
    real=httpx.Client
    def handler(req):
        assert req.method=='POST' and req.url.path=='/api/v1/scenes'
        return httpx.Response(201,json={'id':'a'*32,'name':'Cinema','revision':1,'schedules':[{'kind':'weekly','time':'08:15','days':list(range(7)),'enabled':True}]})
    monkeypatch.setattr(engine.httpx,'Client',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    status,answer=engine.dispatch('https://example.com','token',[('/api/v1/scenes',{},'scene_create')])
    assert status=='scene_saved' and 'todos os dias, às 08:15' in answer and 'a'*32 not in answer


def test_context_isolation(browser,local_key,monkeypatch):
    client,_=browser;client.post('/admin/setup',json=PAYLOAD)
    monkeypatch.setattr(catalog,'fetch_catalog',lambda *a: CAT)
    ids=[]
    for slug in ('alpha','beta'):
        cid=client.post('/admin/clients',json={'name':slug,'slug':slug,'timezone':'UTC'}).json()['client']['id'];ids.append(cid)
        client.post(f'/admin/clients/{cid}/savant',json={'base_url':'https://example.com','token':'token'})
        client.post(f'/admin/clients/{cid}/savant/sync',json={})
    client.post('/admin/ai',json={'model':'test-model','effort':'low','api_key':'secret'})
    contexts=[]
    def fake_model(*a):
        contexts.append(engine.request_context.get());return {'kind':'reply','scene':'','actions':[],'reply':'Tudo certo.'},{}
    monkeypatch.setattr(engine,'model_plan',fake_model)
    for cid,msg in [(ids[0],'Primeira mensagem'),(ids[0],'Continue'),(ids[1],'Olá')]:
        r=client.post('/admin/lab/run',json={'client_id':cid,'request_id':str(uuid4()),'message':msg});assert r.status_code==200,r.text
    assert contexts[0]['historico_recente']==[] and contexts[1]['historico_recente'][0]['pedido']=='Primeira mensagem' and contexts[2]['historico_recente']==[]
