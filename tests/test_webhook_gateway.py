import httpx
import pytest
from fastapi.testclient import TestClient
from app.channels import webhook_gateway as gateway

PATH = '/webhooks/whatsapp/20fc30c6-2f3b-481d-949f-772f0b74dd8d'
HEADERS = {'X-Savant-Webhook-Token': 'test_token_only'}

@pytest.fixture
def ingress():
    calls = []
    def upstream(request):
        calls.append(request)
        return httpx.Response(202, json={'status': 'received'}, headers={'set-cookie': 'private=1'})
    with TestClient(gateway.create_app(httpx.MockTransport(upstream))) as client:
        yield client, calls

@pytest.mark.parametrize('path', ['/', '/admin', '/docs', '/openapi.json', '/ready', '/static/brand.css', '/admin/clients'])
def test_private_paths(ingress, path):
    client, calls = ingress
    assert client.get(path).status_code == 404
    assert client.post(path, headers=HEADERS).status_code == 404
    assert not calls


def test_only_webhook(ingress):
    client, calls = ingress
    r = client.post(PATH, headers={**HEADERS, 'Cookie': 'secret=1', 'X-Forwarded-For': '1.2.3.4'}, json={'event': 'messages.upsert'})
    assert r.status_code == 202 and r.json() == {'status': 'received'}
    assert 'set-cookie' not in r.headers
    assert len(calls) == 1
    assert str(calls[0].url) == gateway.UPSTREAM + PATH
    assert calls[0].headers['x-savant-webhook-token'] == HEADERS['X-Savant-Webhook-Token']
    assert 'cookie' not in calls[0].headers and 'x-forwarded-for' not in calls[0].headers


def test_rejected_requests(ingress):
    client, calls = ingress
    assert client.post(PATH).status_code == 401
    assert client.get(PATH).status_code == 405
    assert client.post(PATH + '/', headers=HEADERS).status_code == 404
    assert client.post(PATH + '?redirect=/admin', headers=HEADERS).status_code == 404
    assert client.post('/webhooks/whatsapp/not-uuid', headers=HEADERS).status_code == 404
    assert not calls


def test_size_limit(ingress, monkeypatch):
    client, calls = ingress
    monkeypatch.setattr(gateway, 'MAX_BODY', 4)
    assert client.post(PATH, headers=HEADERS, content=b'12345').status_code == 413
    assert not calls

@pytest.mark.parametrize('status,expected', [(401,401),(307,502),(500,502)])
def test_safe_upstream_response(status, expected):
    def upstream(request):
        return httpx.Response(status, text='private error', headers={'location':'/admin'})
    with TestClient(gateway.create_app(httpx.MockTransport(upstream))) as client:
        r = client.post(PATH, headers=HEADERS, json={})
        assert r.status_code == expected
        assert 'private error' not in r.text and 'location' not in r.headers


def test_no_retry_on_error():
    calls=[]
    def upstream(request):
        calls.append(request)
        raise httpx.ReadTimeout('timeout',request=request)
    with TestClient(gateway.create_app(httpx.MockTransport(upstream))) as client:
        assert client.post(PATH, headers=HEADERS, json={}).status_code == 503
        assert len(calls)==1
