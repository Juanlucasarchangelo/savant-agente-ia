from uuid import uuid4
from sqlalchemy import select
from app.memory import service
from app.agent import engine
from app.agent.whatsapp_models import WhatsAppRun
from app.api import whatsapp as wa
from app.memory.models import Memory
from test_admin_access import browser, PAYLOAD
from test_savant_integration import local_key
from test_memory import candidate, create
from test_whatsapp import setup, event, TOKEN
from test_agent_lab import CAT
import pytest


def test_personal_memory_context_edit_forget_and_isolation(browser):
    client,factory=browser;client.post('/admin/setup',json=PAYLOAD)
    cid=create(client,'alpha');other=create(client,'beta')
    topic='pessoal.cor_favorita'
    with factory() as db:
        first=candidate('Vermelho','Minha cor favorita é vermelho',topic)
        assert service.save(db,cid,'wa:a','Juan',first,'Minha cor favorita é vermelho','reply','1','2026-12-17')==['saved']
        assert service.read_context(db,cid,'wa:a','qual minha cor favorita')[0]['preferencia']=='Vermelho'
        assert not service.read_context(db,cid,'wa:b') and not service.read_context(db,other,'wa:a')
        contextual=candidate('Azul','Na verdade minha cor favorita é azul',topic)
        assert service.save(db,cid,'wa:a','Juan',contextual,'Guarda isso','reply','2','2026-12-17',history=[{'pedido':'Na verdade minha cor favorita é azul'}])==['saved']
        assert service.read_context(db,cid,'wa:a')[0]['preferencia']=='Azul'
        assert service.save(db,cid,'wa:a','Juan',candidate('Verde','Minha cor favorita é verde',topic),'Guarde isso','reply','3','2026-12-17',history=[{'resposta':'Minha cor favorita é verde'}])==[]
        assert service.save(db,cid,'wa:a','Juan',candidate('Verde','Minha cor favorita é verde',topic),'Hoje minha cor favorita é verde','reply','4','2026-12-17')==[]
        assert service.save(db,cid,'wa:a','Juan',candidate('123','Minha senha é 123','pessoal.senha'),'Minha senha é 123','reply','5','2026-12-17')==[]
        forget=candidate('','Esqueça minha cor favorita',topic,mode='forget')
        assert service.save(db,cid,'wa:a','Juan',forget,'Esqueça minha cor favorita','reply','6','2026-12-17')==['forgotten']
        assert not service.read_context(db,cid,'wa:a')
        assert db.scalar(select(Memory).where(Memory.client_id==cid)).value==''
    assert client.get(f'/admin/clients/{cid}/memories').json()['memories']==[]


def test_dynamic_topic_visible_in_learning_screen_api(browser):
    client,factory=browser;client.post('/admin/setup',json=PAYLOAD);cid=create(client,'alpha')
    with factory() as db:
        p=candidate('Risoto','Meu prato favorito é risoto','pessoal.gastronomia.prato_favorito')
        assert service.save(db,cid,'wa:a','Juan',p,'Meu prato favorito é risoto','reply','1','2026-12-17')==['saved']
    rows=client.get(f'/admin/clients/{cid}/memories').json()['memories']
    assert rows[0]['topic']=='pessoal.gastronomia.prato_favorito'
    assert rows[0]['value']=='Risoto'
    assert client.post(f'/admin/clients/{cid}/memories/{rows[0]["id"]}',json={'value':'Massa'}).status_code==200
    assert client.get(f'/admin/clients/{cid}/memories').json()['memories'][0]['value']=='Massa'


def test_failed_memory_does_not_claim_success():
    p=candidate('Vermelho','Minha cor favorita é vermelho','pessoal.cor_favorita')
    assert 'Guardei' not in service.confirm_result('Guardei!',p,[])
    assert service.confirm_result('Guardei!',p,['saved'])=='Guardei!'


def end_plan():
    return {'kind':'end_session','reply':'','actions':[],'scene':'','scene_config_json':'','learning':[]}


def test_end_plan_cannot_execute_actions():
    p=end_plan()
    assert engine.compile_plan(CAT,p,'Chega',str(uuid4()))==([],[])
    p['actions']=[{'target':'d1','action':'turn_on','value_json':'null'}]
    with pytest.raises(engine.AgentError):engine.compile_plan(CAT,p,'Chega',str(uuid4()))


@pytest.mark.parametrize('phrase',['Chega Savant','Não estou mais falando com você','Vai dormir','Cala boca','Xiu Savant','Para de responder','Por hoje já deu, obrigado'])
def test_semantic_end_session_whatsapp(browser,local_key,monkeypatch,phrase):
    client,factory,cid,path,data=setup(browser,monkeypatch)
    assert client.post(path,json={**data,'interaction_mode':'continuous'}).status_code==200
    calls=[];sent=[];commands=[]
    def model(*args):
        calls.append(args[-1])
        if args[-1]==phrase:return end_plan(),{}
        return {'kind':'reply','reply':'Oi!','actions':[],'scene':'','learning':[]},{}
    monkeypatch.setattr(engine,'model_plan',model)
    monkeypatch.setattr(engine,'dispatch',lambda *a:commands.append(a))
    monkeypatch.setattr(wa,'evolution',lambda *a:sent.append(a))
    url=f'/webhooks/whatsapp/{cid}';h={'X-Savant-Webhook-Token':TOKEN}
    def send(text,mid,sender='123@s.whatsapp.net'):
        assert client.post(url,json=event(text,mid=mid,sender=sender),headers=h).status_code==202
    send('Savant, oi','1');send(phrase,'2');send('Mensagem sem ativação','3')
    assert calls==['Savant, oi',phrase] and len(sent)==1 and not commands
    with factory() as db:
        rows=db.scalars(select(WhatsAppRun).where(WhatsAppRun.client_id==cid)).all()
        assert {r.status for r in rows}=={'reply','silenced','ignored'}
    send('Savant, voltei','4');assert len(calls)==3 and len(sent)==2


def test_lab_end_clears_history(browser,local_key,monkeypatch):
    client,factory,cid,_,_=setup(browser,monkeypatch);history=[]
    def model(*args):
        history.append(engine.request_context.get()['historico_recente'])
        if args[-1]=='Vai dormir':return end_plan(),{}
        return {'kind':'reply','reply':'Olá','actions':[],'scene':'','learning':[]},{}
    monkeypatch.setattr(engine,'model_plan',model)
    def send(message):return client.post('/admin/lab/run',json={'request_id':str(uuid4()),'client_id':cid,'message':message}).json()
    assert send('Olá')['status']=='reply';assert send('Vai dormir')['status']=='silenced';assert send('Oi de novo')['status']=='reply'
    assert history[1] and not history[2]
