from concurrent.futures import ThreadPoolExecutor

import pytest
from app.api import admin
from test_admin_access import browser, PAYLOAD


@pytest.fixture(autouse=True)
def reset_limit(browser, monkeypatch):
    client, _ = browser
    monkeypatch.setattr(client.app.state, 'admin_login_failures', [], raising=False)


def attempt(client, email=None, password='wrong'):
    return client.post('/admin/login', json={'email': email or PAYLOAD['email'], 'password': password})


def test_limit_and_expiry(browser, monkeypatch):
    client, _ = browser
    assert client.post('/admin/setup', json=PAYLOAD).status_code == 200
    client.post('/admin/logout', json={})
    clock = [1000.0]
    monkeypatch.setattr(admin, 'monotonic', lambda: clock[0])
    for i in range(5):
        assert attempt(client, f'unknown{i}@example.com').status_code == 401
    blocked = attempt(client, password=PAYLOAD['password'])
    assert blocked.status_code == 429
    assert blocked.headers['retry-after'] == '300'
    clock[0] += 299
    assert attempt(client).headers['retry-after'] == '1'
    clock[0] += 1
    assert attempt(client, password=PAYLOAD['password']).status_code == 200


def test_success_resets_failures(browser):
    client, _ = browser
    assert client.post('/admin/setup', json=PAYLOAD).status_code == 200
    for _ in range(4):
        assert attempt(client).status_code == 401
    assert attempt(client, password=PAYLOAD['password']).status_code == 200
    for _ in range(5):
        assert attempt(client).status_code == 401
    assert attempt(client).status_code == 429


def test_concurrent_attempts(browser):
    client, _ = browser
    assert client.post('/admin/setup', json=PAYLOAD).status_code == 200
    with ThreadPoolExecutor(max_workers=10) as pool:
        statuses = list(pool.map(lambda i: attempt(client, f'unknown{i}@example.com').status_code, range(10)))
    assert statuses.count(401) == 5
    assert statuses.count(429) == 5
