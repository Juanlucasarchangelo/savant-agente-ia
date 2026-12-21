"""Read-only, local administrator monitoring. No provider calls or execution hooks."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from statistics import mean
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select, or_, func, cast, String
from sqlalchemy.orm import Session

from app.api.admin import local_only, require_admin
from app.accounts.models import AdminUser
from app.agent.models import LabRun
from app.agent.whatsapp_models import WhatsAppRun
from app.clients.models import Client
from app.database.connection import get_db

router = APIRouter(prefix='/admin', dependencies=[Depends(local_only)], include_in_schema=False)
MAX_ROWS = 2000
# Official Standard text pricing checked 2026-12-09; USD / million tokens.
# https://developers.openai.com/api/docs/models/gpt-6.2-sol
RATES = {'gpt-6.2-sol': (Decimal('2'), Decimal('0.10'), Decimal('10'))}
GROQ_HOUR = Decimal('0.04')  # whisper-large-v3-turbo; minimum billed length 10 s.
METRIC_KEYS = ('total_ms','ai_ms','savant_ms','audio_ms','audio_download_ms',
               'transcription_ms','send_ms','ingress_ms','response_ms','audio_seconds','queue_ms',
               'input_tokens','cached_tokens','output_tokens','reasoning_tokens','total_tokens',
               'cache_write_tokens','cache_write_30m_tokens','cache_write_12h_tokens','cache_write_tracking',
               'catalog_original_bytes','catalog_bytes','catalog_refresh_ms','response_ai_ms','response_model_failed')


def number(v):
    return v if type(v) in (int,float) and 0 <= v < 10**12 else None


def tokens(v):
    return v if type(v) is int and 0 <= v < 10**12 else None


def estimate(model, m):
    if model not in RATES:
        return None
    i,c,o=(tokens(m.get(k)) for k in ('input_tokens','cached_tokens','output_tokens'))
    if i is None or c is None or o is None or c>i:
        return None
    a,b,d=RATES[model]
    if i>272000:
        a,b,d=a*2,b*2,d*Decimal('1.5')
    written=tokens(m.get('cache_write_tokens'))
    if written is None:
        # Historical records were not instrumented for cache writes. Keep the
        # legacy estimate, but do not estimate new explicit-mode records with
        # missing usage data.
        if m.get('cache_write_tracking')==1: return None
        written=0
    if c+written>i: return None
    w30,w12=(tokens(m.get(k)) for k in ('cache_write_30m_tokens','cache_write_12h_tokens'))
    if w30 is None and w12 is None:
        # New explicit configuration uses 30m only; unknown older lifetime
        # cannot be reconstructed for positive write usage.
        if written and m.get('cache_write_tracking')!=1: return None
        w30,w12=written,0
    if w30 is None or w12 is None or w30+w12!=written: return None
    return float((a*(i-c-written)+b*c+a*Decimal('1.25')*w30+a*Decimal('2.5')*w12+d*o)/1_000_000)


def pack(run, client_name, channel, user_name):
    r=run.result if isinstance(run.result,dict) else {}
    raw=r.get('metrics') if isinstance(r.get('metrics'),dict) else {}
    m={k:number(raw.get(k)) for k in METRIC_KEYS}
    m['end_to_end_ms']=(m['ingress_ms']+m['response_ms'] if m['ingress_ms'] is not None and m['response_ms'] is not None and r.get('delivery')=='sent' else None)
    model=r.get('model') if isinstance(r.get('model'),str) else None
    wa=channel=='whatsapp'
    kind=r.get('kind') if wa else 'text'
    if kind not in ('audio','text'):
        kind='audio' if m['audio_ms'] is not None else 'unknown'
    groq=None
    if kind=='audio' and raw.get('transcription_ok') is True and m['audio_seconds'] is not None and m['audio_seconds']>0:
        groq=float(GROQ_HOUR*Decimal(str(max(10,m['audio_seconds'])))/3600)
    elif kind=='text':
        groq=0.0
    return dict(id=run.id, client_id=run.client_id, client=client_name, channel=channel,
        kind=kind, sender=run.sender if wa else 'admin:'+str(run.admin_id),
        user=(r.get('sender_name') or run.sender) if wa else (user_name or 'Administrador'),
        group=run.group_jid if wa else None,
        created_at=run.created_at.replace(tzinfo=timezone.utc).isoformat(), status=run.status,
        message=run.message, reply=r.get('reply',''), actions=r.get('actions',[]), feedback=r.get('feedback',[]),
        delivery=r.get('delivery') if wa else None, model=model, metrics=m,
        openai_usd=estimate(model,m), groq_usd=groq)


def summarize(rows):
    out={'count':len(rows),'whatsapp':sum(r['channel']=='whatsapp' for r in rows),
         'errors':sum(r['status'] in ('blocked','partial','unknown','rejected') or r['delivery']=='unknown' or any(x.get('status') in ('reported_mismatch','delivery_unconfirmed') for x in r.get('feedback',[]) if isinstance(x,dict)) for r in rows)}
    for k in ('openai_usd','groq_usd'):
        vals=[r[k] for r in rows if r[k] is not None]
        out[k]=sum(vals) if vals else None
        out[k+'_coverage']=len(vals)
    for k in ('total_tokens','input_tokens','output_tokens','cached_tokens','reasoning_tokens','cache_write_tokens'):
        vals=[r['metrics'][k] for r in rows if r['metrics'][k] is not None]
        out[k]=sum(vals) if vals else None
    for k in ('total_ms','response_ms','end_to_end_ms','ingress_ms','audio_download_ms','transcription_ms','ai_ms','savant_ms','send_ms'):
        vals=[r['metrics'][k] for r in rows if r['status'] not in ('ignored','processing') and r['metrics'][k] is not None and (k!='response_ms' or r['delivery']=='sent')]
        out[k+'_avg']=round(mean(vals)) if vals else None
        out[k+'_samples']=len(vals)
    return out


@router.get('/monitoring')
def monitoring(request:Request, db:Session=Depends(get_db), client_id:UUID|None=None,
    channel:Literal['all','whatsapp','lab']='all', start:date|None=None, end:date|None=None,
    status:str=Query('',max_length=24), user:str=Query('',max_length=160),
    page:int=Query(1,ge=1,le=100), page_size:int=Query(30,ge=10,le=100)):
    require_admin(request,db)
    end=end or datetime.now(timezone.utc).date()
    start=start or end-timedelta(days=6)
    if not 0<=(end-start).days<=92:
        raise HTTPException(422,'Escolha um intervalo de até 93 dias.')
    lo=datetime.combine(start,datetime.min.time());hi=datetime.combine(end+timedelta(days=1),datetime.min.time())
    rows=[];total=0
    for model, kind in ((WhatsAppRun,'whatsapp'),(LabRun,'lab')):
        if channel not in ('all',kind):continue
        q=select(model,Client.name).join(Client,Client.id==model.client_id)
        if kind=='lab':q=q.add_columns(AdminUser.name).outerjoin(AdminUser,AdminUser.id==model.admin_id)
        filters=[model.created_at>=lo,model.created_at<hi]
        if client_id:filters.append(model.client_id==str(client_id))
        if status:filters.append(model.status==status)
        if user.strip():
            u=user.strip().lower()
            if kind=='whatsapp':
                filters.append(or_(func.lower(model.sender).contains(u,autoescape=True),func.lower(model.result['sender_name'].as_string()).contains(u,autoescape=True)))
            else:
                filters.append(or_(func.lower(AdminUser.name).contains(u,autoescape=True),cast(model.admin_id,String).contains(u.removeprefix('admin:'),autoescape=True)))
        q=q.where(*filters)
        total+=db.scalar(select(func.count()).select_from(q.subquery())) or 0
        for entry in db.execute(q.order_by(model.created_at.desc(),model.id.desc()).limit(MAX_ROWS)):
            rows.append(pack(entry[0],entry[1],kind,entry[2] if kind=='lab' else None))
    rows=sorted(rows,key=lambda r:(r['created_at'],r['id']),reverse=True)[:MAX_ROWS]
    offset=(page-1)*page_size
    return JSONResponse(dict(rows=rows[offset:offset+page_size],summary=summarize(rows),total=total,
        displayed_total=len(rows),truncated=total>len(rows),page=page,page_size=page_size,
        pricing={'date':'2026-12-09','openai_model':'gpt-6.2-sol','currency':'USD','groq_model':'whisper-large-v3-turbo'}),headers={'Cache-Control':'no-store'})


@router.get('/monitoring/installation-costs')
def installation_costs(request:Request, db:Session=Depends(get_db),
    period:Literal['week','month','previous_month']='month'):
    """Sum recorded OpenAI usage by installation, without the history page cap."""
    require_admin(request,db)
    today=datetime.now(timezone.utc).date()
    end=today
    start=today-timedelta(days=6) if period=='week' else today.replace(day=1)
    if period=='previous_month':
        end=start-timedelta(days=1)
        start=end.replace(day=1)
    lo=datetime.combine(start,datetime.min.time())
    hi=datetime.combine(end+timedelta(days=1),datetime.min.time())
    totals={cid:dict(client_id=cid,client=name,count=0,estimated=0,openai_usd=None,total_tokens=0,token_samples=0)
            for cid,name in db.execute(select(Client.id,Client.name))}
    sums={cid:Decimal(0) for cid in totals}
    for model in (WhatsAppRun,LabRun):
        q=select(model.client_id,model.result).where(model.created_at>=lo,model.created_at<hi).execution_options(yield_per=500)
        for cid,result in db.execute(q):
            if cid not in totals:continue
            row=totals[cid];row['count']+=1
            r=result if isinstance(result,dict) else {}
            m=r.get('metrics') if isinstance(r.get('metrics'),dict) else {}
            model_name=r.get('model')
            value=estimate(model_name,m) if isinstance(model_name,str) else None
            if value is not None:
                sums[cid]+=Decimal(str(value));row['estimated']+=1
            n=tokens(m.get('total_tokens'))
            if n is not None:row['total_tokens']+=n;row['token_samples']+=1
    for cid,row in totals.items():
        if row['estimated'] or not row['count']:row['openai_usd']=float(sums[cid])
        if row['count'] and not row['token_samples']:row['total_tokens']=None
    rows=sorted(totals.values(),key=lambda r:(r['openai_usd'] is None,-(r['openai_usd'] or 0),r['client'].casefold()))
    return JSONResponse(dict(rows=rows,start=start.isoformat(),end=end.isoformat(),period=period,currency='USD'),headers={'Cache-Control':'no-store'})


@router.get('/monitoring/monthly-costs')
def monthly_costs(request:Request, db:Session=Depends(get_db),
    year:int|None=Query(None,ge=2000,le=9998), client_id:UUID|None=None):
    """Aggregate recorded OpenAI costs by installation and UTC calendar month.

    Read-only; stream historical records without the monitoring page limit.
    Missing usage is never substituted with a fabricated estimate.
    """
    require_admin(request,db)
    today=datetime.now(timezone.utc).date()
    year=today.year if year is None else year
    if year>today.year:
        raise HTTPException(422,'Selecione o ano atual ou um ano anterior.')
    end=today if year==today.year else date(year,12,31)
    lo=datetime(year,1,1)
    hi=datetime.combine(end+timedelta(days=1),datetime.min.time())
    months=list(range(1,end.month+1))

    def bucket():
        return dict(count=0,estimated=0,token_samples=0,total_tokens=0,
                    whatsapp=0,lab=0,_cost=Decimal(0))

    def combine(items):
        out=bucket()
        for item in items:
            for key in out:out[key]+=item[key]
        return out

    def public(item):
        out={key:value for key,value in item.items() if key!='_cost'}
        out['openai_usd']=float(item['_cost']) if item['estimated'] or not item['count'] else None
        if item['count'] and not item['token_samples']:out['total_tokens']=None
        return out

    clients=select(Client.id,Client.name)
    if client_id:clients=clients.where(Client.id==str(client_id))
    names=dict(db.execute(clients.order_by(Client.name,Client.id)).all())
    if client_id and str(client_id) not in names:
        raise HTTPException(404,'Instalação não encontrada.')
    totals={cid:{month:bucket() for month in months} for cid in names}
    for model,channel in ((WhatsAppRun,'whatsapp'),(LabRun,'lab')):
        q=select(model.client_id,model.created_at,model.result).where(model.created_at>=lo,model.created_at<hi)
        if client_id:q=q.where(model.client_id==str(client_id))
        for cid,created,result in db.execute(q.execution_options(yield_per=500)):
            if cid not in totals:continue
            row=totals[cid][created.month]
            row['count']+=1;row[channel]+=1
            r=result if isinstance(result,dict) else {}
            m=r.get('metrics') if isinstance(r.get('metrics'),dict) else {}
            model_name=r.get('model')
            value=estimate(model_name,m) if isinstance(model_name,str) else None
            if value is not None:
                row['_cost']+=Decimal(str(value));row['estimated']+=1
            n=tokens(m.get('total_tokens'))
            if n is not None:row['total_tokens']+=n;row['token_samples']+=1
    rows=[dict(client_id=cid,client=name,
               months=[dict(month=month,**public(totals[cid][month])) for month in months],
               total=public(combine(totals[cid].values()))) for cid,name in names.items()]
    rows.sort(key=lambda r:(r['total']['openai_usd'] is None,-(r['total']['openai_usd'] or 0),r['client'].casefold(),r['client_id']))
    monthly=[dict(month=month,**public(combine(totals[cid][month] for cid in totals))) for month in months]
    total=public(combine(item for by_month in totals.values() for item in by_month.values()))
    return JSONResponse(dict(year=year,current_year=today.year,current_month=today.month,
        start=lo.date().isoformat(),end=end.isoformat(),months=months,rows=rows,
        monthly=monthly,total=total,currency='USD',timezone='UTC'),headers={'Cache-Control':'no-store'})


@router.get('/monitoring/watchdog')
def watchdog_status(request: Request, db: Session = Depends(get_db)):
    require_admin(request, db)
    from app.monitoring.watchdog import snapshot
    try:
        data = snapshot(db)
    except Exception:
        raise HTTPException(503, 'Histórico de diagnóstico indisponível.') from None
    return JSONResponse(data, headers={'Cache-Control': 'no-store'})


@router.post('/monitoring/recheck')
def monitoring_recheck(request: Request, db: Session = Depends(get_db)):
    require_admin(request, db)
    from app.monitoring.watchdog import cycle, snapshot
    # Same configured, read-only checks as the periodic monitor.
    try:
        ran = cycle()
        data = snapshot(db)
    except Exception:
        raise HTTPException(503, 'Não foi possível concluir a verificação.') from None
    data['rechecked'] = ran
    return JSONResponse(data, headers={'Cache-Control': 'no-store'})
