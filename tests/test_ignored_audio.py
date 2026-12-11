from app.api import whatsapp as wa
from app.agent import engine
from app.agent.whatsapp_models import WhatsAppRun
from test_whatsapp import setup, event, TOKEN, browser, local_key

def test_ignored_audio_transcript(browser,local_key,monkeypatch):
    _,factory,cid,_,_=setup(browser,monkeypatch)
    def forbidden(*args,**kwargs):
        raise AssertionError('Ignored audio must not invoke external actions')
    monkeypatch.setattr(engine,'model_plan',forbidden)
    monkeypatch.setattr(engine,'dispatch',forbidden)
    monkeypatch.setattr(wa,'evolution',forbidden)
    def transcript(http,cfg,key,groq,evt,metrics):
        metrics['transcription_ok']=True
        return 'Limpa, acenda a luz.'
    monkeypatch.setattr(wa,'audio_text',transcript)
    job=wa.claim(cid,TOKEN,event(mid='ignored-audio'));assert job
    job[2]['audio']=True
    wa.process(cid,*job)
    with factory() as db:
        row=db.get(WhatsAppRun,job[0])
        assert row.status=='ignored'
        assert row.message=='Limpa, acenda a luz.'
        assert row.result['delivery']=='not_sent'
        assert 'ativação' in row.result['reply']
