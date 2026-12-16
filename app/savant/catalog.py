import json
import os
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

import httpx
from cryptography.fernet import Fernet, InvalidToken
from app.core.config import settings
from app.core.diagnostics import http_status, transport_error

KEY_PATH = Path(__file__).resolve().parents[2] / 'secrets' / 'savant-token.key'
KEY_LOCK = Lock()
MAX_BYTES = 2 * 1024 * 1024


class CatalogError(Exception):
    pass


def cipher(create=False):
    value = os.environ.get('SAVANT_ENCRYPTION_KEY')
    if value:
        return Fernet(value.encode('ascii'))
    if settings.app_env != 'development':
        raise CatalogError('Chave de proteção não configurada.')
    # Single-process local development; production must inject a managed key.
    with KEY_LOCK:
        if not KEY_PATH.exists():
            if not create:
                raise CatalogError('Chave local indisponível. Restaure a chave antes de continuar.')
            KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
            try:
                with KEY_PATH.open('xb') as file:
                    if os.name != 'nt':
                        os.chmod(KEY_PATH, 0o600)
                    file.write(Fernet.generate_key())
            except FileExistsError:
                pass
        return Fernet(KEY_PATH.read_bytes())


def encrypt_token(token):
    try:
        return cipher(create=True).encrypt(token.encode('utf-8')).decode('ascii')
    except (OSError, ValueError, CatalogError) as exc:
        raise CatalogError('Não foi possível proteger a credencial local.') from exc


def decrypt_token(value):
    try:
        return cipher().decrypt(value.encode('ascii')).decode('utf-8')
    except (OSError, ValueError, InvalidToken, CatalogError) as exc:
        raise CatalogError('Não foi possível recuperar a credencial. Confira a chave local.') from exc


def normalize_url(value):
    try:
        url = urlsplit(value.strip())
        port = url.port
        if (url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password
                or url.query or url.fragment or url.path not in ('', '/') or any(c.isspace() for c in value)
                or '\\' in value or (port is not None and port == 0)):
            raise ValueError()
        if url.scheme == 'http' and url.hostname not in ('localhost', '127.0.0.1', '::1'):
            raise ValueError()
        return str(httpx.URL(value.strip())).rstrip('/')
    except (ValueError, httpx.InvalidURL):
        raise CatalogError('Informe a URL base HTTPS, sem caminho, ou HTTP apenas no computador local.') from None


def validate_catalog(data):
    if not isinstance(data, dict) or data.get('schema_version') != 1:
        raise CatalogError('Versão do catálogo não suportada.')
    for key in ('rooms', 'devices', 'scenes'):
        if not isinstance(data.get(key), list) or not all(isinstance(v, dict) for v in data[key]):
            raise CatalogError('Catálogo Savant inválido.')
    for key in ('action_schemas', 'operations'):
        if not isinstance(data.get(key), dict):
            raise CatalogError('Catálogo Savant incompleto.')
    if not isinstance(data.get('version'), str) or not data['version']:
        raise CatalogError('Catálogo sem versão.')
    if not all(isinstance(d.get('id'), str) and isinstance(d.get('name'), str) and isinstance(d.get('actions'), list)
               and all(isinstance(a, str) for a in d['actions']) for d in data['devices']):
        raise CatalogError('Equipamentos do catálogo inválidos.')
    if len({d['id'] for d in data['devices']}) != len(data['devices']):
        raise CatalogError('Equipamentos duplicados no catálogo.')
    return data


def fetch_catalog(base_url, token):
    try:
        with httpx.Client(timeout=httpx.Timeout(10.0, connect=5.0), follow_redirects=False, trust_env=False) as client:
            with client.stream('GET', normalize_url(base_url) + '/api/v1/catalog', headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}) as response:
                if response.status_code in (401, 403):
                    raise CatalogError(http_status('API Savant (catálogo)', response.status_code) + ' Confira o token Bearer e o Cloudflare.')
                if response.status_code != 200:
                    raise CatalogError(http_status('API Savant (catálogo)', response.status_code))
                raw = bytearray()
                for chunk in response.iter_bytes():
                    raw.extend(chunk)
                    if len(raw) > MAX_BYTES:
                        raise CatalogError('Catálogo acima do limite de 2 MB.')
                return validate_catalog(json.loads(raw))
    except httpx.HTTPError as exc:
        raise CatalogError(transport_error('API Savant (catálogo)', exc)) from None
    except (ValueError, UnicodeError):
        raise CatalogError('Resposta do Savant não é um catálogo JSON válido.') from None
