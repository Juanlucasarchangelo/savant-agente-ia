from datetime import datetime, timezone
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool
from app.knowledge.importer import MAX_BYTES, extract
from app.api.admin import require_admin, local_only
from app.database.connection import get_db
from app.knowledge.models import KnowledgeArticle
from app.knowledge.service import index_text

router=APIRouter(prefix='/admin/knowledge',dependencies=[Depends(local_only)],include_in_schema=False)


def serialize(row, detail=False):
    result=dict(id=row.id,title=row.title,category=row.category,source=row.source,enabled=row.enabled,updated_at=row.updated_at.isoformat()+'Z')
    if detail: result['content']=row.content
    return result


def response(data):
    return JSONResponse(data,headers={'Cache-Control':'no-store'})


class ArticleInput(BaseModel):
    title:str=Field(min_length=1,max_length=160)
    category:str=Field(min_length=1,max_length=80)
    source:str=Field(min_length=1,max_length=240)
    content:str=Field(min_length=1,max_length=12000)
    enabled:bool=False


@router.get('')
def list_articles(request:Request,db:Session=Depends(get_db)):
    require_admin(request,db)
    rows=db.scalars(select(KnowledgeArticle).order_by(KnowledgeArticle.updated_at.desc(),KnowledgeArticle.id).limit(501)).all()
    return response({'articles':[serialize(r) for r in rows[:500]],'truncated':len(rows)>500})


def find(db,aid):
    row=db.get(KnowledgeArticle,str(aid))
    if row is None: raise HTTPException(404,'Referência não encontrada.')
    return row


@router.get('/{aid}')
def get_article(aid:UUID,request:Request,db:Session=Depends(get_db)):
    require_admin(request,db)
    return response(serialize(find(db,aid),True))


def apply(row,payload):
    values={k:getattr(payload,k).strip() for k in ('title','category','source','content')}
    if not all(values.values()): raise HTTPException(422,'Preencha título, categoria, fonte e conteúdo.')
    if any('\x00' in v for v in values.values()): raise HTTPException(422,'Conteúdo inválido.')
    for k,v in values.items(): setattr(row,k,v)
    row.search_text=index_text(row.title,row.category,row.content)
    row.enabled=payload.enabled
    row.updated_at=datetime.now(timezone.utc).replace(tzinfo=None)


@router.post('')
def create_article(payload:ArticleInput,request:Request,db:Session=Depends(get_db)):
    require_admin(request,db)
    row=KnowledgeArticle(id=str(uuid4()));apply(row,payload);db.add(row);db.commit()
    return response(serialize(row,True))


@router.post('/import')
async def import_document(request:Request, filename:str=Query(min_length=1,max_length=180),
                          title:str=Query(min_length=1,max_length=160),
                          category:str=Query(min_length=1,max_length=80),
                          db:Session=Depends(get_db)):
    require_admin(request,db)
    if request.headers.get('content-type','').split(';')[0] != 'application/octet-stream':
        raise HTTPException(415,'Envie um arquivo PDF ou TXT.')
    body=bytearray()
    async for chunk in request.stream():
        if len(body)+len(chunk)>MAX_BYTES:
            raise HTTPException(413,'Arquivo superior a 10 MB.')
        body.extend(chunk)
    try:
        drafts, skipped=await run_in_threadpool(extract,bytes(body),filename,title,category)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc
    # Use existing reference model; imported text is never enabled automatically.
    ids=[d['id'] for d in drafts]
    existing=set(db.scalars(select(KnowledgeArticle.id).where(KnowledgeArticle.id.in_(ids))).all())
    created=0
    try:
        for draft in drafts:
            if draft['id'] in existing: continue
            row=KnowledgeArticle(id=draft['id'])
            apply(row,ArticleInput(**draft));db.add(row);created+=1
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409,'Importação concorrente. Atualize a lista antes de tentar novamente.') from exc
    return response({'created':created,'duplicates':len(drafts)-created,'pages_without_text':skipped})


@router.post('/{aid}')
def update_article(aid:UUID,payload:ArticleInput,request:Request,db:Session=Depends(get_db)):
    require_admin(request,db)
    row=find(db,aid);apply(row,payload);db.commit()
    return response(serialize(row,True))


@router.post('/{aid}/delete')
def delete_article(aid:UUID,request:Request,db:Session=Depends(get_db)):
    require_admin(request,db)
    db.delete(find(db,aid));db.commit()
    return response({'status':'ok'})
