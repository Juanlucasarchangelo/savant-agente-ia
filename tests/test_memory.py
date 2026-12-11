from uuid import uuid4
from sqlalchemy import select
from app.memory import service
from app.memory.models import Memory
from app.agent import engine
from test_admin_access import browser, PAYLOAD
from test_whatsapp import setup, event, TOKEN
from test_savant_integration import local_key


def candidate(value='23 °C', evidence='prefiro 23 graus', topic='climatizacao.cinema', mode='explicit', scope='individual'):
    return {'kind':'reply','reply':'Entendi.','actions':[],'scene':'','scene_config_json':'','learning':[dict(scope=scope,mode=mode,topic=topic,value=value,evidence=evidence)]}


def create(client, slug):
    return client.post('/admin/clients',json={'name':slug,'slug':slug,'timezone':'UTC'}).json()['client']['id']


def test_memory_scopes_and_review(browser):
    client,factory=browser
    client.post('/admin/setup',json=PAYLOAD)
    a,b=create(client,'alpha'),create(client,'beta')
    with factory() as db:
        service.save(db,a,'wa:a','Pessoa A',candidate(),'prefiro 23 graus','reply','s1','2026-12-01')
        assert service.read_context(db,a,'wa:a')[0]['preferencia']=='23 °C'
        assert not service.read_context(db,a,'wa:b') and not service.read_context(db,b,'wa:a')
        service.save(db,a,'wa:a','Pessoa A',candidate('19 °C','prefiro 19 graus'),'hoje prefiro 19 graus','reply','s2','2026-12-02')
        assert service.read_context(db,a,'wa:a')[0]['preferencia']=='23 °C'
        service.save(db,a,'wa:a','Pessoa A',candidate('24 °C','prefiro 24 graus'),'prefiro 24 graus','reply','s3','2026-12-03')
        assert service.read_context(db,a,'wa:a')[0]['preferencia']=='24 °C'
        shared=candidate('20 °C','nossa casa prefere',scope='residential')
        service.save(db,a,'wa:a','Pessoa A',shared,'nossa casa prefere 20 graus sempre','reply','s4','2026-12-03')
        assert not service.read_context(db,a,'wa:b')
        service.save(db,a,'admin:1','Administrador',shared,'nossa casa prefere 20 graus sempre','reply','s5','2026-12-03',allow_shared=True)
        assert service.read_context(db,a,'wa:b')[0]['escopo']=='residencial'
    path=f'/admin/clients/{a}/memories'; rows=client.get(path).json()['memories'];assert len(rows)==2
    row=next(r for r in rows if r['owner']=='wa:a')
    assert client.post(f'/admin/clients/{b}/memories/{row["id"]}',json={'value':'25 °C'}).status_code==404
    assert client.post(path+'/'+row['id'],json={'value':'25 °C'}).status_code==200
    assert client.post(path+'/'+row['id'],json={'delete':True}).status_code==200
    with factory() as db:
        service.save(db,a,'wa:a','Pessoa A',candidate(),'prefiro 23 graus','reply','s6','2026-12-04')
        assert len(service.read_context(db,a,'wa:a'))==1
    assert len(client.get(path).json()['memories'])==1
    client.post('/admin/logout',json={});assert client.get(path).status_code==401


def test_observations_need_three_distinct_days(browser):
    client,factory=browser;client.post('/admin/setup',json=PAYLOAD);cid=create(client,'alpha')
    p=candidate('70%','70%','iluminacao.escritorio','observation');p.update(kind='actions',actions=[{'target':'d1','action':'set_brightness','value_json':'70'}])
    with factory() as db:
        for index,day in enumerate(['2026-12-01','2026-12-01','2026-12-02']):
            service.save(db,cid,'wa:a','Pessoa',p,'Coloque o escritório em 70%','accepted',str(index),day)
            assert not service.read_context(db,cid,'wa:a')
        service.save(db,cid,'wa:a','Pessoa',p,'Coloque o escritório em 70%','blocked','blocked','2026-12-03')
        assert not service.read_context(db,cid,'wa:a')
        service.save(db,cid,'wa:a','Pessoa',p,'Coloque o escritório em 70%','accepted','third','2026-12-03')
        assert service.read_context(db,cid,'wa:a')[0]['origem']=='learned'
        assert db.scalar(select(Memory)).observations==3


def test_whatsapp_memory_single_model_call(browser, local_key, monkeypatch):
    client,factory,cid,_,_=setup(browser,monkeypatch); calls=[]
    def model(*args):
        calls.append(engine.request_context.get())
        if len(calls)==1:return candidate(),{}
        return {'kind':'reply','reply':'Entendi.','scene':'','actions':[]},{}
    monkeypatch.setattr(engine,'model_plan',model)
    monkeypatch.setattr('app.api.whatsapp.evolution',lambda *args:None)
    path=f'/webhooks/whatsapp/{cid}';h={'X-Savant-Webhook-Token':TOKEN}
    for msg,mid,sender in [('Savant, prefiro 23 graus','a','123@s.whatsapp.net'),('Savant, prepare o cinema','b','123@s.whatsapp.net'),('Savant, prepare o cinema','c','456@s.whatsapp.net')]:
        assert client.post(path,json=event(msg,mid=mid,sender=sender),headers=h).status_code==202
    assert len(calls)==3 and not calls[0]['preferencias'] and calls[1]['preferencias'][0]['preferencia']=='23 °C' and not calls[2]['preferencias']


def test_treatment_feedback_persists_and_is_individual(browser,local_key,monkeypatch):
    client,factory,cid,_,_=setup(browser,monkeypatch); contexts=[]; sent=[]
    feedback='Eu não quero que vc me responda assim quando executar algo, quero algo mais humano, anota isso ai'
    def model(*args):
        ctx=engine.request_context.get();contexts.append(ctx)
        if len(contexts)==1:
            return candidate('Respostas naturais, sem frases automáticas', 'quero algo mais humano', 'tratamento.respostas'),{}
        if len(contexts)==3:
            return candidate('Respostas curtas e naturais', 'me responda de forma curta', 'tratamento.respostas'),{}
        return {'kind':'actions','reply':'Pode deixar, vou acender a luz da Sala.','scene':'','actions':[{'target':'d1','action':'turn_on','value_json':'null'}]},{}
    monkeypatch.setattr(engine,'model_plan',model)
    monkeypatch.setattr(engine,'dispatch',lambda *a:('accepted','Pronto, encaminhei o pedido ao Savant.'))
    monkeypatch.setattr('app.api.whatsapp.evolution',lambda *a:sent.append(a[-1]['text']))
    path=f'/webhooks/whatsapp/{cid}';h={'X-Savant-Webhook-Token':TOKEN}
    for msg,mid,sender in [(feedback,'a','123@s.whatsapp.net'),('acenda a luz','b','123@s.whatsapp.net'),('me responda de forma curta','c','123@s.whatsapp.net'),('acenda a luz','d','123@s.whatsapp.net'),('acenda a luz','e','456@s.whatsapp.net')]:
        assert client.post(path,json=event('Savant, '+msg,mid=mid,sender=sender),headers=h).status_code==202
    assert len(contexts)==5
    assert contexts[1]['preferencias'][0]['preferencia']=='Respostas naturais, sem frases automáticas'
    assert contexts[3]['preferencias'][0]['preferencia']=='Respostas curtas e naturais'
    assert not contexts[4]['preferencias']
    assert sent[1].endswith('Pode deixar, vou acender a luz da Sala.')
    with factory() as db:
        rows=db.scalars(select(Memory).where(Memory.client_id==cid)).all()
        assert len(rows)==1 and rows[0].status=='confirmed'
