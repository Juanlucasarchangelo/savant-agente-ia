from app.monitoring import watchdog as w
import httpx


def test_incident_lifecycle(tmp_path):
    db=w.store(tmp_path/'watchdog.db')
    with db:
        for n in range(3):w.record(db,'a','savant',False,'DNS',f'2026-12-16T12:00:0{n}+00:00')
        assert db.execute('SELECT status FROM checks').fetchone()[0]=='failure'
        assert db.execute('SELECT count(*) FROM incidents').fetchone()[0]==1
        w.record(db,'a','savant',False,'DNS','2026-12-16T12:00:03+00:00')
        assert db.execute('SELECT count(*) FROM incidents').fetchone()[0]==1
        w.record(db,'a','savant',True,'OK','2026-12-16T12:00:04+00:00')
        assert db.execute('SELECT ended_at FROM incidents').fetchone()[0]=='2026-12-16T12:00:04+00:00'
    db.close()
    db=w.store(tmp_path/'watchdog.db');assert db.execute('SELECT failures FROM checks').fetchone()[0]==0;db.close()


def test_evolution_state_and_savant(monkeypatch):
    monkeypatch.setattr(w.crypto,'decrypt_token',lambda _: 'test')
    calls=[]
    def reply(req):
        calls.append(req.method)
        if req.url.path.endswith('/catalog'):return httpx.Response(200,json={})
        return httpx.Response(200,json={'instance':{'state':'open'}})
    cfg={'base_url':'https://example.com','instance':'test','encrypted_key':'x','encrypted_token':'x'}
    with httpx.Client(transport=httpx.MockTransport(reply)) as http:
        assert w.savant_check(http,cfg)[0]
        assert w.evolution_state(http,cfg)[0]
    assert calls==['GET','GET']


def test_dns_error():
    import socket
    def fail():
        try:raise socket.gaierror(-2,'hidden host')
        except socket.gaierror as exc:raise httpx.ConnectError('secret') from exc
    ok,msg=w.check_call(fail,'Savant');assert not ok and 'DNS' in msg and 'secret' not in msg


def test_short_failure_is_saved(tmp_path):
    db=w.store(tmp_path/'short.db')
    with db:
        w.record(db,'a','evolution',False,'Timeout')
        assert db.execute('SELECT status FROM checks').fetchone()[0]=='warning'
        w.record(db,'a','evolution',True,'OK')
        assert db.execute('SELECT ended_at FROM incidents').fetchone()[0] is not None
    db.close()


def test_cycle_serialization(monkeypatch,tmp_path):
    calls=[]
    def collect(path):
        calls.append(path)
        assert w.cycle(path) is False
    monkeypatch.setattr(w,'_collect_cycle',collect)
    assert w.cycle(tmp_path/'check.db') is True
    assert len(calls)==1


def test_manual_recheck_admin(browser,monkeypatch):
    from test_admin_access import PAYLOAD
    client,_=browser
    calls=[]
    monkeypatch.setattr(w,'cycle',lambda: calls.append(1) or True)
    monkeypatch.setattr(w,'snapshot',lambda db: {'checks':[], 'traffic':[], 'incidents':[]})
    assert client.post('/admin/monitoring/recheck',json={}).status_code==401
    assert not calls
    assert client.post('/admin/setup',json=PAYLOAD).status_code==200
    assert client.post('/admin/monitoring/recheck',json={},headers={'Origin':'https://example.com'}).status_code==403
    assert not calls
    r=client.post('/admin/monitoring/recheck',json={})
    assert r.status_code==200 and r.json()['rechecked'] is True
    assert len(calls)==1

from test_admin_access import browser


def test_monitoring_history_precedes_health(browser,monkeypatch):
    from test_admin_access import PAYLOAD
    client,_=browser
    monkeypatch.setattr(w,'snapshot',lambda db: {'checks':[], 'traffic':[], 'incidents':[]})
    assert client.get('/admin/monitoring/watchdog').status_code==401
    assert client.post('/admin/setup',json=PAYLOAD).status_code==200
    assert client.get('/admin/monitoring/watchdog').status_code==200
    page=client.get('/').text
    assert page.index('id="monRows"')<page.index('id="healthSection"')
    assert 'id="healthActivity"' not in page
