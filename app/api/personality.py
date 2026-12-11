from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.api.admin import local_only, require_admin, find_client
from app.database.connection import get_db
from app.agent.personality import AgentPersonality, configuration
from app.agent.whatsapp_models import WhatsAppConfig

router = APIRouter(prefix='/admin/clients', dependencies=[Depends(local_only)], include_in_schema=False)

class PersonalityInput(BaseModel):
    tone: Literal['natural', 'formal', 'friendly'] = 'natural'
    length: Literal['concise', 'balanced', 'detailed'] = 'concise'


def response(db, cid):
    wa = db.get(WhatsAppConfig, cid)
    return JSONResponse({**configuration(db, cid), 'assistant': wa.assistant if wa else 'Savant'}, headers={'Cache-Control':'no-store'})


@router.get('/{client_id}/personality')
def get_personality(client_id: UUID, request: Request, db: Session = Depends(get_db)):
    require_admin(request, db)
    cid = str(client_id)
    find_client(db, cid)
    return response(db, cid)


@router.post('/{client_id}/personality')
def save_personality(client_id: UUID, payload: PersonalityInput, request: Request, db: Session = Depends(get_db)):
    require_admin(request, db)
    cid = str(client_id)
    find_client(db, cid)
    row = db.get(AgentPersonality, cid)
    if row is None:
        row = AgentPersonality(client_id=cid, tone=payload.tone, length=payload.length)
        db.add(row)
    else:
        row.tone, row.length = payload.tone, payload.length
    db.commit()
    return response(db, cid)
