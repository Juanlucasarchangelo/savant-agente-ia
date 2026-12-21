import json
from copy import deepcopy
from uuid import uuid4
import httpx
from app.agent import engine, response
from app.savant import catalog, feedback
from app.memory import service
from app.agent.whatsapp_models import WhatsAppRun
from app.api import whatsapp as wa
from sqlalchemy import select
from test_admin_access import browser, PAYLOAD
from test_savant_integration import local_key
from test_whatsapp import setup, event, TOKEN
from test_memory import candidate, create
from test_savant_feedback import sample, record

def api_reply(text):
    return {'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':json.dumps({'reply':text})}]}],
            'usage':{'input_tokens':100,'output_tokens':10,'total_tokens':110,'input_tokens_details':{'cached_tokens':0},'output_tokens_details':{'reasoning_tokens':0}}}

def test_composer_gets_real_state_and_personal_style(monkeypatch):
    ctx={'personalidade':{'tom':'informal'},'preferencias':[{'tema':'tratamento.estados','preferencia':'Se todas apagadas diga apenas Tá tudo desligado.'}]}
    details=[{'device':'Cinema · LED','status':'reported','state':{'power':'off'}},{'device':'Cinema · Spot','status':'reported','state':{'power':'off'}}]
    real=httpx.Client; calls=[]
    def handler(r):
        calls.append(r)
        assert r.url.host=='api.openai.com'
        payload=json.loads(r.content)
        assert 'tools' not in payload
        user=json.loads(payload['input'][1]['content'])
        assert user['feedback']==details and user['contexto']['preferencias']==ctx['preferencias']
        assert user['pedido']=='Como está o cinema?'
        return httpx.Response(200,json=api_reply('Tá tudo desligado.'))
    monkeypatch.setattr(httpx,'Client',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    m={'input_tokens':500,'output_tokens':20,'total_tokens':520,'cached_tokens':100,'reasoning_tokens':0}
    out=response.compose('key','test-model','default','Como está o cinema?',{'kind':'state'},'reply',details,'texto técnico',ctx,m)
    assert out=='Tá tudo desligado.' and len(calls)==1
    assert m['input_tokens']==600 and m['output_tokens']==30 and m['total_tokens']==630 and m['cached_tokens']==100

def test_successful_feedback_no_canned_disclaimer(monkeypatch):
    real=httpx.Client
    monkeypatch.setattr(httpx,'Client',lambda **kw:real(transport=httpx.MockTransport(lambda r:httpx.Response(200,json=api_reply('Pronto, deixei o ar em 17 °C.'))),**kw))
    details=[{'device':'Circulação','action':'set_cool_temperature','status':'reported_match','state':{'cool_setpoint_c':17}}]
    out=response.compose('key','test-model','default','Deixe o ar em 17 graus',{'kind':'actions'},'accepted',details,'texto técnico',{}, {})
    assert out=='Pronto, deixei o ar em 17 °C.'

def test_uncertain_feedback_cannot_be_called_success(monkeypatch):
    real=httpx.Client
    monkeypatch.setattr(httpx,'Client',lambda **kw:real(transport=httpx.MockTransport(lambda r:httpx.Response(200,json=api_reply('Tudo ligado!'))),**kw))
    detail=[{'device':'Music 1','status':'unsupported','state':{}}]
    out=response.compose('key','test-model','default','Está ligado?',{'kind':'state'},'reply',detail,'texto técnico',{}, {})
    assert 'Não consegui verificar' in out and 'Tudo ligado' not in out

def test_compose_fallback_when_model_fails(monkeypatch):
    real=httpx.Client; calls=[]
    def handler(r):
        calls.append(r);return httpx.Response(502)
    monkeypatch.setattr(httpx,'Client',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    details=[{'device':'Staff · LED','status':'reported','state':{'power':'on','color':{'red':255,'green':255,'blue':255,'white':255}}}]
    m={}
    out=response.compose('key','test-model','default','Qual a cor?',{'kind':'state'},'reply',details,'texto técnico',{},m)
    assert 'branco' in out and '255' not in out and m['response_model_failed']==1 and len(calls)==1

def test_style_memories_separate_and_normalized(browser):
    client,factory=browser;client.post('/admin/setup',json=PAYLOAD)
    cid=create(client,'alpha')
    msg='Quando estiver tudo desligado, você apenas me retorna que está tudo desligado, não precisa listar um por um'
    evidence='Quando estiver tudo desligado você apenas me retorna que esta tudo desligado'
    with factory() as db:
        p=candidate('Se todos os alvos desligados, responder de forma resumida, sem listar um a um.',evidence,'tratamento.estados')
        assert service.save(db,cid,'wa:a','Juan',p,msg,'reply','1','2026-12-18')==['saved']
        q=candidate('Usar nome da cor, sem números RGBW salvo se solicitado.','Não precisa passar os números do RGB','tratamento.cores')
        assert service.save(db,cid,'wa:a','Juan',q,'Não precisa passar os números do RGB, quero só saber a cor','reply','2','2026-12-18')==['saved']
        preferences=service.read_context(db,cid,'wa:a','como está o cinema?')
        assert {v['tema'] for v in preferences}=={'tratamento.estados','tratamento.cores'}
        assert service.read_context(db,cid,'wa:b')==[]
        assert service.save(db,cid,'wa:a','Juan',p,'Qual a temperatura?','reply','3','2026-12-18')==[]

def test_whatsapp_natural_output_and_monitoring(browser,local_key,monkeypatch):
    client,factory,cid,path,data=setup(browser,monkeypatch);c=sample()
    assert client.post(path,json={**data,'interaction_mode':'continuous'}).status_code==200
    monkeypatch.setattr(catalog,'fetch_catalog',lambda *a:c)
    client.post(f'/admin/clients/{cid}/savant/sync',json={})
    pref='Quando estiver tudo desligado, só diga que está tudo desligado.'
    calls=[];sent=[]
    def fake_model(*args):
        msg=args[-1]
        if msg==pref:return candidate('Quando tudo desligado, responda resumidamente.',msg,'tratamento.estados'),{}
        return {'kind':'state','reply':'','scene':'','scene_config_json':'','learning':[],'actions':[{'target':'d1','action':'read','value_json':'null'}]},{}
    def fake_compose(key,model,effort,message,plan,status,details,answer,context,metrics):
        calls.append((details,context));metrics['response_ai_ms']=20
        return 'Tá tudo desligado.'
    monkeypatch.setattr(engine,'model_plan',fake_model)
    monkeypatch.setattr(response,'compose',fake_compose)
    monkeypatch.setattr(feedback,'read',lambda *a:{'device-one':record(power='off',brightness=0)})
    monkeypatch.setattr(wa,'evolution',lambda *args:sent.append(args[-1]['text']))
    url=f'/webhooks/whatsapp/{cid}';h={'X-Savant-Webhook-Token':TOKEN}
    def send(msg,id):assert client.post(url,json=event(msg,mid=id),headers=h).status_code==202
    # Direct addressed correction to make the session active.
    send('Savant, como está a luz?','1');send(pref,'2');send('E agora?','3')
    assert len(calls)==2 and len(sent)==3 and sent[-1].endswith('Tá tudo desligado.')
    assert any(p['tema']=='tratamento.estados' for p in calls[-1][1]['preferencias'])
    with factory() as db:
        rows=db.scalars(select(WhatsAppRun).where(WhatsAppRun.client_id==cid)).all()
        assert sum(bool(r.result.get('feedback')) for r in rows)==2
        assert any(r.result.get('reply')=='Tá tudo desligado.' for r in rows)
