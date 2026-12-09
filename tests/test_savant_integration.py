import json

import httpx
import pytest

from test_admin_access import browser, PAYLOAD
from app.savant import catalog
from app.savant.models import SavantIntegration


SAMPLE = {'schema_version': 1, 'version': 'test-v1',
          'rooms': [{'id': 'room-a', 'name': 'Sala'}],
          'devices': [{'id': 'device-a', 'name': 'Luz', 'room_id': 'room-a', 'actions': ['turn_on']}],
          'scenes': [], 'action_schemas': {'turn_on': {}}, 'operations': {}}


@pytest.fixture
def local_key(monkeypatch, tmp_path):
    monkeypatch.delenv('SAVANT_ENCRYPTION_KEY', raising=False)
    monkeypatch.setattr(catalog, 'KEY_PATH', tmp_path / 'secrets' / 'savant-token.key')


def test_integration_lifecycle(browser, local_key, monkeypatch):
    client, factory = browser
    assert client.get('/admin/clients/no-id/savant').status_code == 401
    client.post('/admin/setup', json=PAYLOAD)
    ids = [client.post('/admin/clients', json={'name': n, 'slug': n.lower(), 'timezone': 'UTC'}).json()['client']['id'] for n in ('Alpha','Beta')]
    path, other = [f'/admin/clients/{i}/savant' for i in ids]
    assert client.get(path).json()['has_token'] is False
    assert client.post(path+'/sync', json={}).status_code == 422
    assert client.post(path, json={'base_url':'http://example.com', 'token':'test-token'}).status_code == 422
    assert client.post(path, json={'base_url':'https://example.com/api/v1/catalog', 'token':'test-token'}).status_code == 422
    assert client.post(path, json={'base_url':'https://example.com', 'token':'test-token'}, headers={'Origin':'https://other.example'}).status_code == 403
    saved = client.post(path, json={'base_url':'https://example.com/', 'token':'test-token'})
    assert saved.status_code == 200 and saved.json()['has_token'] and 'test-token' not in saved.text
    with factory() as db:
        row = db.get(SavantIntegration, ids[0])
        assert row.encrypted_token != 'test-token'
        assert catalog.decrypt_token(row.encrypted_token) == 'test-token'
    assert client.get(other).json()['has_token'] is False
    assert client.post(path, json={'base_url':'https://other.example', 'token':''}).status_code == 422
    def remote(url, token):
        assert url == 'https://example.com' and token == 'test-token'
        return SAMPLE
    monkeypatch.setattr(catalog, 'fetch_catalog', remote)
    synced = client.post(path+'/sync', json={})
    assert synced.status_code == 200 and synced.json()['catalog'] == SAMPLE
    assert client.get(path).json()['client']['is_active'] is False
    assert client.post(path, json={'base_url':'https://example.com', 'token':''}).json()['catalog'] == SAMPLE
    def fail(*args):
        raise catalog.CatalogError('Falha simulada')
    monkeypatch.setattr(catalog, 'fetch_catalog', fail)
    assert client.post(path+'/sync', json={}).status_code == 502
    assert client.get(path).json()['catalog'] == SAMPLE
    assert client.post(path, json={'base_url':'https://example.com', 'token':'new-token'}).json()['catalog'] is None
    assert client.get(other).json()['catalog'] is None
    client.post('/admin/logout', json={})
    assert client.post(path+'/sync', json={}).status_code == 401


def test_fetch_http_contract(monkeypatch):
    real = httpx.Client
    def handler(req):
        assert req.method == 'GET'
        assert str(req.url) == 'https://example.com/api/v1/catalog'
        assert req.headers['authorization'] == 'Bearer test-token'
        return httpx.Response(200, json=SAMPLE)
    monkeypatch.setattr(catalog.httpx, 'Client', lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    assert catalog.fetch_catalog('https://example.com', 'test-token') == SAMPLE


@pytest.mark.parametrize('bad', [{}, {**SAMPLE, 'devices': [{'id':'bad'}]}, {**SAMPLE, 'version':None}])
def test_invalid_catalog(bad):
    with pytest.raises(catalog.CatalogError):
        catalog.validate_catalog(bad)


def test_missing_migration_returns_actionable_error(browser):
    client, factory = browser
    client.post('/admin/setup', json=PAYLOAD)
    cid = client.post('/admin/clients', json={'name':'Alpha','slug':'alpha','timezone':'UTC'}).json()['client']['id']
    with factory() as db:
        SavantIntegration.__table__.drop(db.get_bind())
    path = f'/admin/clients/{cid}/savant'
    for response in (client.get(path), client.post(path, json={'base_url':'https://example.com','token':'test-token'}), client.post(path+'/sync', json={})):
        assert response.status_code == 503
        assert 'alembic upgrade head' in response.json()['detail']
        assert 'test-token' not in response.text
    assert client.get('/admin/clients').status_code == 200
