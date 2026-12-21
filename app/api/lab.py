from time import perf_counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy import update
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.admin import current_admin, require_admin, local_only, find_client, get_integration
from app.agent.models import AISettings, LabRun
from app.agent.whatsapp_models import WhatsAppConfig
from app.agent import engine, personality, response as natural_response
from app.memory import service as memory
from app.knowledge import service as knowledge
from app.database.connection import get_db
from app.savant import catalog as crypto
from app.savant.models import SavantIntegration

router = APIRouter(prefix='/admin', dependencies=[Depends(local_only)], include_in_schema=False)


def result(data, code=200):
    return JSONResponse(data,status_code=code,headers={'Cache-Control':'no-store'})


class AIInput(BaseModel):
    model: str = Field(min_length=1,max_length=100,pattern=r'^[a-zA-Z0-9_.:-]+$')
    effort: Literal['default','none','minimal','low','medium','high','xhigh'] = 'default'
    api_key: str = Field(default='',max_length=4096)


def config_data(row):
    return {'model':row.model if row else '', 'effort':row.effort if row else 'default', 'has_key':bool(row and row.encrypted_key)}


@router.get('/ai')
def ai_details(request: Request, db: Session=Depends(get_db)):
    require_admin(request,db)
    return result(config_data(db.get(AISettings,1)))


@router.post('/ai')
def save_ai(payload: AIInput, request: Request, db: Session=Depends(get_db)):
    require_admin(request,db)
    row=db.get(AISettings,1)
    key=payload.api_key.strip()
    if not key and not row: raise HTTPException(422,'Informe a chave da OpenAI.')
    if key and (not key.isascii() or any(c.isspace() or ord(c)<33 or ord(c)>126 for c in key)):
        raise HTTPException(422,'Chave inválida.')
    try:
        if key:
            if row or db.scalar(select(SavantIntegration.client_id).limit(1)) is not None: crypto.cipher()
            encrypted=crypto.encrypt_token(key)
        else: encrypted=row.encrypted_key
    except (crypto.CatalogError,OSError,ValueError): raise HTTPException(422,'Chave de proteção indisponível. Preserve a chave existente.') from None
    if row is None:
        row=AISettings(id=1,model=payload.model,effort=payload.effort,encrypted_key=encrypted);db.add(row)
    else: row.model,row.effort,row.encrypted_key=payload.model,payload.effort,encrypted
    db.commit()
    return result(config_data(row))


class LabInput(BaseModel):
    request_id: UUID
    client_id: UUID
    message: str = Field(min_length=1,max_length=4000)


@router.post('/lab/run')
def run_lab(payload: LabInput, request: Request, db: Session=Depends(get_db)):
    started=perf_counter()
    admin=current_admin(request,db)
    if admin is None: raise HTTPException(401,'Entre novamente para continuar.')
    admin_id=admin.id; cid=str(payload.client_id); rid=str(payload.request_id); message=payload.message.strip()
    if not message: raise HTTPException(422,'Informe uma mensagem.')
    client=find_client(db,cid)
    if client.administratively_disabled: raise HTTPException(403, 'Instalação desativada pelo administrador. Atendimento bloqueado.')
    tz=client.timezone
    old=db.get(LabRun,rid)
    if old:
        if old.client_id!=cid or old.admin_id!=admin_id: raise HTTPException(409,'Identificador de execução já utilizado.')
        if old.result: return result(old.result)
        raise HTTPException(409,'Execução já registrada. Confira o resultado antes de repetir.')
    ai=db.get(AISettings,1); savant=get_integration(db,cid)
    if not ai: raise HTTPException(422,'Configure a inteligência artificial primeiro.')
    if not savant or not savant.catalog: raise HTTPException(422,'Configure a conexão e sincronize o catálogo da instalação.')
    # Only the authenticated local lab may test an inactive installation. No tenant activation.
    cat,url,revision,enc=savant.catalog,savant.base_url,savant.revision,savant.encrypted_token
    model,effort,ai_enc=ai.model,ai.effort,ai.encrypted_key
    try:
        key=crypto.decrypt_token(ai_enc); token=crypto.decrypt_token(enc)
    except crypto.CatalogError as exc: raise HTTPException(422,str(exc)) from None
    try: local_now=datetime.now(ZoneInfo(tz))
    except (ValueError,KeyError): raise HTTPException(422,'Fuso horário da instalação inválido.') from None
    cutoff=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(minutes=15)
    recent=db.scalars(select(LabRun).where(LabRun.client_id==cid,LabRun.admin_id==admin_id,LabRun.created_at>=cutoff,LabRun.message.is_not(None),LabRun.status.in_(['accepted','scene_saved','reply','partial','unknown','silenced'])).order_by(LabRun.created_at.desc(),LabRun.id.desc()).limit(4)).all()
    recent=recent[:next((i for i,r in enumerate(recent) if r.status=='silenced'),len(recent))]
    history=[{'pedido':r.message[:1200],'resposta':str((r.result or {}).get('reply',''))[:800],'status':r.status,'acoes':(r.result or {}).get('actions',[])[:20]} for r in reversed(recent)]
    db.add(LabRun(id=rid,client_id=cid,admin_id=admin_id,status='processing',message=message,created_at=datetime.now(timezone.utc).replace(tzinfo=None)))
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409,'Execução já registrada. Não reenvie o comando.') from None
    metrics={}; labels=[]; feedback_details=[]; status='blocked'; answer='Não foi possível concluir. Nenhum comando enviado.'; ai_ms=None; savant_ms=None
    owner=f'admin:{admin_id}'
    preferences=memory.read_context(db,cid,owner,message)
    references=knowledge.retrieve(db,message)
    style=personality.configuration(db,cid)
    wa_config=db.get(WhatsAppConfig,cid)
    assistant_name=wa_config.assistant if wa_config else "Savant"
    db.commit()
    plan={}
    stored_version=cat.get('version')
    catalog_error=None
    if engine.feedback.enabled(cat):
        begin=perf_counter()
        try: cat=crypto.fetch_catalog(url,token)
        except crypto.CatalogError as exc: catalog_error=str(exc)
        metrics['catalog_refresh_ms']=round((perf_counter()-begin)*1000)
    context_token=engine.request_context.set({'_cache_partition':cid,'catalogo_online':catalog_error is None,'timezone':tz,'agora':local_now.isoformat(timespec='seconds'),'historico_recente':history,'preferencias':preferences,'conhecimento_tecnico':references,'nome_usuario':admin.name,'nome_assistente':assistant_name,'personalidade':personality.presentation(style)})
    try:
        if find_client(db,cid).administratively_disabled: raise engine.AgentError('Instalação desativada pelo administrador. Nenhum comando enviado.')
        db.rollback()
        begin=perf_counter()
        try: plan,usage=engine.model_plan(key,model,effort,cat,message);metrics.update(usage)
        finally: ai_ms=round((perf_counter()-begin)*1000)
        requests,labels=engine.compile_plan(cat,plan,message,rid)
        if plan.get('kind')=='end_session':
            status='silenced';answer='Conversa encerrada.'
        elif not requests:
            status='reply';answer=plan['reply'] or 'Como posso ajudar?'
        else:
            if catalog_error:raise engine.AgentError(catalog_error+' Nenhum comando enviado.')
            # Check that the connection/catalog did not change while the model was working.
            db.rollback()
            live_client=find_client(db,cid)
            if live_client.administratively_disabled: raise engine.AgentError('Instalação desativada pelo administrador. Nenhum comando enviado.')
            fresh=db.get(SavantIntegration,cid,populate_existing=True)
            if not fresh or fresh.revision!=revision or not fresh.catalog or fresh.catalog.get('version')!=stored_version:
                raise engine.AgentError('O catálogo ou a conexão mudou. Nenhum comando enviado; tente novamente.')
            if current_admin(request,db) is None: raise engine.AgentError('Sessão encerrada. Nenhum comando enviado.')
            db.rollback()
            begin=perf_counter()
            try: status,answer,feedback_details=engine.dispatch_with_feedback(url,token,requests,cat,message)
            finally: savant_ms=round((perf_counter()-begin)*1000)
            if status=='scene_saved':
                # Scene changes modify the catalogue. Refresh only after successful mutation.
                try:
                    new_cat=crypto.fetch_catalog(url,token)
                    db.execute(update(SavantIntegration).where(SavantIntegration.client_id==cid,SavantIntegration.revision==revision).values(catalog=new_cat,synced_at=datetime.now(timezone.utc).replace(tzinfo=None)))
                    db.commit()
                except Exception:
                    db.rollback()
                    answer+=' Sincronize o catálogo na instalação para atualizar a lista de cenas.' 
    except (engine.AgentError,crypto.CatalogError) as exc:
        answer=str(exc)
    except Exception:
        # A transport or unexpected failure is not proof of no physical action.
        status='unknown' if savant_ms is not None else 'blocked'
        answer='Não foi possível confirmar a execução. Confira os equipamentos antes de repetir.' if status=='unknown' else 'Falha ao preparar o pedido. Nenhum comando enviado.'
    finally:
        try:
            if feedback_details or status=='scene_saved' or plan.get('kind')=='scene_info' and status=='reply':
                answer=natural_response.compose(key,model,effort,message,plan,status,feedback_details,answer,engine.request_context.get(),metrics)
                ai_ms=(ai_ms or 0)+metrics.get('response_ai_ms',0)
        finally:engine.request_context.reset(context_token)
    if 'response_ai_ms' not in metrics:answer=personality.format_confirmation(answer,status,style,plan=plan)
    completed=memory.save(db,cid,owner,admin.name,plan,message,status,rid,local_now.date().isoformat(),allow_shared=True,history=history)
    if status=='reply':answer=memory.confirm_result(answer,plan,completed)
    data={'request_id':rid,'status':status,'reply':answer,'actions':labels,'model':model,'physical_confirmation':False,'feedback':feedback_details,
          'metrics':{**metrics,'ai_ms':ai_ms,'savant_ms':savant_ms,'total_ms':round((perf_counter()-started)*1000)}}
    row=db.get(LabRun,rid);row.status=status;row.result=data;db.commit()
    return result(data)
