from uuid import uuid4
import httpx
from app.api import whatsapp as wa
from app.agent import engine
from app.core.diagnostics import transport_error, http_status
from app.agent.whatsapp_models import WhatsAppRun
from test_whatsapp import setup, event, TOKEN, browser, local_key
from test_agent_lab import plan


def test_control_isolation_and_reactivation(browser, local_key, monkeypatch):
    client,factory,cid,_,_=setup(browser,monkeypatch)
    other=client.post('/admin/clients',json={'name':'Beta','slug':'beta','timezone':'UTC'}).json()['client']['id']
    def statuses(): return {c['id']:c['status'] for c in client.get('/admin/clients').json()['clients']}
    assert statuses()=={cid:'active',other:'pending'}
    calls=[]
    monkeypatch.setattr(engine,'model_plan',lambda *a:(calls.append('ai') or plan(('d1','turn_on','null')),{}))
    monkeypatch.setattr(engine,'dispatch',lambda *a:(calls.append('savant') or ('accepted','OK')))
    monkeypatch.setattr(wa,'evolution',lambda *a:calls.append('send'))
    job=wa.claim(cid,TOKEN,event(mid='queued'));assert job
    path=f'/admin/clients/{cid}/status'
    assert client.post(path,json={'enabled':False},headers={'Origin':'https://evil.example'}).status_code==403
    assert client.post(path,json={'enabled':False}).json()['status']=='disabled'
    assert statuses()=={cid:'disabled',other:'pending'}
    assert wa.claim(cid,TOKEN,event(mid='blocked')) is None
    wa.process(cid,*job)
    with factory() as db:
        assert 'desativada' in db.get(WhatsAppRun,job[0]).result['reply']
    body={'client_id':cid,'request_id':str(uuid4()),'message':'Acenda a luz'}
    assert client.post('/admin/lab/run',json=body).status_code==403
    assert not calls
    assert client.post(path,json={'enabled':True}).json()['status']=='active'
    job=wa.claim(cid,TOKEN,event(mid='new'));assert job
    wa.process(cid,*job)
    assert calls==['ai','savant','send']


def test_diagnostics_no_secret():
    secret='secret-token-example'
    msg=transport_error('API Savant',httpx.ConnectError(secret))
    assert 'Cloudflare' in msg and secret not in msg
    assert 'autenticação' in http_status('Groq',401)
    assert 'tempo limite' in transport_error('OpenAI',httpx.ReadTimeout(secret))


def test_evolution_diagnostics_detect_wrong_tunnel_and_token(browser, local_key, monkeypatch):
    client,_,cid,_,_=setup(browser,monkeypatch)
    calls=[]
    def handler(req):
        calls.append(req.method)
        if 'connectionState' in req.url.path:
            return httpx.Response(200,json={'instance':{'state':'open'}})
        return httpx.Response(200,json={'enabled':True,'url':'https://example.com/webhooks/whatsapp/'+cid,'events':['MESSAGES_UPSERT'],'headers':{'X-Savant-Webhook-Token':'wrong-secret'},'webhookByEvents':False,'webhookBase64':False})
    real=httpx.Client
    monkeypatch.setattr(wa.httpx,'Client',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    response=client.get(f'/admin/clients/{cid}/whatsapp/diagnostics')
    assert response.status_code==200
    assert 'mesmo host da API Savant' in response.text and 'token do webhook ausente ou diferente' in response.text
    assert 'wrong-secret' not in response.text and calls==['GET','GET']
