from typing import Literal
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api.admin import local_only, require_admin, find_client
from app.database.connection import get_db
from app.agent.whatsapp_models import WhatsAppRun
from app.savant.models import SavantIntegration
from app.users.access import UserAccess, policy

router = APIRouter(prefix='/admin/clients', dependencies=[Depends(local_only)], include_in_schema=False)


class Member(BaseModel):
    jid: str = Field(pattern=r'^\d{1,30}@(s\.whatsapp\.net|lid)$', max_length=80)
    name: str = Field(min_length=1,max_length=80)
    enabled: bool = True
    scope: Literal['full','restricted'] = 'full'
    rooms: list[str] = Field(default_factory=list,max_length=250)
    devices: list[str] = Field(default_factory=list,max_length=1000)


class PolicyInput(BaseModel):
    mode: Literal['open','registered']
    revision: str = Field(max_length=36)
    members: list[Member] = Field(max_length=200)


def response(db,cid):
    p=policy(db,cid,fresh=True)
    s=db.get(SavantIntegration,cid)
    cat=s.catalog if s and s.catalog else {'rooms':[],'devices':[]}
    observed={}
    rows=db.scalars(select(WhatsAppRun).where(WhatsAppRun.client_id==cid).order_by(WhatsAppRun.created_at.desc()).limit(500)).all()
    for row in rows:
        if row.sender not in observed:
            observed[row.sender]={'jid':row.sender,'name':str((row.result or {}).get('sender_name') or '')[:80]}
    return JSONResponse({**p,'observed':list(observed.values()),'rooms':[{'id':r['id'],'name':r.get('display_name') or r.get('name') or r['id'],'floor':r.get('floor','')} for r in cat['rooms'] if isinstance(r.get('id'),str)],'devices':[{'id':d['id'],'name':d['name'],'room_name':d.get('room_name','')} for d in cat['devices']]},headers={'Cache-Control':'no-store'})


@router.get('/{cid}/users')
def get_users(cid:UUID,request:Request,db:Session=Depends(get_db)):
    require_admin(request,db);cid=str(cid);find_client(db,cid)
    return response(db,cid)


@router.post('/{cid}/users')
def save_users(cid:UUID,payload:PolicyInput,request:Request,db:Session=Depends(get_db)):
    require_admin(request,db);cid=str(cid);find_client(db,cid)
    old=policy(db,cid,fresh=True)
    if old['revision']!=payload.revision:raise HTTPException(409,'Configuração alterada. Reabra a instalação antes de salvar.')
    s=db.get(SavantIntegration,cid);cat=s.catalog if s and s.catalog else {'rooms':[],'devices':[]}
    valid_rooms={r['id'] for r in cat['rooms'] if isinstance(r.get('id'),str)};valid_devices={d['id'] for d in cat['devices']}
    # Retain grants for temporarily absent catalog items, but never accept new unknown IDs.
    prior={m['jid']:m for m in old['members']};members=[];seen=set()
    for item in payload.members:
        m=item.model_dump();m['name']=m['name'].strip()
        if not m['name'] or any(ord(c)<32 for c in m['name']) or m['jid'] in seen:raise HTTPException(422,'Nome ou identidade duplicada/inválida.')
        seen.add(m['jid']);prev=prior.get(m['jid'],{})
        for field,valid in [('rooms',valid_rooms),('devices',valid_devices)]:
            if any(x not in valid and x not in prev.get(field,[]) for x in m[field]):raise HTTPException(422,'Ambiente ou dispositivo não pertence ao catálogo da instalação.')
            m[field]=sorted(set(m[field])) if m['scope']=='restricted' else []
        members.append(m)
    # No removal: explicit disabling cannot accidentally restore open access.
    if set(prior)-seen:raise HTTPException(422,'Desative o usuário em vez de excluí-lo.')
    values=dict(mode=payload.mode,members=members,revision=str(uuid4()))
    try:
        if old['revision']:
            result=db.execute(update(UserAccess).where(UserAccess.client_id==cid,UserAccess.revision==old['revision']).values(**values))
            if result.rowcount!=1:raise HTTPException(409,'Configuração alterada. Reabra a instalação.')
        else:db.add(UserAccess(client_id=cid,**values))
        db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Configuração alterada. Reabra a instalação.') from None
    return response(db,cid)
