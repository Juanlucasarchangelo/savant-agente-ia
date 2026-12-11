"""Installation-scoped WhatsApp access; exact authenticated webhook identity."""
from sqlalchemy import ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from app.database.connection import Base


class UserAccess(Base):
    __tablename__ = 'user_access'
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey('clients.id'), primary_key=True)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)
    members: Mapped[list] = mapped_column(JSON, nullable=False)
    revision: Mapped[str] = mapped_column(String(36), nullable=False)


def policy(db, cid, *, fresh=False):
    row = db.get(UserAccess, cid, populate_existing=fresh)
    return {'mode': row.mode, 'members': row.members, 'revision': row.revision} if row else {'mode':'open','members':[],'revision':''}


def member_for(p, sender):
    member = next((m for m in p['members'] if m['jid'] == sender), None)
    if member is not None:
        return member if member['enabled'] else None
    if p['mode'] == 'open':
        return {'jid':sender,'name':'','enabled':True,'scope':'full','rooms':[],'devices':[]}
    return None


def permitted_catalog(cat, member):
    if member['scope'] == 'full':
        return cat
    rooms = set(member['rooms']); devices = set(member['devices'])
    visible = [d for d in cat['devices'] if d['id'] in devices or d.get('room_id') in rooms]
    # Native scenes are not inspectable in this catalog. Never permit a scene
    # to bypass a restricted scope, including through future schedules.
    return {**cat, 'devices': visible, 'rooms':[r for r in cat['rooms'] if r.get('id') in rooms or any(d.get('room_id')==r.get('id') for d in visible)], 'scenes':[], 'operations':{k:v for k,v in cat['operations'].items() if k!='scenes'}}
