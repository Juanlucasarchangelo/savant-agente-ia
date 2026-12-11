from uuid import uuid4
from sqlalchemy import select
from test_admin_access import browser, PAYLOAD
from test_savant_integration import local_key
from test_whatsapp import setup, event, TOKEN
from app.agent import engine
from app.knowledge.models import KnowledgeArticle
from app.knowledge.service import retrieve, excerpts

ARTICLE={'title':'Projetor de cinema','category':'Vídeo','source':'Manual de teste, rev. 1','content':'O projetor de cinema deve utilizar o modo de imagem adequado à sala. Consulte o manual do fabricante.','enabled':True}


def test_knowledge_crud_and_permissions(browser):
    client,factory=browser
    assert client.get('/admin/knowledge').status_code==401
    assert client.post('/admin/knowledge',json=ARTICLE).status_code==401
    client.post('/admin/setup',json=PAYLOAD)
    assert client.post('/admin/knowledge',json=ARTICLE,headers={'Origin':'https://evil.example'}).status_code==403
    assert client.post('/admin/knowledge',json={**ARTICLE,'source':' '}).status_code==422
    r=client.post('/admin/knowledge',json=ARTICLE);assert r.status_code==200,r.text
    aid=r.json()['id']
    assert client.get('/admin/knowledge').json()['articles'][0]['id']==aid
    assert 'content' not in client.get('/admin/knowledge').json()['articles'][0]
    assert client.get('/admin/knowledge/'+aid).json()['content']==ARTICLE['content']
    with factory() as db:
        assert retrieve(db,'Como ajustar o projetor de cinema?')[0]['fonte']==ARTICLE['source']
        assert not retrieve(db,'Bom dia Savant')
    assert client.post('/admin/knowledge/'+aid,json={**ARTICLE,'enabled':False}).status_code==200
    with factory() as db: assert retrieve(db,'projetor cinema')==[]
    assert client.post('/admin/knowledge/'+aid+'/delete',json={}).status_code==200
    assert client.get('/admin/knowledge/'+aid).status_code==404
    assert client.get('/admin/knowledge').json()['articles']==[]


def test_retrieval_bounded_and_relevant(browser):
    client,factory=browser;client.post('/admin/setup',json=PAYLOAD)
    for i in range(4):
        client.post('/admin/knowledge',json={**ARTICLE,'title':f'Projetor de cinema {i}','content':ARTICLE['content']*80})
    client.post('/admin/knowledge',json={**ARTICLE,'title':'Iluminação','category':'Iluminação','content':'A luz é regulada por dimmer.'})
    with factory() as db:
        rows=retrieve(db,'projetor cinema');assert len(rows)==3
        assert all('Projetor' in r['titulo'] and len(r['trecho'])<=780 for r in rows)
    assert all(len(x)<=780 for x in excerpts('a'*12000))


def test_whatsapp_knowledge_one_model_call(browser,local_key,monkeypatch):
    client,factory,cid,_,_=setup(browser,monkeypatch)
    assert client.post('/admin/knowledge',json=ARTICLE).status_code==200
    calls=[]
    def model(*args):
        calls.append(engine.request_context.get());return {'kind':'reply','reply':'Consulte o manual.','scene':'','actions':[]},{}
    monkeypatch.setattr(engine,'model_plan',model)
    monkeypatch.setattr('app.api.whatsapp.evolution',lambda *a:None)
    r=client.post(f'/webhooks/whatsapp/{cid}',json=event('Savant, projetor de cinema',mid='knowledge1'),headers={'X-Savant-Webhook-Token':TOKEN})
    assert r.status_code==202 and len(calls)==1 and calls[0]['conhecimento_tecnico'][0]['titulo']==ARTICLE['title']


def test_lab_knowledge_one_model_call(browser,local_key,monkeypatch):
    client,factory,cid,_,_=setup(browser,monkeypatch)
    client.post('/admin/knowledge',json=ARTICLE)
    calls=[]
    def model(*args):
        calls.append(engine.request_context.get());return {'kind':'reply','reply':'Consulte o manual.','scene':'','actions':[]},{}
    monkeypatch.setattr(engine,'model_plan',model)
    r=client.post('/admin/lab/run',json={'request_id':str(uuid4()),'client_id':cid,'message':'projetor de cinema'})
    assert r.status_code==200 and len(calls)==1 and calls[0]['conhecimento_tecnico'][0]['titulo']==ARTICLE['title']
