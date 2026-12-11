from copy import deepcopy
from app.api import whatsapp as wa
from app.agent import engine
from app.users.access import permitted_catalog, member_for
from app.agent.whatsapp_models import WhatsAppRun
from app.savant import catalog
from test_admin_access import browser
from test_savant_integration import local_key
from test_whatsapp import setup, event, TOKEN
from test_agent_lab import CAT, plan
from sqlalchemy import select


def member(jid='123@s.whatsapp.net', **kwargs):
    return dict(jid=jid,name='Maria',enabled=True,scope='restricted',rooms=[],devices=['device-two'],**kwargs) if not kwargs else {**member(jid),**kwargs}


def save(client,cid,members,mode='registered'):
    p=f'/admin/clients/{cid}/users';rev=client.get(p).json()['revision'];r=client.post(p,json=dict(mode=mode,members=members,revision=rev));assert r.status_code==200,r.text;return r.json()


def test_restricted_catalog():
    cat=deepcopy(CAT);cat['rooms']=[{'id':'a'},{'id':'b'}];cat['devices'][0]['room_id']='a';cat['devices'][1]['room_id']='b';cat['scenes']=[{'id':'scene'}];cat['operations']['scenes']={'execute':{}}
    p=permitted_catalog(cat,member(rooms=['a'],devices=[]));assert [x['id'] for x in p['devices']]==['device-one'];assert p['scenes']==[] and 'scenes' not in p['operations'];assert len(cat['devices'])==2
    assert member_for({'mode':'open','members':[member(enabled=False)]},'123@s.whatsapp.net') is None
    assert member_for({'mode':'registered','members':[]},'123@s.whatsapp.net') is None


def test_user_policy_tenant_and_revision(browser,local_key,monkeypatch):
    client,_,cid,_,_=setup(browser,monkeypatch);p=f'/admin/clients/{cid}/users';assert client.get(p).json()['mode']=='open'
    d=save(client,cid,[member()]);assert d['members'][0]['name']=='Maria'
    assert client.post(p,json=dict(mode='open',members=[],revision=d['revision'])).status_code==422
    assert client.post(p,json=dict(mode='open',members=[member()],revision='')).status_code==409
    assert client.post(p,json=dict(mode='open',members=[member(devices=['bad'])],revision=d['revision'])).status_code==422
    other=client.post('/admin/clients',json={'name':'Beta','slug':'beta','timezone':'UTC'}).json()['client']['id'];assert client.get(f'/admin/clients/{other}/users').json()['members']==[]
    client.post('/admin/logout',json={});assert client.get(p).status_code==401


def test_whatsapp_permission_enforcement(browser,local_key,monkeypatch):
    client,factory,cid,_,_=setup(browser,monkeypatch);save(client,cid,[member()]);calls=[];sent=[];plans=[]
    def model(*args):
        assert [d['id'] for d in args[3]['devices']]==['device-two'];assert engine.request_context.get()['nome_usuario']=='Maria';return plans.pop(0),{}
    monkeypatch.setattr(engine,'model_plan',model);monkeypatch.setattr(engine,'dispatch',lambda *a:(calls.append(a) or ('accepted','Enviado')));monkeypatch.setattr(wa,'evolution',lambda *a:sent.append(a))
    p=f'/webhooks/whatsapp/{cid}';h={'X-Savant-Webhook-Token':TOKEN}
    def send(mid,sender='123@s.whatsapp.net'):assert client.post(p,json=event(mid=mid,sender=sender),headers=h).status_code==202
    send('unknown','999@s.whatsapp.net');assert not calls and not sent
    plans.append(plan(('d1','turn_on','null')));send('valid');assert 'device-two' in calls[0][2][0][0]
    plans.append(plan(('d2','turn_on','null')));send('invalid');assert len(calls)==1
    plans.append({'kind':'scene','reply':'','actions':[],'scene':'s1'});send('scene');assert len(calls)==1
    save(client,cid,[member(enabled=False)],'open');send('disabled');assert len(calls)==1 and len(sent)==3
    with factory() as db:assert sum(r.status=='blocked' for r in db.scalars(select(WhatsAppRun)).all())==4


def test_permission_change_during_model(browser,local_key,monkeypatch):
    client,factory,cid,_,_=setup(browser,monkeypatch);save(client,cid,[member()]);calls=[]
    def model(*a):
        from app.users.access import UserAccess
        with factory() as db:
            row=db.get(UserAccess,cid);row.members=[member(enabled=False)];row.revision='changed';db.commit()
        return plan(('d1','turn_on','null')),{}
    monkeypatch.setattr(engine,'model_plan',model);monkeypatch.setattr(engine,'dispatch',lambda *a:calls.append(a));monkeypatch.setattr(wa,'evolution',lambda *a:calls.append(a))
    assert client.post(f'/webhooks/whatsapp/{cid}',json=event(),headers={'X-Savant-Webhook-Token':TOKEN}).status_code==202;assert not calls
