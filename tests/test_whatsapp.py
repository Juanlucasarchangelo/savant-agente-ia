from datetime import datetime, timezone
from uuid import uuid4
import base64
from types import SimpleNamespace
import httpx
from sqlalchemy import select
from app.api import whatsapp as wa
from app.agent import engine
from app.agent.whatsapp_models import WhatsAppRun
from app.savant import catalog
from test_admin_access import browser, PAYLOAD
from test_savant_integration import local_key
from test_agent_lab import CAT, plan

GROUP='123456789@g.us'
TOKEN='x'*40

def event(msg='Savant, acenda a luz',group=GROUP,mid='abc',sender='123@s.whatsapp.net'):
    return {'event':'messages.upsert','instance':'test-inst','data':{'key':{'remoteJid':group,'id':mid,'fromMe':False,'participant':sender},'message':{'conversation':msg},'messageTimestamp':int(datetime.now(timezone.utc).timestamp()),'pushName':'Pessoa Teste'}}

def setup(browser,monkeypatch):
    client,factory=browser;client.post('/admin/setup',json=PAYLOAD)
    monkeypatch.setattr(wa,'SessionLocal',factory)
    monkeypatch.setattr(catalog,'fetch_catalog',lambda *a:CAT)
    cid=client.post('/admin/clients',json={'name':'Alpha','slug':'alpha','timezone':'UTC'}).json()['client']['id']
    client.post(f'/admin/clients/{cid}/savant',json={'base_url':'https://example.com','token':'savant-key'})
    client.post(f'/admin/clients/{cid}/savant/sync',json={})
    client.post('/admin/ai',json={'model':'test-model','effort':'low','api_key':'secret'})
    path=f'/admin/clients/{cid}/whatsapp';data={'base_url':'https://example.com','instance':'test-inst','assistant':'Savant','groups':[GROUP],'api_key':'evolution-secret','groq_key':'groq-secret','webhook_token':TOKEN,'enabled':True}
    r=client.post(path,json=data);assert r.status_code==200,r.text
    return client,factory,cid,path,data

def test_webhook_and_dedup(browser,local_key,monkeypatch):
    client,factory,cid,path,data=setup(browser,monkeypatch)
    contexts=[];sent=[];commands=[]
    def model(*a):
        contexts.append(engine.request_context.get());return plan(('d1','turn_on','null')),{'total_tokens':20}
    monkeypatch.setattr(engine,'model_plan',model)
    monkeypatch.setattr(engine,'dispatch',lambda *args:(commands.append(args) or ('accepted','Pedido encaminhado.')))
    monkeypatch.setattr(wa,'evolution',lambda *args:sent.append(args[-1]))
    p=f'/webhooks/whatsapp/{cid}';h={'X-Savant-Webhook-Token':TOKEN}
    assert client.post(p,json=event()).status_code==401
    assert client.post(p,json=event(group='999999999@g.us'),headers=h).status_code==202
    assert client.post(p,json=event('Conversa comum',mid='other'),headers=h).status_code==202
    assert not commands
    for _ in range(2):assert client.post(p,json=event(),headers=h).status_code==202
    assert len(commands)==len(sent)==1
    assert sent[0]['number']==GROUP
    assert client.post(p,json=event('Savant, agora apague',mid='b'),headers=h).status_code==202
    assert len(commands)==2 and contexts[-1]['historico_recente'][0]['pedido']=='Savant, acenda a luz'
    assert client.post(p,json=event('Agora apague',mid='c',sender='456@s.whatsapp.net'),headers=h).status_code==202
    assert client.post(p,json=event('[IMBR Savant] Savant: mensagem',mid='bot'),headers=h).status_code==202
    assert len(commands)==2
    with factory() as db:
        rows=db.scalars(select(WhatsAppRun)).all();assert len(rows)==4 # ignored other, abc,b,c
        assert sum(r.status=='accepted' for r in rows)==2
    public=client.get(path).json();assert 'evolution-secret' not in str(public) and TOKEN not in str(public)
    assert client.post(path,json={**data,'enabled':False}).status_code==200
    assert client.post(p,json=event(mid='d'),headers=h).status_code==202 and len(commands)==2

def test_audio_download_and_transcription(monkeypatch):
    cfg=SimpleNamespace(base_url='https://example.com',instance='test-inst',assistant='Savant')
    payload=base64.b64encode(b'OggSfakeaudio').decode();calls=[]
    def handle(req):
        calls.append(req.url.path)
        if req.url.host=='example.com':return httpx.Response(200,json={'base64':payload})
        assert b'OggSfakeaudio' in req.content
        return httpx.Response(200,json={'text':'Savant, acenda a luz'})
    with httpx.Client(transport=httpx.MockTransport(handle)) as h:
        assert wa.audio_text(h,cfg,'secret','groq',{'media':None,'key':{'id':'a'}})=='Savant, acenda a luz'
        assert len(calls)==2
        assert wa.audio_text(h,cfg,'secret','groq',{'media':payload,'key':{}})=='Savant, acenda a luz'
        assert len(calls)==3

def test_wrong_instance_or_stale():
    cfg=SimpleNamespace(instance='test-inst',groups=[GROUP]);e=event();e['instance']='wrong';assert wa.parse_event(e,cfg) is None
    e=event();e['data']['messageTimestamp']=1;assert wa.parse_event(e,cfg) is None


def test_direct_and_silence(browser,local_key,monkeypatch):
    client,factory,cid,path,data=setup(browser,monkeypatch)
    calls=[]
    monkeypatch.setattr(engine,'model_plan',lambda *a:(calls.append(a) or plan(('d1','turn_on','null')),{}))
    monkeypatch.setattr(engine,'dispatch',lambda *a:('accepted','OK'))
    monkeypatch.setattr(wa,'evolution',lambda *a:None)
    p=f'/webhooks/whatsapp/{cid}';h={'X-Savant-Webhook-Token':TOKEN}
    def send(text,mid):assert client.post(p,json=event(text,mid=mid),headers=h).status_code==202
    send('Savant, acenda','1');send('Agora apague','2');send('Colocamos o Savant para rodar','3')
    assert len(calls)==1
    assert client.post(path,json={**data,'interaction_mode':'continuous'}).status_code==200
    send('Savant, acenda','4');send('Agora apague','5');assert len(calls)==3
    send('Savant, fique em silêncio','6');send('Agora apague','7');assert len(calls)==3
    send('Savant, acenda','8');assert len(calls)==4
