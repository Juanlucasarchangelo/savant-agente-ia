import hashlib
import hmac
import re
import secrets
import math
from threading import Lock
from time import monotonic
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.accounts.models import AdminSession, AdminUser
from app.clients.models import Client
from app.clients.register import register_client
from app.core.config import settings
from app.database.connection import get_db
from app.savant.models import SavantIntegration
from app.savant import catalog as savant_catalog

router = APIRouter(include_in_schema=False)
COOKIE = "imbr_admin_session"
SESSION_SECONDS = 8 * 60 * 60
ITERATIONS = 600_000
LOGIN_LIMIT = 5
LOGIN_WINDOW = 300
_login_lock = Lock()
# Fixed dummy hash: unknown accounts incur the same password derivation cost.
_DUMMY_HASH = f"pbkdf2_sha256${ITERATIONS}${'00' * 16}${'00' * 32}"
PAGE = Path(__file__).resolve().parent.parent / "web" / "admin.html"


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def local_only(request: Request):
    # Initial administration is deliberately local only, until production security is implemented.
    if settings.app_env != "development" or not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(403, "Administração disponível apenas no ambiente local de desenvolvimento.")
    if request.url.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise HTTPException(403, "Endereço local obrigatório.")
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin != f"{request.url.scheme}://{request.url.netloc}":
            raise HTTPException(403, "Origem da solicitação inválida.")


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt}${derived.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, rounds, salt, expected = stored.split("$")
        if algorithm != "pbkdf2_sha256" or int(rounds) != ITERATIONS:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


class Setup(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)
    confirmation: str = Field(min_length=12, max_length=128)


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


def current_admin(request: Request, db: Session):
    token = request.cookies.get(COOKIE, "")
    if not token or len(token) > 128:
        return None
    session = db.get(AdminSession, digest(token))
    if not session or session.expires_at <= now():
        return None
    return db.get(AdminUser, session.admin_id)


def new_session(request: Request, db: Session, admin: AdminUser):
    previous = request.cookies.get(COOKIE, "")
    if previous and len(previous) <= 128:
        db.execute(delete(AdminSession).where(AdminSession.token_hash == digest(previous)))
    db.execute(delete(AdminSession).where(AdminSession.expires_at <= now()))
    token = secrets.token_urlsafe(32)
    db.add(AdminSession(token_hash=digest(token), admin_id=admin.id, expires_at=now() + timedelta(seconds=SESSION_SECONDS)))
    db.commit()
    response = JSONResponse({"status": "ok"}, headers={"Cache-Control": "no-store"})
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=request.url.scheme == "https", max_age=SESSION_SECONDS, path="/")
    return response


@router.get("/", response_class=HTMLResponse, dependencies=[Depends(local_only)])
def home():
    return HTMLResponse(PAGE.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})


@router.get("/admin/state", dependencies=[Depends(local_only)])
def state(request: Request, db: Session = Depends(get_db)):
    admin = current_admin(request, db)
    if admin:
        data = {"mode": "dashboard", "name": admin.name, "email": admin.email}
    else:
        exists = db.scalar(select(AdminUser.id).limit(1)) is not None
        data = {"mode": "login" if exists else "setup"}
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.post("/admin/setup", dependencies=[Depends(local_only)])
def setup(payload: Setup, request: Request, db: Session = Depends(get_db)):
    if db.scalar(select(AdminUser.id).limit(1)) is not None:
        raise HTTPException(409, "O primeiro acesso já foi configurado.")
    name = payload.name.strip()
    email = payload.email.strip().lower()
    if len(name) < 2 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(422, "Informe nome e e-mail válidos.")
    if payload.password != payload.confirmation:
        raise HTTPException(422, "As senhas não coincidem.")
    # A fixed initial ID prevents two concurrent bootstrap requests creating different administrators.
    admin = AdminUser(id=1, name=name, email=email, password_hash=hash_password(payload.password))
    db.add(admin)
    try:
        db.flush()
        return new_session(request, db, admin)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "O primeiro acesso já foi configurado.")


@router.post("/admin/login", dependencies=[Depends(local_only)])
def login(payload: Login, request: Request, db: Session = Depends(get_db)):
    # Single local administrator: one bounded bucket, independent of submitted email.
    # Serialize checks so concurrent requests cannot bypass the limit.
    with _login_lock:
        failures = getattr(request.app.state, "admin_login_failures", [])
        current = monotonic()
        failures = [t for t in failures if current - t < LOGIN_WINDOW]
        request.app.state.admin_login_failures = failures
        if len(failures) >= LOGIN_LIMIT:
            retry = max(1, math.ceil(LOGIN_WINDOW - (current - failures[0])))
            raise HTTPException(429, "Muitas tentativas de acesso. Tente novamente em alguns minutos.",
                                headers={"Retry-After": str(retry), "Cache-Control": "no-store"})
        admin = db.scalar(select(AdminUser).where(AdminUser.email == payload.email.strip().lower()))
        valid = verify_password(payload.password, admin.password_hash if admin else _DUMMY_HASH)
        if not admin or not valid:
            failures.append(monotonic())
            raise HTTPException(401, "E-mail ou senha inválidos.")
        response = new_session(request, db, admin)
        failures.clear()
        return response


@router.post("/admin/logout", dependencies=[Depends(local_only)])
def logout(request: Request, db: Session = Depends(get_db)):
    token = request.cookies.get(COOKIE, "")
    if token and len(token) <= 128:
        db.execute(delete(AdminSession).where(AdminSession.token_hash == digest(token)))
        db.commit()
    response = JSONResponse({"status": "ok"}, headers={"Cache-Control": "no-store"})
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return response


class ClientInput(BaseModel):
    slug: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=160)
    timezone: str = Field(min_length=1, max_length=64)


def require_admin(request: Request, db: Session):
    if current_admin(request, db) is None:
        raise HTTPException(401, "Entre novamente para continuar.")


def client_data(client: Client, integration=None):
    configured = bool(integration and integration.catalog and integration.encrypted_token)
    status = 'disabled' if client.administratively_disabled else 'active' if configured else 'pending'
    return {"id": client.id, "slug": client.slug, "name": client.name,
            "timezone": client.timezone, "is_active": client.is_active,
            "status": status, "administratively_disabled": client.administratively_disabled}


class ClientStatusInput(BaseModel):
    enabled: bool


@router.post('/admin/clients/{client_id}/status', dependencies=[Depends(local_only)])
def set_client_status(client_id: str, payload: ClientStatusInput, request: Request, db: Session = Depends(get_db)):
    require_admin(request, db)
    client = find_client(db, client_id)
    client.administratively_disabled = not payload.enabled
    result = client_data(client, get_integration(db, client_id))
    db.commit()
    return JSONResponse(result, headers={'Cache-Control': 'no-store'})


@router.get("/favicon.ico")
def favicon():
    return FileResponse(PAGE.parent / "static" / "favicon.ico", media_type="image/x-icon")


@router.get("/admin/clients", dependencies=[Depends(local_only)])
def clients(request: Request, db: Session = Depends(get_db)):
    require_admin(request, db)
    rows = db.scalars(select(Client).order_by(Client.name, Client.id)).all()
    try:
        integrations = {row.client_id: row for row in db.scalars(select(SavantIntegration)).all()}
        data = {"clients": [client_data(row, integrations.get(row.id)) for row in rows]}
    except DBAPIError as exc:
        args = getattr(exc.orig, 'args', ())
        if not args or (args[0] != 1146 and str(args[0]) != 'no such table: savant_integrations'):
            integration_db_error(db, exc)
        db.rollback()
        data = {"clients": [client_data(row) for row in rows], "warning": "Banco desatualizado: execute python -m alembic upgrade head."}
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.post("/admin/clients", dependencies=[Depends(local_only)])
def create_client(payload: ClientInput, request: Request, db: Session = Depends(get_db)):
    require_admin(request, db)
    try:
        client, created = register_client(db, slug=payload.slug, name=payload.name, timezone=payload.timezone)
        result = client_data(client, get_integration(db, client.id))
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Identificador já cadastrado. Atualize a lista.") from exc
    return JSONResponse({"client": result, "created": created}, status_code=201 if created else 200, headers={"Cache-Control": "no-store"})


# Savant configuration: local authenticated administrators only; no execution routes.


class SavantInput(BaseModel):
    base_url: str = Field(min_length=1, max_length=500)
    token: str = Field(default='', max_length=4096)


def find_client(db, client_id):
    client = db.get(Client, client_id)
    if client is None:
        raise HTTPException(404, 'Instalação não encontrada.')
    return client


def integration_db_error(db, exc):
    db.rollback()
    # MySQL/MariaDB missing table; SQLite equivalent for local regression tests.
    args = getattr(exc.orig, 'args', ())
    if args and (args[0] == 1146 or str(args[0]) == 'no such table: savant_integrations'):
        raise HTTPException(503, 'Banco de dados desatualizado. Pare o servidor e execute python -m alembic upgrade head no PowerShell.') from None
    # No SQL parameters or credentials are returned to the browser.
    raise HTTPException(503, 'Não foi possível acessar as configurações no banco de dados. Confira a conexão e as migrações.') from None


def get_integration(db, client_id):
    try:
        return db.get(SavantIntegration, client_id)
    except DBAPIError as exc:
        integration_db_error(db, exc)


def integration_data(row):
    data = row.catalog if row else None
    return {'base_url': row.base_url if row else '', 'has_token': bool(row and row.encrypted_token),
            'synced_at': row.synced_at.isoformat() + 'Z' if row and row.synced_at else None,
            'catalog': data}


@router.get('/admin/clients/{client_id}/savant', dependencies=[Depends(local_only)])
def savant_details(client_id: str, request: Request, db: Session = Depends(get_db)):
    require_admin(request, db)
    client = find_client(db, client_id)
    row = get_integration(db, client_id)
    return JSONResponse({'client': client_data(client, row), **integration_data(row)}, headers={'Cache-Control': 'no-store'})


@router.post('/admin/clients/{client_id}/savant', dependencies=[Depends(local_only)])
def save_savant(client_id: str, payload: SavantInput, request: Request, db: Session = Depends(get_db)):
    require_admin(request, db)
    find_client(db, client_id)
    row = get_integration(db, client_id)
    try:
        url = savant_catalog.normalize_url(payload.base_url)
        token = payload.token.strip()
        if token and (not token.isascii() or any(c.isspace() or ord(c) < 33 or ord(c) > 126 for c in token)):
            raise savant_catalog.CatalogError('Informe um token Bearer válido, sem espaços.')
        if not token and (not row or row.base_url != url):
            raise savant_catalog.CatalogError('Informe o token ao cadastrar ou alterar o endereço.')
        if row and row.base_url == url and not token:
            return JSONResponse(integration_data(row), headers={'Cache-Control': 'no-store'})
        if db.scalar(select(SavantIntegration.client_id).limit(1)) is not None:
            # Never silently generate a replacement key if existing credentials need it.
            savant_catalog.cipher()
        encrypted = savant_catalog.encrypt_token(token)
        if row is None:
            row = SavantIntegration(client_id=client_id, base_url=url, encrypted_token=encrypted, revision=str(uuid4()))
            db.add(row)
        else:
            row.base_url, row.encrypted_token, row.revision = url, encrypted, str(uuid4())
            row.catalog, row.synced_at = None, None
        db.commit()
    except savant_catalog.CatalogError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    except (OSError, ValueError):
        db.rollback()
        raise HTTPException(422, "Chave de proteção indisponível ou inválida.") from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Configuração alterada. Atualize a tela.') from None
    except DBAPIError as exc:
        integration_db_error(db, exc)
    return JSONResponse(integration_data(row), headers={'Cache-Control': 'no-store'})


@router.post('/admin/clients/{client_id}/savant/sync', dependencies=[Depends(local_only)])
def sync_savant(client_id: str, request: Request, db: Session = Depends(get_db)):
    require_admin(request, db)
    find_client(db, client_id)
    row = get_integration(db, client_id)
    if row is None:
        raise HTTPException(422, 'Salve a conexão antes de sincronizar.')
    url, encrypted, revision = row.base_url, row.encrypted_token, row.revision
    db.rollback()  # Release connection while waiting for the remote API.
    try:
        token = savant_catalog.decrypt_token(encrypted)
        data = savant_catalog.fetch_catalog(url, token)
    except savant_catalog.CatalogError as exc:
        raise HTTPException(502, str(exc)) from None
    timestamp = now()
    changed = db.execute(update(SavantIntegration).where(SavantIntegration.client_id == client_id,
        SavantIntegration.revision == revision).values(catalog=data, synced_at=timestamp))
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, 'A conexão mudou durante a sincronização. Tente novamente.')
    db.commit()
    return JSONResponse(integration_data(db.get(SavantIntegration, client_id)), headers={'Cache-Control': 'no-store'})
