from datetime import timedelta
from threading import Event
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select
from app.api import whatsapp as wa
from app.agent import engine
from app.agent.whatsapp_models import WhatsAppRun
from app.memory import service
from test_admin_access import browser
from test_savant_integration import local_key
from test_whatsapp import setup, event, TOKEN, GROUP
from test_agent_lab import plan
from test_memory import candidate
from test_user_access import member, save
import pytest

JUAN='123@s.whatsapp.net'
JULIO='456@s.whatsapp.net'
GROUP2='987654321@g.us'

def msg(text,mid,sender=JUAN,group=GROUP):
    raw=event(text,mid=mid,sender=sender,group=group)
    raw['data']['pushName']='Juan' if sender==JUAN else 'Julio'
    return raw

def reply(text='Certo'):
    return {'kind':'reply','reply':text,'scene':'','actions':[],'scene_config_json':'','learning':[]}

def empty_kind(kind):
    return {**reply(''),'kind':kind}

def activate(browser,monkeypatch,*,groups=None):
    client,factory,cid,path,data=setup(browser,monkeypatch)
    cfg={**data,'interaction_mode':'continuous','groups':groups or [GROUP]}
    assert client.post(path,json=cfg).status_code==200
    sent=[]
    monkeypatch.setattr(wa,'evolution',lambda *args:sent.append(args[-1]))
    def send(text,mid,sender=JUAN,group=GROUP):
        assert client.post(f'/webhooks/whatsapp/{cid}',json=msg(text,mid,sender,group),headers={'X-Savant-Webhook-Token':TOKEN}).status_code==202
    return client,factory,cid,send,sent,path,cfg

def test_group_session_participants_share_context_and_control(browser,local_key,monkeypatch):
    client,factory,cid,send,sent,_,_=activate(browser,monkeypatch)
    contexts=[]; commands=[]
    def model(*args):
        ctx=engine.request_context.get();contexts.append(ctx)
        if args[-1]=='Apaga o gourmet':return plan(('d1','turn_off','null')),{}
        if args[-1]=='acende':return plan(('d1','turn_on','null')),{}
        return reply('Oi!'),{}
    monkeypatch.setattr(engine,'model_plan',model)
    monkeypatch.setattr(engine,'dispatch',lambda *a:(commands.append(a) or ('accepted','Enviado.')))
    send('Savant, bom dia','a')
    send('Apaga o gourmet','b',JULIO)
    send('acende','c',JUAN)
    assert len(contexts)==3 and len(sent)==3 and len(commands)==2
    assert contexts[1]['nome_usuario']=='Julio'
    assert contexts[1]['historico_recente'][0]['participante']=='Juan'
    assert contexts[1]['historico_recente'][0]['mesmo_usuario'] is False
    assert contexts[2]['historico_recente'][-1]['participante']=='Julio'
    assert contexts[2]['historico_recente'][-1]['pedido']=='Apaga o gourmet'
    assert contexts[2]['historico_recente'][-1]['mesmo_usuario'] is False
    with factory() as db:
        rows=db.scalars(select(WhatsAppRun).where(WhatsAppRun.client_id==cid)).all()
        assert len({r.result['conversation_session'] for r in rows})==1

def test_group_wake_again_preserves_context_and_end_closes_for_all(browser,local_key,monkeypatch):
    _,_,_,send,sent,_,_=activate(browser,monkeypatch)
    contexts=[]
    def model(*args):
        contexts.append((args[-1],engine.request_context.get()['historico_recente']))
        return (empty_kind('end_session') if args[-1]=='Vai dormir' else reply()),{}
    monkeypatch.setattr(engine,'model_plan',model)
    send('Savant, vamos conversar','1')
    send('Savant, também estou aqui','2',JULIO)
    assert contexts[-1][1][0]['participante']=='Juan'
    send('Vai dormir','3',JULIO)
    send('Oi de novo','4',JUAN)
    send('Oi de novo','5',JULIO)
    assert len(contexts)==3 and len(sent)==2
    send('Savant, voltei','6',JUAN)
    assert contexts[-1][1]==[]
    send('Eu também','7',JULIO)
    assert len(contexts)==5 and contexts[-1][1][0]['pedido']=='Savant, voltei'

def test_group_inactivity_renews_on_other_participant_and_expires(browser,local_key,monkeypatch):
    _,_,_,send,sent,_,_=activate(browser,monkeypatch)
    clock=[wa.now()]
    monkeypatch.setattr(wa,'now',lambda:clock[0])
    contexts=[]
    monkeypatch.setattr(engine,'model_plan',lambda *a:(contexts.append(engine.request_context.get()) or (reply(),{})))
    send('Savant, oi','a')
    clock[0]+=timedelta(minutes=14)
    send('Oi, tudo bem?','b',JULIO)
    clock[0]+=timedelta(minutes=14)
    send('E aí?','c',JUAN)
    assert len(sent)==3
    clock[0]+=timedelta(minutes=15,seconds=1)
    send('Pode falar?','d',JULIO)
    assert len(sent)==3
    send('Savant, bom dia','e',JULIO)
    assert len(sent)==4 and contexts[-1]['historico_recente']==[]

def test_other_group_and_direct_mode_do_not_share_session(browser,local_key,monkeypatch):
    client,_,_,send,sent,path,cfg=activate(browser,monkeypatch,groups=[GROUP,GROUP2])
    contexts=[]
    monkeypatch.setattr(engine,'model_plan',lambda *a:(contexts.append(engine.request_context.get()) or (reply(),{})))
    send('Savant, oi','1',JUAN,GROUP)
    send('E aí?','2',JULIO,GROUP2)
    assert len(sent)==1
    send('Savant, oi grupo 2','3',JULIO,GROUP2)
    assert contexts[-1]['historico_recente']==[]
    assert client.post(path,json={**cfg,'interaction_mode':'direct'}).status_code==200
    send('Savant, oi','4',JUAN)
    send('Oi','5',JULIO)
    assert len(sent)==3

def test_group_permissions_still_applied_to_each_participant(browser,local_key,monkeypatch):
    client,_,cid,send,sent,_,_=activate(browser,monkeypatch)
    save(client,cid,[member(JUAN,scope='full',name='Juan',devices=[]),member(JULIO,name='Julio')])
    seen=[];commands=[]
    def model(*a):
        seen.append((a[-1],[d['id'] for d in a[3]['devices']]))
        return (plan(('d1','turn_on','null')) if a[-1]=='Ligue a luz' else reply()),{}
    monkeypatch.setattr(engine,'model_plan',model)
    monkeypatch.setattr(engine,'dispatch',lambda *a:(commands.append(a) or ('accepted','Enviado.')))
    send('Savant, oi','1',JUAN)
    send('Ligue a luz','2','999@s.whatsapp.net')
    send('Ligue a luz','3',JULIO)
    assert seen==[('Savant, oi',['device-one','device-two']),('Ligue a luz',['device-two'])]
    assert len(sent)==2 and len(commands)==1 and 'device-two' in commands[0][2][0][0]

def test_group_memory_never_uses_other_participant_as_evidence(browser,local_key,monkeypatch):
    _,factory,cid,send,sent,_,_=activate(browser,monkeypatch)
    seen=[]
    original='Minha cor favorita é vermelho'
    p=candidate('Vermelho',original,'pessoal.cor_favorita')
    def model(*a):
        seen.append(engine.request_context.get())
        if a[-1]=='Savant, '+original or a[-1]=='Guarde isso':return p,{}
        return reply(),{}
    monkeypatch.setattr(engine,'model_plan',model)
    send('Savant, '+original,'1',JUAN)
    send('Guarde isso','2',JULIO)
    assert seen[-1]['preferencias']==[] and seen[-1]['historico_recente'][0]['mesmo_usuario'] is False
    with factory() as db:
        assert service.read_context(db,cid,'wa:'+JUAN)[0]['preferencia']=='Vermelho'
        assert service.read_context(db,cid,'wa:'+JULIO)==[]

def test_observed_group_message_is_context_but_does_not_renew(browser,local_key,monkeypatch):
    _,factory,cid,send,sent,_,_=activate(browser,monkeypatch)
    clock=[wa.now()];contexts=[]
    monkeypatch.setattr(wa,'now',lambda:clock[0])
    def model(*a):
        contexts.append(engine.request_context.get())
        return (empty_kind('observe') if a[-1]=='Juan, me manda o arquivo' else reply()),{}
    monkeypatch.setattr(engine,'model_plan',model)
    send('Savant, oi','1')
    clock[0]+=timedelta(minutes=10)
    send('Juan, me manda o arquivo','2',JULIO)
    assert len(sent)==1
    clock[0]+=timedelta(minutes=1)
    send('Você viu o que Julio pediu?','3',JUAN)
    assert len(sent)==2 and contexts[-1]['historico_recente'][-1]['status']=='observed'
    clock[0]+=timedelta(minutes=14)
    send('Juan, me manda o arquivo','4',JULIO)
    clock[0]+=timedelta(minutes=2)
    send('Savant está aí?','5',JULIO) # explicit wake (begins with name)
    assert contexts[-1]['historico_recente']==[]
    with factory() as db:
        assert sum(r.status=='observed' for r in db.scalars(select(WhatsAppRun).where(WhatsAppRun.client_id==cid)))==2

def test_simultaneous_group_turns_wait_for_previous_reply(browser,local_key,monkeypatch):
    _,_,cid,_,sent,_,_=activate(browser,monkeypatch)
    first_started=Event();release_first=Event();second_started=Event();contexts=[]
    def model(*a):
        contexts.append(engine.request_context.get())
        if a[-1]=='Savant, oi':
            first_started.set()
            assert release_first.wait(5)
        else:second_started.set()
        return reply(),{}
    monkeypatch.setattr(engine,'model_plan',model)
    job1=wa.claim(cid,TOKEN,msg('Savant, oi','1',JUAN))
    job2=wa.claim(cid,TOKEN,msg('E aí?','2',JULIO))
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1=pool.submit(wa.process,cid,*job1)
        try:
            assert first_started.wait(5)
            f2=pool.submit(wa.process,cid,*job2)
            assert not second_started.wait(.2)
        finally:release_first.set()
        f1.result(timeout=5);f2.result(timeout=5)
    assert len(sent)==2 and contexts[1]['historico_recente'][0]['pedido']=='Savant, oi'

def test_observe_is_not_available_outside_active_group():
    from test_agent_lab import CAT
    with pytest.raises(engine.AgentError):engine.compile_plan(CAT,empty_kind('observe'),'oi','r')
