"""Authenticated Evolution webhook; group allowlist, dedup, isolated conversation."""
import base64
import hashlib
import hmac
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from time import perf_counter
from urllib.parse import quote
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from app.api.admin import local_only, require_admin, find_client
from app.agent import engine
from app.agent.models import AISettings
from app.agent.whatsapp_models import WhatsAppConfig, WhatsAppRun
from app.database.connection import get_db, SessionLocal
from app.savant import catalog as crypto
from app.savant.models import SavantIntegration
from app.clients.models import Client

router=APIRouter(include_in_schema=False)
MAX_BODY=16*1024*1024
MAX_AUDIO=10*1024*1024
RECENT=('reply','accepted','scene_saved','partial','unknown','rejected')

def now(): return datetime.now(timezone.utc).replace(tzinfo=None)
def digest(s): return hashlib.sha256(s.encode()).hexdigest()

def public(row):
    return {'base_url':row.base_url if row else '', 'instance':row.instance if row else '', 'assistant':row.assistant if row else 'Savant', 'groups':row.groups if row else [], 'enabled':bool(row and row.enabled), 'has_key':bool(row and row.encrypted_key), 'has_groq':bool(row and row.encrypted_groq), 'has_webhook':bool(row and row.webhook_hash)}

class ConfigInput(BaseModel):
    base_url:str=Field(max_length=500)
    instance:str=Field(min_length=1,max_length=120,pattern=r'^[a-zA-Z0-9_.-]+$')
    assistant:str=Field(min_length=1,max_length=80)
    groups:list[str]=Field(min_length=1,max_length=100)
    api_key:str=Field(default='',max_length=4096)
    groq_key:str=Field(default='',max_length=4096)
    webhook_token:str=Field(default='',max_length=256)
    enabled:bool=False

@router.get('/admin/clients/{cid}/whatsapp',dependencies=[Depends(local_only)])
def get_config(cid:UUID, request:Request, db:Session=Depends(get_db)):
    require_admin(request,db);find_client(db,str(cid));return public(db.get(WhatsAppConfig,str(cid)))

@router.post('/admin/clients/{cid}/whatsapp',dependencies=[Depends(local_only)])
def set_config(cid:UUID,p:ConfigInput,request:Request,db:Session=Depends(get_db)):
    require_admin(request,db);cid=str(cid);find_client(db,cid);old=db.get(WhatsAppConfig,cid)
    if not all(re.fullmatch(r'[0-9-]{5,60}@g\.us',g) for g in p.groups):raise HTTPException(422,'Informe IDs de grupos válidos, terminados em @g.us.')
    if not p.assistant.strip() or any(ord(c)<32 for c in p.assistant):raise HTTPException(422,'Nome do assistente inválido.')
    if not old and (not p.api_key or not p.webhook_token):raise HTTPException(422,'Informe a chave Evolution e o token do webhook.')
    if p.webhook_token and (len(p.webhook_token)<32 or not re.fullmatch(r'[A-Za-z0-9_-]+',p.webhook_token)):raise HTTPException(422,'Token do webhook: mínimo 32 caracteres, letras, números, hífen ou sublinhado.')
    for k in (p.api_key,p.groq_key):
        if k and (not k.isascii() or any(ord(c)<33 or ord(c)>126 for c in k)):raise HTTPException(422,'Credencial inválida.')
    if p.enabled:
        s=db.get(SavantIntegration,cid)
        if not s or not s.catalog or not db.get(AISettings,1):raise HTTPException(422,'Configure a IA e sincronize o catálogo antes de ativar o WhatsApp.')
    try:
        url=crypto.normalize_url(p.base_url)
        # Existing Savant/AI credentials depend on this key. Never replace it silently.
        if old or db.scalar(select(SavantIntegration.client_id).limit(1)) or db.get(AISettings,1):crypto.cipher()
        values=dict(base_url=url,instance=p.instance,assistant=p.assistant.strip(),groups=sorted(set(p.groups)),enabled=p.enabled,revision=str(uuid4()),encrypted_key=crypto.encrypt_token(p.api_key) if p.api_key else old.encrypted_key,encrypted_groq=crypto.encrypt_token(p.groq_key) if p.groq_key else (old.encrypted_groq if old else None),webhook_hash=digest(p.webhook_token) if p.webhook_token else old.webhook_hash)
    except (crypto.CatalogError,OSError,ValueError):raise HTTPException(422,'Confira a URL e a chave de proteção local.') from None
    if old:
        for k,v in values.items():setattr(old,k,v)
    else:old=WhatsAppConfig(client_id=cid,**values);db.add(old)
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Esta instância Evolution já pertence a outra instalação.') from None
    return public(old)

def parse_event(body,cfg):
    if not isinstance(body,dict):return None
    if str(body.get('event','')).lower().replace('_','.').replace('-','.')!='messages.upsert' or body.get('instance')!=cfg.instance:return None
    d=body.get('data'); d=d if isinstance(d,dict) else {}; k=d.get('key');k=k if isinstance(k,dict) else {};m=d.get('message');m=m if isinstance(m,dict) else {}
    group=k.get('remoteJid');mid=k.get('id')
    if group not in cfg.groups or not isinstance(mid,str) or not re.fullmatch(r'[-\w]{1,180}',mid,flags=re.ASCII):return None
    if type(k.get('fromMe')) is not bool:return None
    try:
        t=float(d.get('messageTimestamp')); t=t/1000 if t>1e12 else t
        age=datetime.now(timezone.utc).timestamp()-t
        if not -60<=age<=300:return None
    except (ValueError,TypeError,OverflowError):return None
    def jid(v):
        if not isinstance(v,str):return ''
        v=re.sub(r'^(\d+):\d+(@(?:s\.whatsapp\.net|lid))$',r'\1\2',v)
        return v if re.fullmatch(r'\d{1,30}@(?:s\.whatsapp\.net|lid)',v) else ''
    ids={jid(v) for v in (k.get('participant'),k.get('participantAlt'),d.get('participant'))}-{''}
    if not ids and k['fromMe']:ids={jid(body.get('sender'))}-{''}
    pn={v for v in ids if v.endswith('@s.whatsapp.net')};lid=ids-pn
    if len(pn)>1 or len(lid)>1 or not ids:return None
    sender=next(iter(pn or lid));ext=m.get('extendedTextMessage');ext=ext if isinstance(ext,dict) else {}
    text=m.get('conversation') or ext.get('text') or ''
    if not isinstance(text,str):return None
    text=text.strip()[:4000]
    if re.match(r'^\[(?:IMBR Savant|Savant AI)\]',text,re.I):return None
    audio=isinstance(m.get('audioMessage'),dict) and d.get('messageType') in (None,'audioMessage')
    if not text and not audio:return None
    name=d.get('pushName','');name=' '.join(''.join(c if c.isalpha() or c in " .'-" else ' ' for c in name).split())[:80] if isinstance(name,str) else ''
    media=m.get('base64') or (m['audioMessage'].get('base64') if audio else None) or d.get('base64')
    return dict(group=group,mid=mid,sender=sender,name=name,text=text,audio=audio,key={x:k[x] for x in ('id','remoteJid','fromMe','participant','participantAlt') if x in k},media=media if audio else None)

async def read_body(request):
    raw=bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>MAX_BODY:raise HTTPException(413,'Evento muito grande.')
    try:return json.loads(raw)
    except (ValueError,UnicodeError):raise HTTPException(400,'Evento inválido.') from None

def claim(cid,token,body):
    with SessionLocal() as db:
        cfg=db.get(WhatsAppConfig,cid)
        if not cfg or not token or len(token)>256 or not hmac.compare_digest(cfg.webhook_hash,digest(token)):raise HTTPException(401,'Não autorizado.')
        if not cfg.enabled:return None
        evt=parse_event(body,cfg)
        if not evt:return None
        rid=digest(cid+'|'+cfg.instance+'|'+evt['group']+'|'+evt['mid'])
        db.add(WhatsAppRun(id=rid,client_id=cid,group_jid=evt['group'],sender=evt['sender'],created_at=now(),status='processing'))
        try:db.commit()
        except IntegrityError:db.rollback();return None
        return rid,cfg.revision,evt

@router.post('/webhooks/whatsapp/{cid}',status_code=202)
async def webhook(cid:UUID,request:Request,tasks:BackgroundTasks):
    token=request.headers.get('X-Savant-Webhook-Token','')
    if not token or len(token)>256:raise HTTPException(401,'Não autorizado.')
    event=await read_body(request)
    job=await run_in_threadpool(claim,str(cid),token,event)
    if job:tasks.add_task(process,str(cid),*job)
    return {'status':'received'}

def fold(s):return ''.join(c for c in unicodedata.normalize('NFD',s.casefold()) if unicodedata.category(c)!='Mn')
def addressed(message,name,audio=False):
    text=fold(message); n=fold(name)
    if re.search(r'(?<!\w)'+re.escape(n)+r'(?!\w)',text):return True
    return audio and n=='savant' and bool(re.match(r'^(?:(?:oi|ola|bom dia|boa tarde|boa noite)[, ]+)?savan(?:te)?\b',text))

def evolution(http,cfg,key,path,body):
    r=http.post(cfg.base_url+path+'/'+quote(cfg.instance,safe=''),headers={'apikey':key},json=body)
    r.raise_for_status();return r

def audio_text(http,cfg,key,groq,evt):
    if not groq:raise ValueError('Groq não configurada')
    def decode(raw):
        if not isinstance(raw,str) or len(raw)>MAX_AUDIO*4//3+8:raise ValueError('Áudio inválido')
        data=base64.b64decode(raw,validate=True)
        if not data.startswith(b'OggS') or len(data)>MAX_AUDIO:raise ValueError('Áudio inválido')
        return data
    try:data=decode(evt['media'])
    except (ValueError,TypeError):data=decode(evolution(http,cfg,key,'/chat/getBase64FromMediaMessage',{'message':{'key':evt['key']},'convertToMp4':False}).json().get('base64'))
    r=http.post('https://api.groq.com/openai/v1/audio/transcriptions',headers={'Authorization':'Bearer '+groq},files={'file':('audio.ogg',data,'audio/ogg')},data={'model':'whisper-large-v3-turbo','language':'pt','response_format':'json','temperature':'0','prompt':'Português brasileiro. Automação residencial. Nome próprio: '+cfg.assistant+'.'})
    r.raise_for_status();text=r.json().get('text')
    if not isinstance(text,str) or not text.strip():raise ValueError('Transcrição vazia')
    return text.strip()[:4000]


def process(cid,rid,revision,evt):
    start=perf_counter(); status='blocked'; answer=''; metrics={}; labels=[]; message=evt['text']; delivery='not_sent'; dispatch_started=False
    with SessionLocal() as db:
        try:
            cfg=db.get(WhatsAppConfig,cid);client=db.get(Client,cid);s=db.get(SavantIntegration,cid);ai=db.get(AISettings,1)
            if not cfg or not cfg.enabled or cfg.revision!=revision or not s or not s.catalog or not ai or not client:raise ValueError('Configuração indisponível')
            key=crypto.decrypt_token(cfg.encrypted_key); groq=crypto.decrypt_token(cfg.encrypted_groq) if cfg.encrypted_groq else ''; token=crypto.decrypt_token(s.encrypted_token); aikey=crypto.decrypt_token(ai.encrypted_key)
            cat,url,srev=s.catalog,s.base_url,s.revision; model,effort,tz=ai.model,ai.effort,client.timezone
            recent=db.scalars(select(WhatsAppRun).where(WhatsAppRun.client_id==cid,WhatsAppRun.group_jid==evt['group'],WhatsAppRun.sender==evt['sender'],WhatsAppRun.created_at>=now()-timedelta(minutes=15),WhatsAppRun.status.in_(RECENT),WhatsAppRun.message.is_not(None)).order_by(WhatsAppRun.created_at.desc()).limit(4)).all()
            history=[{'pedido':r.message[:1200],'resposta':str((r.result or {}).get('reply',''))[:800],'status':r.status} for r in reversed(recent)]
            # Release DB connection before external I/O. Snapshot loaded values remain in memory.
            db.commit()
            with httpx.Client(timeout=httpx.Timeout(30,connect=5),follow_redirects=False,trust_env=False) as http:
                if evt['audio']:
                    a=perf_counter();message=audio_text(http,cfg,key,groq,evt);metrics['audio_ms']=round((perf_counter()-a)*1000)
                if not history and not addressed(message,cfg.assistant,evt['audio']):status='ignored';return
                ctx=engine.request_context.set({'timezone':tz,'agora':datetime.now(ZoneInfo(tz)).isoformat(timespec='seconds'),'historico_recente':history,'nome_usuario':evt['name'],'nome_assistente':cfg.assistant})
                try:
                    a=perf_counter();plan,usage=engine.model_plan(aikey,model,effort,cat,message);metrics.update(usage);metrics['ai_ms']=round((perf_counter()-a)*1000)
                    # UUID request id is required by existing Savant contract.
                    req,labels=engine.compile_plan(cat,plan,message,str(UUID(hex=rid[:32])))
                    if req:
                        fresh=db.get(WhatsAppConfig,cid,populate_existing=True); live=db.get(SavantIntegration,cid,populate_existing=True)
                        if not fresh or not fresh.enabled or fresh.revision!=revision or not live or live.revision!=srev or not live.catalog or live.catalog.get('version')!=cat.get('version'):raise engine.AgentError('A configuração mudou. Nenhum comando enviado.')
                        db.commit();dispatch_started=True;a=perf_counter();status,answer=engine.dispatch(url,token,req);metrics['savant_ms']=round((perf_counter()-a)*1000)
                        if status=='scene_saved':
                            try:
                                new=crypto.fetch_catalog(url,token);db.execute(update(SavantIntegration).where(SavantIntegration.client_id==cid,SavantIntegration.revision==srev).values(catalog=new,synced_at=now()));db.commit()
                            except Exception:db.rollback();answer+=' Sincronize o catálogo para atualizar a lista de cenas.'
                    else:status='reply';answer=plan['reply'] or 'Como posso ajudar?'
                except (engine.AgentError,crypto.CatalogError) as exc:answer=str(exc);status='unknown' if dispatch_started else 'blocked'
                finally:engine.request_context.reset(ctx)
                # No automatic retries for a send or physical command.
                latest=db.get(WhatsAppConfig,cid,populate_existing=True)
                if not latest or not latest.enabled or latest.revision!=revision:return
                db.commit()
                try:evolution(http,cfg,key,'/message/sendText',{'number':evt['group'],'text':'[IMBR Savant] '+cfg.assistant+': '+answer});delivery='sent'
                except (httpx.HTTPError,ValueError):delivery='unknown'
        except Exception:
            db.rollback();status='unknown' if dispatch_started else 'blocked';answer='Falha ao processar a mensagem. Confira o resultado antes de repetir.' if dispatch_started else 'Não foi possível preparar a mensagem. Nenhum comando enviado.'
        finally:
            row=db.get(WhatsAppRun,rid)
            if row:
                row.status=status;row.message=message if status!='ignored' else None;row.result={'reply':answer,'actions':labels,'delivery':delivery,'metrics':{**metrics,'total_ms':round((perf_counter()-start)*1000)}};db.commit()
