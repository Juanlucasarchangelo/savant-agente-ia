"""Tenant-scoped presentation preferences; never grants execution authority."""
import re
from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column
from app.database.connection import Base

TONES = {'natural': 'Natural e objetivo, sem formalidade excessiva.',
         'formal': 'Profissional, discreto e cortês, sem intimidade.',
         'friendly': 'Acolhedor e informal, sem exageros.'}
LENGTHS = {'concise': 'Respostas curtas por padrão; detalhe quando solicitado.',
           'balanced': 'Respostas proporcionais à complexidade da pergunta.',
           'detailed': 'Explique questões técnicas com mais contexto; mantenha confirmações curtas.'}

class AgentPersonality(Base):
    __tablename__ = 'agent_personalities'
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey('clients.id'), primary_key=True)
    tone: Mapped[str] = mapped_column(String(20), nullable=False)
    length: Mapped[str] = mapped_column(String(20), nullable=False)


def configuration(db, client_id):
    row = db.get(AgentPersonality, client_id)
    return {'tone': row.tone if row and row.tone in TONES else 'natural',
            'length': row.length if row and row.length in LENGTHS else 'concise'}


def presentation(config):
    return {'tom': TONES[config['tone']], 'detalhamento': LENGTHS[config['length']]}


def format_confirmation(answer, status, config, *, plan=None):
    # The model already wrote a personalized prospective response in the same call.
    # Only use it on accepted actions; never replace errors or scene mutation details.
    if status == 'accepted' and isinstance(plan, dict) and plan.get('kind') in ('actions', 'scene'):
        draft = plan.get('reply')
        if (isinstance(draft, str) and 0 < len(draft.strip()) <= 600
                and not re.search(r'\b(?:liguei|desliguei|acendi|apaguei|executei|abri|fechei|ajustei|configurei|ativei|desativei|pausei|conclu[ií]do|confirmad[oa]|encaminhei o pedido ao Savant)\b', draft, re.I)):
            return draft.strip()
        # Exceptional fallback only: never invent a personalized response or
        # claim physical execution when the model draft is empty or unsafe.
        return 'Solicitação aceita pelo sistema.'
    # Style only: retain all factual information and failure/uncertainty warnings.
    if status not in ('accepted', 'scene_saved') or not answer.startswith('Pronto, '):
        return answer
    if config['tone'] == 'formal':
        return answer[8:9].upper() + answer[9:]
    if config['tone'] == 'friendly':
        return 'Certo, ' + answer[8:]
    return answer
