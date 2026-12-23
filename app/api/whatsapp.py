"""Authenticated Evolution webhook; group allowlist, dedup, shared group sessions."""
import base64
import hashlib
import hmac
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from time import perf_counter
from threading import Lock
from weakref import WeakValueDictionary
from urllib.parse import quote, urlsplit
from uuid import UUID, uuid4
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
from app.core.diagnostics import transport_error
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from app.api.admin import local_only, require_admin, find_client
from app.agent import engine, personality, response as natural_response
from app.memory import service as memory
from app.knowledge import service as knowledge
from app.agent.models import AISettings
from app.agent.whatsapp_models import WhatsAppConfig, WhatsAppRun
from app.database.connection import get_db, SessionLocal
from app.savant import catalog as crypto
from app.savant.models import SavantIntegration
from app.clients.models import Client
from app.users import access

router=APIRouter(include_in_schema=False)
MAX_BODY=16*1024*1024
MAX_AUDIO=10*1024*1024
RECENT=('reply','accepted','scene_saved','partial','unknown','rejected')
SESSION_TTL=timedelta(minutes=15)
GROUP_CONTEXT_LIMIT=12
# A single Uvicorn agent process serializes turns for the same installation
# and group. Separate groups/clients can proceed concurrently. Weak values
# prevent a growing registry of idle groups.
_turn_locks=WeakValueDictionary()
_turn_locks_guard=Lock()

def group_turn_lock(cid,group):
    with _turn_locks_guard:
        lock=_turn_locks.get((cid,group))
        if lock is None:
            lock=Lock()
            _turn_locks[(cid,group)]=lock
        return lock

def conversation_context(db,cid,group,sender,cfg,permissions):
    cutoff=now()-SESSION_TTL
    base=select(WhatsAppRun).where(
        WhatsAppRun.client_id==cid,WhatsAppRun.group_jid==group,
        WhatsAppRun.created_at>=cutoff,WhatsAppRun.message.is_not(None))
    group_mode=cfg.interaction_mode=='continuous'
    if not group_mode:base=base.where(WhatsAppRun.sender==sender)
    def authorized(row):
        # A newly configured connection or deployment requires a fresh wake;
        # old sessions cannot cross a configuration change.
        result=row.result or {}
        return (access.member_for(permissions,row.sender) is not None and
                result.get('conversation_revision')==cfg.revision and
                result.get('conversation_access_revision')==permissions['revision'] and
                isinstance(result.get('conversation_session'),str))
    def rows_for(statuses,limit):
        return [r for r in db.scalars(base.where(WhatsAppRun.status.in_(statuses)).order_by(WhatsAppRun.created_at.desc(),WhatsAppRun.id.desc()).limit(limit)).all() if authorized(r)]
    activity=rows_for((*RECENT,'silenced'),200)
    # Only actual interactions renew the 15-minute inactivity window.
    # Observations of other people talking do not keep the assistant awake.
    active=bool(activity and activity[0].status!='silenced')
    if not active:return None,[],[]
    session_id=activity[0].result['conversation_session']
    closed=next((r.created_at for r in activity if r.status=='silenced'),None)
    recent=[r for r in rows_for((*RECENT,'observed') if group_mode else RECENT,200) if r.result.get('conversation_session')==session_id]
    if closed is not None:recent=[r for r in recent if r.created_at>closed]
    recent=recent[:GROUP_CONTEXT_LIMIT if group_mode else 4]
    history=[]; personal=[]
    for r in reversed(recent):
        result=r.result or {}
        participant=access.member_for(permissions,r.sender)
        item={'pedido':r.message[:1200],
              'resposta':str(result.get('reply',''))[:800] if result.get('delivery')=='sent' else '',
              'status':r.status,
              'participante':participant.get('name') or result.get('sender_name') or 'Participante',
              'mesmo_usuario':r.sender==sender}
        history.append(item)
        # Evidence for personal learning is never taken from another person's
        # utterances, even if the shared context contains them.
        if r.sender==sender:personal.append(item)
    return session_id,history,personal

def now(): return datetime.now(timezone.utc).replace(tzinfo=None)
def digest(s): return hashlib.sha256(s.encode()).hexdigest()

def public(row):
    return {'base_url':row.base_url if row else '', 'instance':row.instance if row else '', 'assistant':row.assistant if row else 'Savant', 'groups':row.groups if row else [], 'enabled':bool(row and row.enabled), 'interaction_mode':row.interaction_mode if row else 'direct', 'has_key':bool(row and row.encrypted_key), 'has_groq':bool(row and row.encrypted_groq), 'has_webhook':bool(row and row.webhook_hash)}

class ConfigInput(BaseModel):
    base_url:str=Field(max_length=500)
    instance:str=Field(min_length=1,max_length=120,pattern=r'^[a-zA-Z0-9_.-]+$')
    assistant:str=Field(min_length=1,max_length=80)
    groups:list[str]=Field(min_length=1,max_length=100)
    api_key:str=Field(default='',max_length=4096)
    groq_key:str=Field(default='',max_length=4096)
    webhook_token:str=Field(default='',max_length=256)
    enabled:bool=False
    interaction_mode:Literal['direct','continuous']='direct'

@router.get('/admin/clients/{cid}/whatsapp',dependencies=[Depends(local_only)])
def get_config(cid:UUID, request:Request, db:Session=Depends(get_db)):
    require_admin(request,db);find_client(db,str(cid));return public(db.get(WhatsAppConfig,str(cid)))

@router.get('/admin/clients/{cid}/whatsapp/diagnostics', dependencies=[Depends(local_only)])
def diagnose_whatsapp(cid: UUID, request: Request, db: Session = Depends(get_db)):
    """Read saved Evolution state only; never transmit a WhatsApp message."""
    require_admin(request, db)
    cid = str(cid)
    client = find_client(db, cid)
    cfg = db.get(WhatsAppConfig, cid)
    savant = db.get(SavantIntegration, cid)
    checks = []
    def add(level, message): checks.append({'level': level, 'message': message})
    if client.administratively_disabled: add('error', 'Instalação desativada pelo administrador.')
    if not cfg:
        add('error', 'WhatsApp: configuração ainda não salva.')
        return {'checks': checks}
    if not cfg.enabled: add('error', 'WhatsApp: atendimento desabilitado na instalação.')
    if not cfg.groups: add('error', 'WhatsApp: nenhum grupo autorizado.')
    if not cfg.encrypted_groq: add('warning', 'Groq: chave não configurada. Áudios não serão transcritos.')
    if not savant or not savant.catalog: add('error', 'Savant: conexão ou catálogo pendente.')
    if not db.get(AISettings, 1): add('error', 'OpenAI: configuração pendente.')
    last = db.scalar(select(WhatsAppRun.created_at).where(WhatsAppRun.client_id == cid).order_by(WhatsAppRun.created_at.desc()).limit(1))
    if last: add('info', 'Último evento registrado: ' + last.isoformat() + ' UTC.')
    else: add('warning', 'Nenhum evento registrado. Verifique o túnel do agente, grupo autorizado e envio da Evolution.')
    base, instance, encrypted, expected_hash = cfg.base_url, cfg.instance, cfg.encrypted_key, cfg.webhook_hash
    savant_url = savant.base_url if savant else None
    db.rollback()
    try:
        key = crypto.decrypt_token(encrypted)
    except crypto.CatalogError as exc:
        add('error', 'Evolution: ' + str(exc)); return {'checks': checks}
    suffix = '/' + quote(instance, safe='')
    with httpx.Client(timeout=httpx.Timeout(10, connect=5), follow_redirects=False, trust_env=False) as http:
        for kind, path in [('conexão', '/instance/connectionState'), ('webhook', '/webhook/find')]:
            try:
                response = http.get(base + path + suffix, headers={'apikey': key})
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict): raise ValueError()
                if kind == 'conexão':
                    state = data.get('instance')
                    if isinstance(state, dict) and state.get('state') == 'open': add('ok', 'Evolution: instância conectada ao WhatsApp.')
                    else: add('error', 'Evolution: instância não está conectada (estado diferente de open).')
                    continue
                if data.get('enabled') is not True: add('error', 'Evolution: webhook desabilitado.')
                events = data.get('events')
                if not isinstance(events, list) or 'MESSAGES_UPSERT' not in events: add('error', 'Evolution: evento MESSAGES_UPSERT ausente.')
                if data.get('webhookByEvents') is not False or data.get('webhookBase64') is not False: add('error', 'Evolution: desabilite webhookByEvents e webhookBase64.')
                u = urlsplit(data.get('url') or '')
                if u.scheme != 'https' or not u.hostname or u.path != '/webhooks/whatsapp/' + cid or u.query or u.fragment or u.username or u.password:
                    add('error', 'Evolution: URL do webhook inválida ou UUID diferente da instalação.')
                elif savant_url and u.hostname == urlsplit(savant_url).hostname:
                    add('error', 'Evolution: webhook aponta para o mesmo host da API Savant. Confira se usou o túnel do agente (porta 8001), não o do Savant.')
                else:
                    add('ok', 'Evolution: caminho do webhook corresponde à instalação. Confira se o domínio é o túnel atual do agente (porta 8001).')
                headers = data.get('headers')
                values = [v for k,v in headers.items() if isinstance(k,str) and k.lower()=='x-savant-webhook-token'] if isinstance(headers, dict) else []
                if len(values)!=1 or not isinstance(values[0],str) or not hmac.compare_digest(digest(values[0]),expected_hash):
                    add('error', 'Evolution: token do webhook ausente ou diferente do token salvo no agente.')
                else: add('ok', 'Evolution: token do webhook corresponde ao salvo no agente.')
            except httpx.HTTPError as exc:
                add('error', transport_error('Evolution ('+kind+')', exc))
            except (ValueError, TypeError):
                add('error', 'Evolution ('+kind+'): resposta inválida ou incompatível.')
    add('info', 'Consulta somente leitura. Não comprova que o túnel está acessível externamente nem que o WhatsApp entregará eventos.')
    return {'checks': checks}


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
        values=dict(base_url=url,instance=p.instance,assistant=p.assistant.strip(),groups=sorted(set(p.groups)),enabled=p.enabled,interaction_mode=p.interaction_mode,revision=str(uuid4()),encrypted_key=crypto.encrypt_token(p.api_key) if p.api_key else old.encrypted_key,encrypted_groq=crypto.encrypt_token(p.groq_key) if p.groq_key else (old.encrypted_groq if old else None),webhook_hash=digest(p.webhook_token) if p.webhook_token else old.webhook_hash)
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
    if re.match(r'^\[(?:IMBR(?: Savant)?|Savant AI)\]',text,re.I):return None
    audio=isinstance(m.get('audioMessage'),dict) and d.get('messageType') in (None,'audioMessage')
    if not text and not audio:return None
    name=d.get('pushName','');name=' '.join(''.join(c if c.isalpha() or c in " .'-" else ' ' for c in name).split())[:80] if isinstance(name,str) else ''
    media=m.get('base64') or (m['audioMessage'].get('base64') if audio else None) or d.get('base64')
    return dict(group=group,mid=mid,sender=sender,name=name,text=text,audio=audio,key={x:k[x] for x in ('id','remoteJid','fromMe','participant','participantAlt') if x in k},media=media if audio else None, event_timestamp=t, audio_seconds=m['audioMessage'].get('seconds') if audio else None)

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
        client=db.get(Client,cid)
        if not cfg.enabled or not client or client.administratively_disabled:return None
        evt=parse_event(body,cfg)
        if not evt:return None
        rid=digest(cid+'|'+cfg.instance+'|'+evt['group']+'|'+evt['mid'])
        db.add(WhatsAppRun(id=rid,client_id=cid,group_jid=evt['group'],sender=evt['sender'],created_at=now(),status='processing'))
        try:db.commit()
        except IntegrityError:db.rollback();return None
        return rid,cfg.revision,evt

@router.post('/webhooks/whatsapp/{cid}',status_code=202)
async def webhook(cid:UUID,request:Request,tasks:BackgroundTasks):
    received=perf_counter()
    tokens=request.headers.getlist('X-Savant-Webhook-Token')
    token=tokens[0] if len(tokens)==1 else ''
    if not token or len(token)>256:raise HTTPException(401,'Não autorizado.')
    event=await read_body(request)
    job=await run_in_threadpool(claim,str(cid),token,event)
    if job:
        job[2]['_received_monotonic']=received
        tasks.add_task(process,str(cid),*job)
    return {'status':'received'}

def fold(s):return ''.join(c for c in unicodedata.normalize('NFD',s.casefold()) if unicodedata.category(c)!='Mn')
WAKE_SEPARATOR = r"[\s,.!?:;…—–-]"

def addressed(message,name,audio=False):
    text=fold(message).strip(); n=fold(name.strip())
    if not n:return False
    names=re.escape(n)
    if audio and n=='savant':names=r'savan(?:t|te)?'
    # Bare article-like vocatives require a pause marker after the name.
    prefix = r'(?:(?:oi|ola|ei|bom dia|boa tarde|boa noite)'+WAKE_SEPARATOR+r'+)?'
    return bool(re.match(r'^'+prefix+names+r'(?=$|'+WAKE_SEPARATOR+r')',text) or
                re.match(r'^o'+WAKE_SEPARATOR+r'+'+names+r'(?=$|\s*[,.!?:;…—–-])',text))

def silence(message,name,audio=False):
    if not addressed(message,name,audio):return False
    text=fold(message).strip()
    n=re.escape(fold(name.strip()))
    if audio and fold(name.strip())=='savant':n=r'savan(?:t|te)?'
    return bool(re.fullmatch(r'(?:(?:o|oi|ola|ei|bom dia|boa tarde|boa noite)'+WAKE_SEPARATOR+r'+)?'+n+WAKE_SEPARATOR+r'+(?:fique em silencio|encerre a conversa|pare de responder|pare|silencio)[.!? ]*',text))

def evolution(http,cfg,key,path,body):
    r=http.post(cfg.base_url+path+'/'+quote(cfg.instance,safe=''),headers={'apikey':key},json=body)
    r.raise_for_status();return r

def audio_text(http,cfg,key,groq,evt,metrics=None):
    metrics={} if metrics is None else metrics
    if not groq:raise ValueError('Groq não configurada')
    def decode(raw):
        if not isinstance(raw,str) or len(raw)>MAX_AUDIO*4//3+8:raise ValueError('Áudio inválido')
        data=base64.b64decode(raw,validate=True)
        if not data.startswith(b'OggS') or len(data)>MAX_AUDIO:raise ValueError('Áudio inválido')
        return data
    a=perf_counter()
    try:
        try:data=decode(evt['media'])
        except (ValueError,TypeError):data=decode(evolution(http,cfg,key,'/chat/getBase64FromMediaMessage',{'message':{'key':evt['key']},'convertToMp4':False}).json().get('base64'))
    finally:metrics['audio_download_ms']=round((perf_counter()-a)*1000)
    a=perf_counter()
    try:r=http.post('https://api.groq.com/openai/v1/audio/transcriptions',headers={'Authorization':'Bearer '+groq},files={'file':('audio.ogg',data,'audio/ogg')},data={'model':'whisper-large-v3-turbo','language':'pt','response_format':'json','temperature':'0','prompt':'Português brasileiro. Automação residencial. Nome próprio: '+cfg.assistant+'.'})
    finally:metrics['transcription_ms']=round((perf_counter()-a)*1000)
    r.raise_for_status();text=r.json().get('text')
    metrics['transcription_ok']=True
    if not isinstance(text,str) or not text.strip():raise ValueError('Transcrição vazia')
    return text.strip()[:4000]


def process(cid,rid,revision,evt):
    # Prevent simultaneous participants from planning against stale group
    # context, or racing an explicit request to end the group session.
    with group_turn_lock(cid,evt['group']):
        return _process_turn(cid,rid,revision,evt)


def _process_turn(cid,rid,revision,evt):
    start=perf_counter(); status='blocked'; answer=''; metrics={}; labels=[]; feedback_details=[]; message=evt['text']; delivery='not_sent'; dispatch_started=False; model=None; conversation_session=None; access_revision=None
    received=evt.get('_received_monotonic')
    if received is not None:metrics['queue_ms']=round(max(0,start-received)*1000)
    stamp=evt.get('event_timestamp')
    if isinstance(stamp,(int,float)):
        age=datetime.now(timezone.utc).timestamp()-stamp
        if age>=0:metrics['ingress_ms']=round(age*1000)
    seconds=evt.get('audio_seconds')
    if type(seconds) in (int,float) and 0<seconds<=86400:metrics['audio_seconds']=seconds
    with SessionLocal() as db:
        try:
            cfg=db.get(WhatsAppConfig,cid);client=db.get(Client,cid);s=db.get(SavantIntegration,cid);ai=db.get(AISettings,1)
            if not client or client.administratively_disabled:
                answer='Instalação desativada pelo administrador. Atendimento bloqueado.';return
            if not cfg or not cfg.enabled or cfg.revision!=revision:
                answer='WhatsApp desabilitado ou configuração alterada. Nenhum comando enviado.';return
            if not s or not s.catalog:
                answer='Savant: configure a conexão e sincronize o catálogo.';return
            if not ai:
                answer='OpenAI: configure a inteligência artificial.';return
            permissions=access.policy(db,cid)
            access_revision=permissions['revision']
            member=access.member_for(permissions,evt['sender'])
            if member is None:
                answer='Usuário sem acesso à instalação.';status='blocked';return
            display_name=member['name'] or evt['name']
            key=crypto.decrypt_token(cfg.encrypted_key); groq=crypto.decrypt_token(cfg.encrypted_groq) if cfg.encrypted_groq else ''; token=crypto.decrypt_token(s.encrypted_token); aikey=crypto.decrypt_token(ai.encrypted_key)
            cat,url,srev=s.catalog,s.base_url,s.revision; model,effort,tz=ai.model,ai.effort,client.timezone
            permitted=access.permitted_catalog(cat,member)
            conversation_session,history,personal_history=conversation_context(db,cid,evt['group'],evt['sender'],cfg,permissions)
            session_active=conversation_session is not None
            # Release DB connection before external I/O. Snapshot loaded values remain in memory.
            db.commit()
            with httpx.Client(timeout=httpx.Timeout(30,connect=5),follow_redirects=False,trust_env=False) as http:
                if evt['audio']:
                    a=perf_counter()
                    try:message=audio_text(http,cfg,key,groq,evt,metrics)
                    except (httpx.HTTPError,ValueError,TypeError) as exc:
                        # No reliable wake word: do not speak into the group or execute.
                        service='Groq' if metrics.get('transcription_ms') is not None else 'Evolution (áudio)'
                        answer=('Groq: chave não configurada.' if not groq else transport_error(service,exc)) + ' Não foi possível interpretar o áudio. Nenhum comando enviado.'
                        status='blocked';return
                    finally:metrics['audio_ms']=round((perf_counter()-a)*1000)
                direct=addressed(message,cfg.assistant,evt['audio'])
                if silence(message,cfg.assistant,evt['audio']):
                    conversation_session=conversation_session or rid
                    status='silenced';answer='Conversa encerrada. Chame meu nome para voltar.'
                    return
                if not direct and (cfg.interaction_mode!='continuous' or not session_active):
                    status='ignored';answer='Nome de ativação não reconhecido e nenhuma sessão contínua autorizada no grupo.';return
                conversation_session=conversation_session or rid
                owner='wa:'+evt['sender']
                preferences=memory.read_context(db,cid,owner,message)
                references=knowledge.retrieve(db,message)
                style=personality.configuration(db,cid)
                db.commit()
                live_client=db.get(Client,cid,populate_existing=True)
                if not live_client or live_client.administratively_disabled:
                    answer='Instalação desativada pelo administrador. Nenhum comando enviado.';return
                db.commit()
                local_now=datetime.now(ZoneInfo(tz))
                plan={}
                stored_version=cat.get('version')
                catalog_error=None
                if engine.feedback.enabled(cat):
                    a=perf_counter()
                    try:cat=crypto.fetch_catalog(url,token);permitted=access.permitted_catalog(cat,member)
                    except crypto.CatalogError as exc:catalog_error=str(exc)
                    metrics['catalog_refresh_ms']=round((perf_counter()-a)*1000)
                ctx=engine.request_context.set({'_cache_partition':cid,'catalogo_online':catalog_error is None,'timezone':tz,'agora':datetime.now(ZoneInfo(tz)).isoformat(timespec='seconds'),'historico_recente':history,'conversa_grupo':cfg.interaction_mode=='continuous','sessao_grupo_ativa':session_active,'chamado_diretamente':direct,'nome_usuario':display_name,'nome_assistente':cfg.assistant,'preferencias':preferences,'conhecimento_tecnico':references,'personalidade':personality.presentation(style),'acesso': 'restrito ao catálogo apresentado; cenas indisponíveis' if member['scope']=='restricted' else 'integral'})
                try:
                    a=perf_counter()
                    try:plan,usage=engine.model_plan(aikey,model,effort,permitted,message);metrics.update(usage)
                    finally:metrics['ai_ms']=round((perf_counter()-a)*1000)
                    # UUID request id is required by existing Savant contract.
                    if member['scope']=='restricted' and str(plan.get('kind','')).startswith('scene'):
                        raise engine.AgentError('Seu acesso não permite executar ou gerenciar cenas.')
                    req,labels=engine.compile_plan(permitted,plan,message,str(UUID(hex=rid[:32])))
                    if plan.get('kind')=='end_session':
                        status='silenced';answer='';return
                    if plan.get('kind')=='observe':
                        status='observed';answer='';return
                    if req:
                        if catalog_error:raise engine.AgentError(catalog_error+' Nenhum comando enviado.')
                        db.rollback()
                        live_client=db.get(Client,cid,populate_existing=True)
                        if not live_client or live_client.administratively_disabled:raise engine.AgentError('Instalação desativada pelo administrador. Nenhum comando enviado.')
                        fresh=db.get(WhatsAppConfig,cid,populate_existing=True); live=db.get(SavantIntegration,cid,populate_existing=True)
                        if not fresh or not fresh.enabled or fresh.revision!=revision or not live or live.revision!=srev or not live.catalog or live.catalog.get('version')!=stored_version:raise engine.AgentError('A configuração mudou. Nenhum comando enviado.')
                        if access.policy(db,cid,fresh=True)['revision']!=permissions['revision']:
                            raise engine.AgentError('As permissões mudaram. Nenhum comando enviado.')
                        db.commit();dispatch_started=True;a=perf_counter()
                        try:status,answer,feedback_details=engine.dispatch_with_feedback(url,token,req,permitted,message)
                        finally:metrics['savant_ms']=round((perf_counter()-a)*1000)
                        if status=='scene_saved':
                            try:
                                new=crypto.fetch_catalog(url,token);db.execute(update(SavantIntegration).where(SavantIntegration.client_id==cid,SavantIntegration.revision==srev).values(catalog=new,synced_at=now()));db.commit()
                            except Exception:db.rollback();answer+=' Sincronize o catálogo para atualizar a lista de cenas.'
                    else:status='reply';answer=plan['reply'] or 'Como posso ajudar?'
                except (engine.AgentError,crypto.CatalogError) as exc:answer=str(exc);status='unknown' if dispatch_started else 'blocked'
                finally:
                    try:
                        if feedback_details or status=='scene_saved' or plan.get('kind')=='scene_info' and status=='reply':
                            answer=natural_response.compose(aikey,model,effort,message,plan,status,feedback_details,answer,engine.request_context.get(),metrics)
                            metrics['ai_ms']=(metrics.get('ai_ms') or 0)+metrics.get('response_ai_ms',0)
                    finally:engine.request_context.reset(ctx)
                if 'response_ai_ms' not in metrics:answer=personality.format_confirmation(answer,status,style,plan=plan)
                # No automatic retries for a send or physical command.
                db.rollback()
                live_client=db.get(Client,cid,populate_existing=True)
                if not live_client or live_client.administratively_disabled:return
                latest=db.get(WhatsAppConfig,cid,populate_existing=True)
                if not latest or not latest.enabled or latest.revision!=revision:return
                if access.policy(db,cid,fresh=True)['revision']!=permissions['revision']:return
                db.commit()
                completed=memory.save(db,cid,owner,display_name,plan,message,status,rid,local_now.date().isoformat(),history=personal_history)
                if status=='reply':answer=memory.confirm_result(answer,plan,completed)
                a=perf_counter()
                try:evolution(http,cfg,key,'/message/sendText',{'number':evt['group'],'text':'[IMBR] '+cfg.assistant+': '+answer});delivery='sent'
                except (httpx.HTTPError,ValueError) as exc:
                    delivery='unknown';answer += ' | ' + transport_error('Evolution (envio da resposta)', exc)
                finally:
                    metrics['send_ms']=round((perf_counter()-a)*1000)
                    if delivery=='sent':metrics['response_ms']=round((perf_counter()-start)*1000)
        except crypto.CatalogError as exc:
            db.rollback();answer=str(exc);status='unknown' if dispatch_started else 'blocked'
        except Exception:
            db.rollback();status='unknown' if dispatch_started else 'blocked';answer='Falha ao processar a mensagem. Confira o resultado antes de repetir.' if dispatch_started else 'Não foi possível preparar a mensagem. Nenhum comando enviado.'
        finally:
            row=db.get(WhatsAppRun,rid)
            if row:
                row.status=status;row.message=message if status!='ignored' or (evt['audio'] and metrics.get('transcription_ok')) else None;row.result={'reply':answer,'actions':labels,'feedback':feedback_details,'physical_confirmation':False,'delivery':delivery,'model':model,'kind':'audio' if evt['audio'] else 'text','sender_name':locals().get('display_name',evt['name']),'conversation_revision':revision,'conversation_access_revision':access_revision,'conversation_session':conversation_session,'metrics':{**metrics,'total_ms':round((perf_counter()-start)*1000)}};db.commit()
