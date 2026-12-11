"""Offline concurrency checks: disposable database, no external I/O."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier, Lock
from time import perf_counter
from uuid import uuid4
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from fastapi import HTTPException
from app.api import whatsapp as wa
from app.database.connection import Base
from app.main import app  # register all models
from app.clients.models import Client
from app.agent.models import AISettings
from app.agent.whatsapp_models import WhatsAppConfig, WhatsAppRun
from app.savant.models import SavantIntegration
from app.memory.models import Memory
from app.users.access import UserAccess
from test_agent_lab import CAT, plan
from test_whatsapp import event, GROUP

@pytest.mark.parametrize('count', [10, 50, 100])
def test_parallel_tenants(tmp_path, monkeypatch, count):
    db_engine = create_engine('sqlite:///'+str(tmp_path/'load.db'), connect_args={'timeout':30}, pool_size=5,max_overflow=10)
    Base.metadata.create_all(db_engine)
    factory = sessionmaker(bind=db_engine,expire_on_commit=False,autoflush=False)
    monkeypatch.setattr(wa,'SessionLocal',factory)
    monkeypatch.setattr(wa.crypto,'decrypt_token',lambda value:value)
    ids=[str(uuid4()),str(uuid4())]
    sender='123@s.whatsapp.net'
    with factory.begin() as db:
        db.add(AISettings(id=1,model='mock',effort='low',encrypted_key='mock-ai'))
        for i,cid in enumerate(ids):
            cat=deepcopy(CAT);cat['devices'][0]['id']=f'device-{i}'
            db.add(Client(id=cid,slug=f'tenant-{i}',name=f'Tenant {i}',timezone='UTC'))
            db.add(WhatsAppConfig(client_id=cid,base_url='https://example.invalid',instance=f'instance-{i}',assistant='Savant',groups=[GROUP],encrypted_key=f'evo-{i}',webhook_hash=wa.digest(f'token-{i}'),enabled=True,revision='r1',interaction_mode='direct'))
            db.add(SavantIntegration(client_id=cid,base_url=f'https://tenant-{i}.invalid',encrypted_token=f'savant-{i}',revision='r1',catalog=cat))
            db.add(Memory(id=wa.digest(cid),client_id=cid,owner='wa:'+sender,name='Test',topic='iluminacao',value=f'preferencia-{i}',status='confirmed',observations=1,last_day='2026-01-01',source='test',updated_at=wa.now()))
            db.add(UserAccess(client_id=cid,mode='registered',revision='r1',members=[{'jid':sender,'name':f'User {i}','enabled':True,'scope':'restricted','rooms':[],'devices':[f'device-{i}']}]))
    calls=[]; sends=[]; models=[]; lock=Lock()
    def model(key,model,effort,cat,message):
        ctx=wa.engine.request_context.get();i=ids.index(ctx['_cache_partition'])
        with lock: models.append((i,deepcopy(ctx),deepcopy(cat),message))
        return plan(('d1','turn_on','null')),{}
    def dispatch(url,token,req):
        with lock: calls.append((url,token,req))
        return 'accepted','OK'
    def send(http,cfg,key,path,body):
        with lock:sends.append((cfg.client_id,key,body))
    monkeypatch.setattr(wa.engine,'model_plan',model)
    monkeypatch.setattr(wa.engine,'dispatch',dispatch)
    monkeypatch.setattr(wa,'evolution',send)
    def job(n):
        i=n%2; cid=ids[i]; body=event(f'Savant, ligue teste-{i}-{n//4}',mid=f'msg-{n//4}',sender=sender);body['instance']=f'instance-{i}'
        result=wa.claim(cid,f'token-{i}',body)
        if result:wa.process(cid,*result)
        return bool(result)
    try:
        # Each pair of duplicate events shares tenant, sender, group and message ID.
        start=perf_counter()
        with ThreadPoolExecutor(max_workers=count) as pool:
            gate=Barrier(count)
            def simultaneous(n):gate.wait(timeout=30);return job(n)
            accepted=sum(pool.map(simultaneous,range(count)))
        expected=len({(n%2,n//4) for n in range(count)})
        assert accepted==expected==len(calls)==len(sends)==len(models)
        for i,ctx,cat,message in models:
            assert ctx['nome_usuario']==f'User {i}'
            assert [p['preferencia'] for p in ctx['preferencias']]==[f'preferencia-{i}']
            assert [d['id'] for d in cat['devices']]==[f'device-{i}']
            assert all(f'teste-{i}-' in h['pedido'] for h in ctx['historico_recente'])
        for url,token,req in calls:
            i=int(token[-1]);assert url==f'https://tenant-{i}.invalid';assert req[0][0]==f'/api/v1/devices/device-{i}/actions'
        for cid,key,body in sends:assert key==f'evo-{ids.index(cid)}' and body['number']==GROUP
        with factory() as db:
            rows=db.scalars(select(WhatsAppRun)).all();assert len(rows)==expected and all(r.status=='accepted' for r in rows)
        body=event(mid='wrong-token');body['instance']='instance-0'
        with pytest.raises(HTTPException) as exc:wa.claim(ids[0],'token-1',body)
        assert exc.value.status_code==401
        print(f'\n{count} simultaneous submissions: {accepted} unique, {count-accepted} duplicates, {perf_counter()-start:.2f}s')
    finally:db_engine.dispose()
