"""Offline failure injection; never call external services."""
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from app.api import whatsapp as wa
from app.agent import engine
from app.agent.whatsapp_models import WhatsAppRun
from test_whatsapp import setup, event, TOKEN, browser, local_key
from test_agent_lab import CAT, plan

@pytest.mark.parametrize('failure,expected', [('timeout','unknown'),('offline','unknown'),('rejected','rejected'),('malformed','unknown'),('partial','partial')])
def test_savant_failure(monkeypatch,failure,expected):
    calls=[]
    req,_=engine.compile_plan(CAT,plan(('d1','turn_on','null'),('d2','turn_on','null')),'Ligar luzes','request-1')
    def handle(r):
        calls.append(r)
        if failure=='timeout':raise httpx.ReadTimeout('timeout',request=r)
        if failure=='offline':raise httpx.ConnectError('offline',request=r)
        if failure=='rejected':return httpx.Response(403)
        if failure=='malformed':return httpx.Response(202,json={})
        return httpx.Response(200,json={'job_id':'a'*32,'state':'finished','results':[{'index':0,'device_id':'device-one','action':'turn_on','status_code':202,'delivery':'sent_not_confirmed'}]})
    real=httpx.Client
    monkeypatch.setattr(engine.httpx,'Client',lambda **kw:real(transport=httpx.MockTransport(handle),**kw))
    status,answer=engine.dispatch('https://example.com','fake',req)
    assert status==expected and len(calls)==1
    if failure=='partial':assert '1 de 2' in answer

@pytest.mark.parametrize('failure',['openai','evolution','audio','database','interrupted'])
def test_webhook_failure(browser,local_key,monkeypatch,failure):
    client,factory,cid,_,_=setup(browser,monkeypatch)
    calls=[]; sends=[]; models=[]
    def model(*args):
        models.append(args)
        if failure=='openai':raise engine.AgentError('OpenAI indisponível. Nenhum comando enviado.')
        return plan(('d1','turn_on','null')),{}
    def dispatch(*args):calls.append(args);return 'accepted','Pedido encaminhado.'
    def send(*args):
        sends.append(args)
        if failure=='evolution':raise httpx.ReadTimeout('timeout')
    monkeypatch.setattr(engine,'model_plan',model)
    monkeypatch.setattr(engine,'dispatch',dispatch)
    monkeypatch.setattr(wa,'evolution',send)
    body=event(mid='failure')
    if failure=='database':
        def unavailable():raise OperationalError('test',{},Exception('offline'))
        monkeypatch.setattr(wa,'SessionLocal',unavailable)
        with pytest.raises(OperationalError):wa.claim(cid,TOKEN,body)
        assert not calls and not models and not sends
        return
    job=wa.claim(cid,TOKEN,body);assert job
    if failure=='interrupted':
        assert wa.claim(cid,TOKEN,body) is None
        with factory() as db:assert db.get(WhatsAppRun,job[0]).status=='processing'
        assert not calls and not models and not sends
        return
    if failure=='audio':
        job[2]['audio']=True
        def fail(*args):raise httpx.ReadTimeout('transcription timeout')
        monkeypatch.setattr(wa,'audio_text',fail)
    wa.process(cid,*job)
    assert wa.claim(cid,TOKEN,body) is None
    with factory() as db:
        row=db.get(WhatsAppRun,job[0]);result=row.result
        if failure=='evolution':assert row.status=='accepted' and result['delivery']=='unknown' and len(calls)==len(sends)==1
        else:
            assert row.status=='blocked' and not calls
            assert 'Nenhum comando enviado' in result['reply']
            if failure=='audio':assert not models and not sends and 'interpretar o áudio' in result['reply']
            else:assert len(models)==len(sends)==1
