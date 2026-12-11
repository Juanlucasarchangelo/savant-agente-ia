from datetime import datetime, timezone
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.admin import require_admin, local_only, find_client
from app.database.connection import get_db
from app.memory.models import Memory
from app.memory.service import clean

router=APIRouter(prefix='/admin',dependencies=[Depends(local_only)],include_in_schema=False)


def serialize(r):
    return dict(id=r.id,owner=r.owner,name=r.name,topic=r.topic,value=r.value,status=r.status,observations=r.observations,updated_at=r.updated_at.isoformat()+'Z')


@router.get('/clients/{cid}/memories')
def list_memories(cid:UUID,request:Request,db:Session=Depends(get_db)):
    require_admin(request,db);find_client(db,str(cid))
    rows=db.scalars(select(Memory).where(Memory.client_id==str(cid),Memory.status!='deleted').order_by(Memory.updated_at.desc()).limit(500)).all()
    return JSONResponse({'memories':[serialize(r) for r in rows]},headers={'Cache-Control':'no-store'})


class Change(BaseModel):
    value: str=Field(default='',max_length=240)
    delete: bool=False


@router.post('/clients/{cid}/memories/{mid}')
def change_memory(cid:UUID,mid:str,payload:Change,request:Request,db:Session=Depends(get_db)):
    require_admin(request,db);find_client(db,str(cid))
    row=db.scalar(select(Memory).where(Memory.id==mid,Memory.client_id==str(cid)).with_for_update())
    if not row or row.status=='deleted':raise HTTPException(404,'Aprendizado não encontrado.')
    if payload.delete:
        row.value='';row.name='';row.status='deleted';row.observations=0;row.source='admin'
    else:
        value=clean(payload.value,240)
        if not value:raise HTTPException(422,'Preferência inválida.')
        row.value=value;row.status='confirmed';row.source='admin'
    row.updated_at=datetime.now(timezone.utc).replace(tzinfo=None);db.commit()
    return JSONResponse({'status':'ok'},headers={'Cache-Control':'no-store'})
