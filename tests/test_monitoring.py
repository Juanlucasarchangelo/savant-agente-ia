from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import select
from app.api.monitoring import estimate
from app.agent.models import LabRun
from app.agent.whatsapp_models import WhatsAppRun
from app.agent import engine
from app.api import whatsapp as wa
from test_admin_access import browser, PAYLOAD
from test_savant_integration import local_key
from test_whatsapp import setup, event, TOKEN, GROUP
from test_agent_lab import plan


def test_standard_cost():
    assert estimate('gpt-6.2-sol',{'input_tokens':1000,'cached_tokens':500,'output_tokens':100})==0.00205
    assert estimate('gpt-6.2-sol',{'input_tokens':1000,'cached_tokens':None,'output_tokens':100}) is None
    assert estimate('unknown',{'input_tokens':1000,'cached_tokens':500,'output_tokens':100}) is None
    assert estimate('gpt-6.2-sol',{'input_tokens':300000,'cached_tokens':100000,'output_tokens':1000})==0.835


def test_history_auth_and_filters(browser):
    client, factory=browser
    assert client.get('/admin/monitoring').status_code==401
    client.post('/admin/setup',json=PAYLOAD)
    ids=[client.post('/admin/clients',json={'name':name,'slug':name.lower(),'timezone':'UTC'}).json()['client']['id'] for name in ['Alpha','Beta']]
    t=datetime.now(timezone.utc).replace(tzinfo=None)
    with factory() as db:
        db.add(LabRun(id=str(uuid4()),client_id=ids[0],admin_id=1,created_at=t,status='reply',message='Olá',result={'model':'gpt-6.2-sol','reply':'Oi','metrics':{'input_tokens':1000,'cached_tokens':500,'output_tokens':100,'total_tokens':1100,'total_ms':1000}}))
        db.add(WhatsAppRun(id='a'*64,client_id=ids[1],group_jid=GROUP,sender='123@s.whatsapp.net',created_at=t,status='accepted',message='Savant, acenda',result={'model':'gpt-6.2-sol','sender_name':'Pessoa Teste','kind':'audio','delivery':'sent','metrics':{'total_ms':2000,'response_ms':1700,'ingress_ms':300,'audio_seconds':2,'transcription_ok':True,'audio_download_ms':300,'transcription_ms':200,'input_tokens':1000,'cached_tokens':500,'output_tokens':100,'total_tokens':1100}}))
        db.add(WhatsAppRun(id='b'*64,client_id=ids[1],group_jid=GROUP,sender='456@s.whatsapp.net',created_at=t,status='accepted',message='Registro anterior',result={'metrics':{'total_ms':500}}))
        db.commit()
    r=client.get('/admin/monitoring');assert r.status_code==200,r.text
    d=r.json();assert d['total']==3 and d['summary']['total_tokens']==2200 and d['summary']['openai_usd_coverage']==2
    assert d['summary']['openai_usd']==0.0041
    r=client.get('/admin/monitoring',params={'channel':'whatsapp','client_id':ids[1],'user':'Pessoa Teste'});assert r.status_code==200,r.text
    d=r.json();assert d['total']==1 and d['rows'][0]['groq_usd']>0 and d['summary']['response_ms_avg']==1700 and d['summary']['end_to_end_ms_avg']==2000
    assert client.get('/admin/monitoring',params={'client_id':ids[0],'channel':'whatsapp'}).json()['total']==0
    assert client.get('/admin/monitoring',params={'start':'2020-01-01','end':'2021-01-01'}).status_code==422
    assert client.post('/admin/logout',json={}).status_code==200
    assert client.get('/admin/monitoring').status_code==401


def test_whatsapp_metrics(browser,local_key,monkeypatch):
    client,factory,cid,path,data=setup(browser,monkeypatch)
    monkeypatch.setattr(engine,'model_plan',lambda *a:(plan(('d1','turn_on','null')),{'total_tokens':20}))
    monkeypatch.setattr(engine,'dispatch',lambda *a:('accepted','Pedido encaminhado.'))
    monkeypatch.setattr(wa,'evolution',lambda *a:None)
    r=client.post(f'/webhooks/whatsapp/{cid}',json=event(),headers={'X-Savant-Webhook-Token':TOKEN});assert r.status_code==202
    with factory() as db:
        result=db.scalar(select(WhatsAppRun)).result
        assert result['kind']=='text' and result['model']=='test-model' and result['sender_name']=='Pessoa Teste'
        assert result['delivery']=='sent'
        assert all(result['metrics'][k]>=0 for k in ('total_ms','response_ms','ingress_ms','send_ms','ai_ms','savant_ms'))


def test_audio_timing(monkeypatch):
    import base64, httpx
    from types import SimpleNamespace
    cfg=SimpleNamespace(base_url='https://example.com',instance='test-inst',assistant='Savant')
    def handle(req):
        if req.url.host=='example.com':
            return httpx.Response(200,json={'base64':base64.b64encode(b'OggSfakeaudio').decode()})
        return httpx.Response(200,json={'text':'Savant, acenda'})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        m={}
        assert wa.audio_text(client,cfg,'key','groq',{'media':None,'key':{}},m)=='Savant, acenda'
        assert m['transcription_ok'] is True
        assert m['audio_download_ms']>=0 and m['transcription_ms']>=0
