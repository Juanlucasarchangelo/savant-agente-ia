from test_admin_access import browser, PAYLOAD


def test_installation_registration(browser):
    client, _ = browser
    payload = {"name": "ImportsBR", "slug": "importsbr", "timezone": "America/Sao_Paulo"}
    assert client.get('/admin/clients').status_code == 401
    assert client.post('/admin/clients', json=payload).status_code == 401
    assert client.post('/admin/setup', json=PAYLOAD).status_code == 200
    assert client.get('/admin/clients').json() == {'clients': []}
    response = client.post('/admin/clients', json=payload)
    assert response.status_code == 201
    row = response.json()['client']
    assert row['is_active'] is False
    assert client.post('/admin/clients', json=payload).json()['client']['id'] == row['id']
    assert client.post('/admin/clients', json={**payload, 'name': 'Other'}).status_code == 422
    assert client.post('/admin/clients', json={**payload, 'slug': 'bad slug'}).status_code == 422
    assert client.post('/admin/clients', json=payload, headers={'Origin':'https://other.example'}).status_code == 403
    assert client.get('/admin/clients').json()['clients'] == [row]
    assert client.post('/admin/logout', json={}).status_code == 200
    assert client.get('/admin/clients').status_code == 401


def test_brand_assets(browser):
    client, _ = browser
    page = client.get('/')
    assert page.status_code == 200
    assert 'Content-Security-Policy' in page.headers
    assert '/static/brand.css' in page.text
    assert '/static/admin.js' in page.text
    for path in ['/static/brand.css','/static/admin.js','/static/importsbr-logo.svg','/static/favicon.svg','/favicon.ico']:
        assert client.get(path).status_code == 200
    assert client.get('/static/../admin.html').status_code == 404
