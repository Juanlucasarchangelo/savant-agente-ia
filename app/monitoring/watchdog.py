"""Read-only communication supervision. Never sends messages or commands."""
import asyncio
import hashlib
import hmac
import logging
import sqlite3
import threading
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from sqlalchemy import select, func

from app.agent.whatsapp_models import WhatsAppConfig, WhatsAppRun
from app.clients.models import Client
from app.core.diagnostics import transport_error
from app.database.connection import SessionLocal
from app.savant.models import SavantIntegration
from app.savant import catalog as crypto

INTERVAL = 30
THRESHOLD = 3
DB_PATH = Path(__file__).resolve().parents[2] / 'data' / 'watchdog.sqlite3'
log = logging.getLogger(__name__)


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def store(path=None):
    path = Path(path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.executescript('''
    CREATE TABLE IF NOT EXISTS checks (cid TEXT, service TEXT, status TEXT NOT NULL,
       detail TEXT NOT NULL, checked_at TEXT NOT NULL, failures INTEGER NOT NULL,
       first_failure TEXT, PRIMARY KEY(cid,service));
    CREATE TABLE IF NOT EXISTS incidents (id INTEGER PRIMARY KEY, cid TEXT NOT NULL,
       service TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT, detail TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS watchdog_incident_open ON incidents(cid,service,ended_at);
    ''')
    return db


def record(db, cid, service, ok, detail, at=None):
    at = at or timestamp()
    old = db.execute('SELECT * FROM checks WHERE cid=? AND service=?',(cid,service)).fetchone()
    failures = 0 if ok else (old['failures'] if old else 0) + 1
    first = None if ok else ((old['first_failure'] if old else None) or at)
    status = 'ok' if ok else 'failure' if failures >= THRESHOLD else 'warning'
    if ok:
        closed=db.execute('UPDATE incidents SET ended_at=? WHERE cid=? AND service=? AND ended_at IS NULL',(at,cid,service))
        if closed.rowcount: log.info('Watchdog: comunicação restabelecida %s (%s)', service, cid)
    else:
        opened = db.execute('SELECT 1 FROM incidents WHERE cid=? AND service=? AND ended_at IS NULL',(cid,service)).fetchone()
        if not opened:
            db.execute('INSERT INTO incidents(cid,service,started_at,detail) VALUES(?,?,?,?)',(cid,service,first,detail))
            log.warning('Watchdog: falha observada %s (%s)', service, cid)
    db.execute('''INSERT INTO checks VALUES(?,?,?,?,?,?,?) ON CONFLICT(cid,service) DO UPDATE SET
      status=excluded.status,detail=excluded.detail,checked_at=excluded.checked_at,
      failures=excluded.failures,first_failure=excluded.first_failure''',(cid,service,status,detail,at,failures,first))


def check_call(fn, service):
    try:
        return fn()
    except httpx.HTTPError as exc:
        return False, transport_error(service, exc)
    except (ValueError, TypeError, crypto.CatalogError):
        return False, service + ': configuração, credencial ou resposta inválida.'
    except Exception:
        return False, service + ': falha inesperada na verificação.'


def savant_check(http, cfg):
    # Existing authenticated read route. No action, no catalog replacement, no redirects.
    token = crypto.decrypt_token(cfg['encrypted_token'])
    with http.stream('GET',crypto.normalize_url(cfg['base_url'])+'/api/v1/catalog',headers={'Authorization':'Bearer '+token,'Accept':'application/json'}) as response:
        response.raise_for_status()
        if response.status_code != 200 or 'json' not in response.headers.get('content-type','').lower():
            return False,'Savant: resposta inesperada do catálogo.'
    return True,'DNS, HTTPS e acesso ao endpoint do catálogo responderam (corpo não validado).'


def evolution_state(http, cfg):
    key = crypto.decrypt_token(cfg['encrypted_key'])
    url = crypto.normalize_url(cfg['base_url'])+'/instance/connectionState/'+quote(cfg['instance'],safe='')
    r = http.get(url,headers={'apikey':key}); r.raise_for_status()
    data = r.json(); instance = data.get('instance') if isinstance(data,dict) else None
    if not isinstance(instance,dict) or instance.get('state') != 'open':
        return False,'Evolution: sessão WhatsApp não está em estado open.'
    return True,'Evolution respondeu; sessão open. Recebimento efetivo não comprovado.'


def webhook_config(http,cid,cfg,savant):
    key = crypto.decrypt_token(cfg['encrypted_key'])
    r = http.get(crypto.normalize_url(cfg['base_url'])+'/webhook/find/'+quote(cfg['instance'],safe=''),headers={'apikey':key})
    r.raise_for_status(); data=r.json()
    if not isinstance(data,dict): return False,'Evolution: resposta de webhook incompatível.'
    if data.get('enabled') is not True: return False,'Evolution: webhook desabilitado.'
    events=data.get('events')
    if not isinstance(events,list) or 'MESSAGES_UPSERT' not in events: return False,'Evolution: MESSAGES_UPSERT ausente.'
    if data.get('webhookByEvents') is not False or data.get('webhookBase64') is not False: return False,'Evolution: opções de webhook divergentes.'
    u=urlsplit(data.get('url') or '')
    if u.scheme!='https' or not u.hostname or u.path!='/webhooks/whatsapp/'+cid or u.query or u.fragment or u.username or u.password:
        return False,'Evolution: URL do webhook divergente da instalação.'
    if savant and u.hostname==urlsplit(savant['base_url']).hostname: return False,'Evolution: webhook aponta para o host Savant.'
    headers=data.get('headers'); values=[v for k,v in headers.items() if isinstance(k,str) and k.lower()=='x-savant-webhook-token'] if isinstance(headers,dict) else []
    if len(values)!=1 or not isinstance(values[0],str) or not hmac.compare_digest(hashlib.sha256(values[0].encode()).hexdigest(),cfg['webhook_hash']):
        return False,'Evolution: token do webhook divergente.'
    return True,'Configuração e token conferem; entrega externa não comprovada.'


def gateway_check(http):
    # The existing restricted gateway deliberately exposes no GET health route.
    r=http.get('http://127.0.0.1:8001/')
    return (True,'Gateway local respondeu HTTP 404, esperado para a raiz.') if r.status_code==404 else (False,'Gateway local: resposta diferente de HTTP 404.')


def collect():
    # Do not hold DB transactions while contacting providers.
    with SessionLocal() as db:
        clients=db.execute(select(Client.id,Client.name,Client.administratively_disabled)).all()
        rows=[]
        for cid,name,disabled in clients:
            if disabled: continue
            s=db.get(SavantIntegration,cid); w=db.get(WhatsAppConfig,cid)
            savant={k:getattr(s,k) for k in ('base_url','encrypted_token')} if s else None
            wa={k:getattr(w,k) for k in ('base_url','instance','encrypted_key','webhook_hash')} if w and w.enabled else None
            rows.append((cid,savant,wa))
    return rows


_cycle_lock = threading.Lock()
_last_cycle = 0.0

def cycle(path=None):
    global _last_cycle
    if not _cycle_lock.acquire(blocking=False):
        return False
    try:
        if path is None and time.monotonic() - _last_cycle < 5:
            return False
        _collect_cycle(path)
        if path is None: _last_cycle = time.monotonic()
        return True
    finally:
        _cycle_lock.release()

def _collect_cycle(path=None):
    results=[]
    try:
        rows=collect(); results.append(('@system','mysql',True,'MySQL e configurações acessíveis.'))
    except Exception:
        rows=None; results.append(('@system','mysql',False,'MySQL: não foi possível consultar as instalações.'))
    with httpx.Client(timeout=httpx.Timeout(5,connect=3),follow_redirects=False,trust_env=False) as http:
        results.append(('@system','gateway',*check_call(lambda:gateway_check(http),'Gateway local')))
        for cid,savant,wa in rows or []:
            if savant: results.append((cid,'savant',*check_call(lambda:savant_check(http,savant),'API Savant')))
            if wa:
                results.append((cid,'evolution',*check_call(lambda:evolution_state(http,wa),'Evolution')))
                results.append((cid,'webhook',*check_call(lambda:webhook_config(http,cid,wa,savant),'Webhook')))
    db=store(path)
    try:
        with db:
            active={(cid,service) for cid,service,*_ in results}
            if rows is not None:
                for r in db.execute('SELECT cid,service FROM checks').fetchall():
                    if (r['cid'],r['service']) not in active:
                        # Configuration removed/disabled: do not mark as a recovery.
                        db.execute('UPDATE checks SET status=?,detail=?,failures=0,first_failure=NULL WHERE cid=? AND service=?',('inactive','Monitoramento suspenso por configuração.',r['cid'],r['service']))
            for cid,service,ok,detail in results: record(db,cid,service,ok,detail)
    finally: db.close()


async def run():
    while True:
        start=asyncio.get_running_loop().time()
        try: await asyncio.to_thread(cycle)
        except asyncio.CancelledError: raise
        except Exception: log.error('Watchdog: falha interna de monitoramento.')
        await asyncio.sleep(max(1,INTERVAL-(asyncio.get_running_loop().time()-start)))


def snapshot(db_session,path=None):
    db=store(path)
    try:
        checks=[dict(r) for r in db.execute('SELECT * FROM checks ORDER BY cid,service')]
        incidents=[dict(r) for r in db.execute('SELECT * FROM incidents ORDER BY id DESC LIMIT 100')]
    finally: db.close()
    clients={cid:name for cid,name in db_session.execute(select(Client.id,Client.name))}
    traffic=[]
    for cid,name in clients.items():
        row=db_session.execute(select(WhatsAppRun.created_at,WhatsAppRun.status).where(WhatsAppRun.client_id==cid).order_by(WhatsAppRun.created_at.desc()).limit(1)).first()
        sent=db_session.scalar(select(func.max(WhatsAppRun.created_at)).where(WhatsAppRun.client_id==cid,WhatsAppRun.result['delivery'].as_string()=='sent'))
        stale=db_session.scalar(select(func.count()).select_from(WhatsAppRun).where(WhatsAppRun.client_id==cid,WhatsAppRun.status=='processing',WhatsAppRun.created_at<datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(minutes=5)))
        traffic.append(dict(cid=cid,client=name,last_event=row[0].isoformat()+'Z' if row else None,last_status=row[1] if row else None,last_sent_event=sent.isoformat()+'Z' if sent else None,processing_over_5m=stale))
    for r in checks+incidents: r['client']=clients.get(r['cid'],'Infraestrutura' if r['cid']=='@system' else 'Instalação removida')
    for r in checks:
        if r['status']!='inactive' and datetime.now(timezone.utc)-datetime.fromisoformat(r['checked_at'])>timedelta(seconds=90):
            r['status']='stale'
    return dict(checks=checks,incidents=incidents,traffic=traffic,interval_seconds=INTERVAL,generated_at=timestamp())
