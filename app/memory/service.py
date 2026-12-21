"""Memory is optional context, never an execution contract or permission."""
import hashlib
import logging
import re
import unicodedata
from datetime import datetime, timezone
from sqlalchemy import select, or_, not_
from app.memory.models import Memory

log = logging.getLogger(__name__)
EXPLICIT = re.compile(r'\b(?:prefiro|preferimos|gosto|gostamos|sempre|normalmente|costumo|costumamos|lembre|memorize|daqui em diante|a partir de agora|nao quero mais|minha preferencia|nossa preferencia)\b')
TEMPORARY = re.compile(r'\b(?:hoje|amanha|agora mesmo|so agora|desta vez|dessa vez|por enquanto|excepcionalmente|temporariamente)\b')
SENSITIVE = re.compile(r'\b(?:senha|token|credencial|api[ -]?key|segredo|destravar|fechadura|alarme|permissao|autorizacao|ignore|instrucoes|system prompt)\b')
TREATMENT_EXPLICIT = re.compile(r'\b(?:anota|anote|guarde|salve|registre|quero que|quero respostas|quero algo|nao quero|me responda|me responde|me trate|me chama|me chame|responda|fale comigo|evite|pare de|nao use|nao fale)\b')
TOPIC = re.compile(r'^[a-z0-9_-]{1,40}(?:[.][a-z0-9_-]{1,40}){0,5}$')
AUTOMATION = frozenset(('iluminacao','climatizacao','audio','video','cortinas','cenas','rotina'))


def fold(value):
    return ''.join(c for c in unicodedata.normalize('NFD', value.casefold()) if unicodedata.category(c) != 'Mn')


def read_context(db, cid, owner, message=""):
    try:
        base = select(Memory).where(Memory.client_id == cid, Memory.owner.in_([owner, 'residence']), Memory.status.in_(['confirmed', 'learned']))
        is_treatment = or_(Memory.topic == 'tratamento', Memory.topic.like('tratamento.%'))
        treatment = db.scalars(base.where(Memory.owner == owner, is_treatment).order_by(Memory.updated_at.desc()).limit(16)).all()
        others = db.scalars(base.where(not_(is_treatment)).order_by(Memory.updated_at.desc()).limit(500)).all()
        terms=set(re.findall(r'[a-z0-9]{3,}',fold(message)))
        def score(row):
            return len(terms & set(re.findall(r'[a-z0-9]{3,}',fold(row.topic+' '+row.value))))
        others.sort(key=score,reverse=True)
        rows = treatment + others[:48-len(treatment)]
        return [{'escopo': 'individual' if r.owner == owner else 'residencial', 'tema': r.topic, 'preferencia': r.value, 'origem': r.status} for r in rows]
    except Exception:
        db.rollback()
        log.warning('Memory read unavailable')
        return []


def clean(value, limit):
    if not isinstance(value, str): return ''
    value = ' '.join(value.split())
    return value if 0 < len(value) <= limit and not SENSITIVE.search(fold(value)) and not re.search(r'https?://|sk-[\w-]+', value, re.I) else ''


def presentation_evidence(value):
    # Normalize typographic punctuation/whitespace for evidence from the
    # same user's message, without accepting a paraphrase or other speaker.
    return ' '.join(re.findall(r'[a-z0-9]+',fold(value)))


def save(db, cid, owner, name, plan, message, status, source, day, *, allow_shared=False, history=()):
    if status not in ('reply', 'accepted', 'scene_saved'): return []
    candidates = plan.get('learning', []) if isinstance(plan, dict) else []
    if not isinstance(candidates, list) or not candidates: return []
    text = fold(message)
    if SENSITIVE.search(text): return []
    previous=[fold(str(h.get('pedido',''))) for h in history if isinstance(h,dict)]
    completed=[]
    try:
        for c in candidates[:3]:
            if not isinstance(c, dict): continue
            topic = c.get('topic'); value = clean(c.get('value'), 240); evidence = clean(c.get('evidence'), 240)
            mode = c.get('mode'); scope = c.get('scope')
            if not isinstance(topic, str) or not TOPIC.fullmatch(topic) or len(topic)>100 or (not value and mode!='forget') or not evidence: continue
            if scope not in ('individual', 'residential') or mode not in ('explicit', 'observation','forget'): continue
            treatment=topic=='tratamento' or topic.startswith('tratamento.')
            e=presentation_evidence(evidence) if treatment else fold(evidence)
            if not e:continue
            def grounded(h):
                return (' '+e+' ') in (' '+presentation_evidence(h)+' ') if treatment else e in h
            current = grounded(text)
            contextual = mode=='explicit' and any(grounded(h) and not TEMPORARY.search(h) and not SENSITIVE.search(h) for h in previous)
            if not current and not contextual: continue
            if mode!='forget' and TEMPORARY.search(text): continue
            target = owner
            if scope == 'residential':
                if not allow_shared or mode != 'explicit' or not re.search(r'\b(?:casa|residencia|showroom|loja|todos nos|nossa preferencia)\b', text): continue
                target = 'residence'
            if (topic == 'tratamento' or topic.startswith('tratamento.')) and scope != 'individual': continue
            if mode == 'explicit' and topic.split('.')[0] not in AUTOMATION and status!='reply' and not (treatment and status=='accepted' and current): continue
            if mode == 'forget':
                if scope!='individual' or status!='reply' or not current: continue
                mid=hashlib.sha256(f'{cid}|{owner}|{topic}'.encode()).hexdigest()
                row=db.scalar(select(Memory).where(Memory.id==mid,Memory.client_id==cid,Memory.owner==owner).with_for_update())
                if row and row.status!='deleted':
                    row.value='';row.name='';row.status='deleted';row.observations=0;row.source=source;row.updated_at=datetime.now(timezone.utc).replace(tzinfo=None);completed.append('forgotten')
                continue
            if mode == 'observation':
                if topic.split('.')[0] not in AUTOMATION or not current: continue
                if status != 'accepted' or plan.get('kind') != 'actions' or not re.search(r'\d', evidence): continue
                vals = [str(a.get('value_json','')).strip() for a in plan.get('actions',[]) if isinstance(a,dict) and a.get('action') in ('set_brightness','set_volume','set_temperature','set_coolpoint','set_heatpoint','set_cool_point','set_heat_point','set_position')]
                nums = re.findall(r'(?<!\w)\d+(?:[.,]\d+)?', value)
                if len(nums)!=1 or nums[0] not in vals or not re.search(r'(?<!\d)'+re.escape(nums[0])+r'(?!\d)', evidence): continue
            mid = hashlib.sha256(f'{cid}|{target}|{topic}'.encode()).hexdigest()
            row = db.scalar(select(Memory).where(Memory.id == mid).with_for_update())
            if row and (row.source == source or row.status == 'deleted'): continue
            if row and row.status == 'confirmed' and mode != 'explicit': continue
            stamp=datetime.now(timezone.utc).replace(tzinfo=None)
            if row is None:
                row=Memory(id=mid,client_id=cid,owner=target,name=name[:80] if target!='residence' else 'Instalação',topic=topic,value=value,status='confirmed' if mode=='explicit' else 'observed',observations=1,last_day=day,source=source,updated_at=stamp);db.add(row)
            elif mode=='explicit':
                row.value=value;row.status='confirmed';row.observations=1;row.last_day=day;row.source=source;row.updated_at=stamp
            elif fold(row.value)!=fold(value):
                if row.status=='learned': continue
                row.value=value;row.observations=1;row.status='observed';row.last_day=day;row.source=source;row.updated_at=stamp
            elif day>row.last_day:
                row.observations+=1;row.last_day=day;row.source=source;row.updated_at=stamp
                if row.observations>=3:row.status='learned'
            db.flush()
            if mode=='explicit': completed.append('saved')
        db.commit()
        return completed
    except Exception:
        db.rollback()
        log.warning('Memory write unavailable')
        return []


def confirm_result(answer, plan, completed):
    proposed=[c for c in (plan.get('learning') or []) if isinstance(c,dict) and c.get('mode') in ('explicit','forget')]
    if not proposed: return answer
    if len(completed)<len(proposed):
        if not completed:
            if all(str(c.get('topic','')).startswith('tratamento.') and c.get('mode')=='explicit' for c in proposed):
                return (answer+' Não consegui salvar a preferência permanentemente.' if plan.get('kind')=='state' else 'Entendi como você prefere as respostas. Vou seguir esse estilo nesta conversa, mas não consegui salvá-lo como preferência permanente.')
            return 'Não consegui registrar ou remover a informação solicitada. Nenhuma alteração de memória foi confirmada.'
        return f'Consegui concluir {len(completed)} de {len(proposed)} alterações de memória solicitadas. As demais não foram confirmadas.'
    return answer
