"""Curated shared reference material. Local lexical retrieval, no external model calls."""
import logging
import re
import unicodedata
from sqlalchemy import or_, select
from app.knowledge.models import KnowledgeArticle

log = logging.getLogger(__name__)
STOP = frozenset('para pelo pela pelos pelas com sem uma umas uns que qual quais como quando onde isso isto esse essa esses essas estes estas mais menos muito voce voces quero gostaria pode poderia savant agente favor sobre entre tenho temos deve deveria fazer feito minha meu meus minhas nossa nosso suas seus aqui agora hoje tudo todos todas ligue desligue apague acenda coloque ajuste aumente diminua prepare deixe preciso diga explica explique sao nao sim das dos nos nas por um de do da e o a os as em se ao aos no na eu me te'.split())


def words(text):
    text = ''.join(c for c in unicodedata.normalize('NFKD', text.casefold()) if not unicodedata.combining(c))
    return re.findall(r'[a-z0-9]+', text)


def index_text(*parts):
    return ' ' + ' '.join(words(' '.join(parts))) + ' '


def query_words(message):
    return list(dict.fromkeys(w for w in words(message) if len(w)>=3 and w not in STOP and not w.isdigit()))[:16]


def excerpts(text, size=780, overlap=100):
    # Break near a word boundary, keeping a small overlap to preserve context.
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            split = text.rfind(' ', start + size//2, end)
            if split > start: end = split
        yield text[start:end].strip()
        if end == len(text): break
        start = max(start + 1, end - overlap)


def retrieve(db, message):
    terms = query_words(message)
    if not terms: return []
    try:
        # LIKE parameters are made solely from alphanumerics; no wildcard injection.
        # First release: bounded candidate set, no vector DB, no embeddings.
        rows = db.scalars(select(KnowledgeArticle).where(KnowledgeArticle.enabled.is_(True),
            or_(*(KnowledgeArticle.search_text.like('% '+t+' %') for t in terms)))
            .order_by(KnowledgeArticle.updated_at.desc(), KnowledgeArticle.id).limit(100)).all()
        hits=[]
        ts=set(terms)
        for row in rows:
            heading=set(words(row.title+' '+row.category))
            for i, part in enumerate(excerpts(row.content)):
                body=set(words(part)); matches=ts & (body|heading)
                # Avoid incidental matches, unless the request contains only one meaningful term.
                if len(matches)<min(2,len(ts)) or not (ts & body): continue
                score=3*len(ts & heading)+2*len(ts & body)
                hits.append((score,len(matches),row.id,i,{'titulo':row.title,'categoria':row.category,'fonte':row.source,'trecho':part}))
        hits.sort(key=lambda h:(-h[0],-h[1],h[2],h[3]))
        result=[]; per_doc={}
        for _,_,aid,_,item in hits:
            if per_doc.get(aid,0)>=2: continue
            per_doc[aid]=per_doc.get(aid,0)+1;result.append(item)
            if len(result)==3: break
        return result
    except Exception:
        db.rollback()
        log.warning('Technical knowledge unavailable; proceeding without references')
        return []
