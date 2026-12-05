import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from headbop.analytics import Analytics, Visit
from headbop.commerce import Commerce, CommerceConfig
from headbop.database import SupabaseAuthStore
from headbop.main import create_app


@pytest.fixture
def app(tmp_path, monkeypatch):
    for name, value in {'HEADBOP_ENV':'development','HEADBOP_COMMERCE':'1','HEADBOP_ANALYTICS_ENABLED':'1',
                        'HEADBOP_ADMIN_EMAIL':'owner@example.com','HEADBOP_PRIVACY_KEY':'test-private-key-32-characters-only',
                        'SUPABASE_DB_URL':'','HEADBOP_PUBLIC_ORIGIN':''}.items():
        monkeypatch.setenv(name,value)
    return create_app(tmp_path)


def login(client):
    client.headers['Origin']='http://testserver'
    response=client.post('/api/auth/guest')
    assert response.status_code==200
    client.headers['X-CSRF-Token']=response.json()['csrf']


def visit(**changes):
    return {'visitor':str(uuid4()),'page':'home','source':'google','device':'mobile','view':True, **changes}


def test_public_collection_privacy_origin_and_no_auth_identity(app):
    with TestClient(app) as client:
        event=visit()
        assert client.post('/api/analytics/event',json=event).status_code==403
        client.headers['Origin']='http://testserver'
        assert client.post('/api/analytics/event',json=event).status_code==204
        assert client.post('/api/analytics/event',json={**event,'view':False}).status_code==204
        assert client.post('/api/analytics/event',json={**event,'page':'studio','source':'direct'}).status_code==204
        assert client.post('/api/analytics/event',json=visit(),headers={'DNT':'1'}).status_code==204
        assert client.post('/api/analytics/event',json=visit(),headers={'Sec-GPC':'1'}).status_code==204
        assert client.post('/api/analytics/event',json={**event,'email':'private@example.com'}).status_code==422
        assert client.post('/api/analytics/event',json={**event,'page':'/api/projects/private'}).status_code==422
        assert client.post('/api/analytics/event',content=b'x'*1025).status_code==413
        snapshot=app.state.analytics.snapshot(7)
        assert snapshot['visits']==1 and snapshot['views']==2 and snapshot['studio']==1
        assert snapshot['sources']==[{'source':'google','visits':1}]
        with app.state.auth._connect() as db:
            assert db.execute('SELECT COUNT(*) AS n FROM users').fetchone()['n']==0
            assert event['visitor'] != db.execute('SELECT visitor FROM analytics_visits LIMIT 1').fetchone()['visitor']
        assert client.get('/api/admin/metrics').status_code==401
        assert client.get('/admin').headers['x-robots-tag']=='noindex, nofollow'
        assert '/admin' not in client.get('/sitemap.xml').text


def test_admin_otp_binding_rotation_replay_expiry_and_logout(app, monkeypatch):
    mail=[]
    monkeypatch.setattr(app.state.commerce,'send_code',lambda email,code: mail.append((email,code)) or True)
    with TestClient(app) as client:
        other = TestClient(app)
        login(client)
        login(other)
        assert client.get('/api/admin/metrics').status_code==403
        challenge=client.post('/api/admin/request-code').json()['challenge']
        assert len(mail)==1 and mail[0][0]=='owner@example.com'
        payload={'challenge':challenge,'code':mail[0][1]}
        assert other.post('/api/admin/verify',json=payload).status_code==400
        assert client.post('/api/admin/verify',json={**payload,'code':'bad'}).status_code==422
        response=client.post('/api/admin/verify',json=payload)
        assert response.status_code==200
        client.headers['X-CSRF-Token']=response.json()['csrf']
        assert client.get('/api/admin/metrics?days=90').status_code==200
        assert client.get('/api/admin/metrics?days=999999').status_code==422
        assert other.get('/api/admin/metrics').status_code==403
        assert client.post('/api/admin/verify',json=payload).status_code==400
        assert client.get('/api/admin/metrics').status_code==200
        clock = app.state.analytics.clock
        now = clock()
        app.state.analytics.clock = lambda: now + 3601
        assert client.get('/api/admin/metrics').status_code == 403
        app.state.analytics.clock = clock
        assert client.post('/api/admin/logout',headers={'X-CSRF-Token':'forged'}).status_code==403
        assert client.post('/api/admin/logout').status_code==204
        assert client.get('/api/admin/metrics').status_code==403
        assert client.get('/api/access').status_code==200


def test_admin_attempts_delivery_failure_and_retention(app, monkeypatch):
    monkeypatch.setattr(app.state.commerce,'send_code',lambda email,code: True)
    with TestClient(app) as client:
        login(client)
        challenge=client.post('/api/admin/request-code').json()['challenge']
        assert client.post('/api/admin/request-code').status_code==429
        for _ in range(6):
            assert client.post('/api/admin/verify',json={'challenge':challenge,'code':'00000000'}).status_code==400
        with app.state.auth._connect() as db:
            assert db.execute('SELECT attempts FROM admin_challenges WHERE id=?',(challenge,)).fetchone()['attempts']==5
        analytics=app.state.analytics
        analytics.collect(Visit(**visit()))
        now=analytics.clock()
        analytics.clock=lambda:now+92*86400
        analytics.cleanup()
        with app.state.auth._connect() as db:
            assert db.execute('SELECT COUNT(*) AS n FROM analytics_visits').fetchone()['n']==0
            assert db.execute('SELECT COUNT(*) AS n FROM admin_challenges').fetchone()['n']==0


def test_analytics_postgres_persistence(monkeypatch):
    dsn=os.getenv('HEADBOP_TEST_DB_URL')
    if not dsn:
        pytest.skip('Disposable migrated Postgres required')
    monkeypatch.setenv('HEADBOP_ANALYTICS_ENABLED','1')
    monkeypatch.setenv('HEADBOP_ADMIN_EMAIL','owner@example.com')
    auth=SupabaseAuthStore(dsn)
    auth.open()
    commerce=Commerce(auth,CommerceConfig(True,False,'','',''))
    try:
        analytics=Analytics(commerce)
        for table in ['analytics_visits','analytics_counts','admin_challenges','admin_sessions']:
            with auth._connect() as db:
                db.execute(f'DELETE FROM {table}')
        analytics.collect(Visit(**visit()))
        analytics.checkout()
        assert Analytics(commerce).snapshot(1)['visits']==1
        assert Analytics(commerce).snapshot(1)['checkout']==1
    finally:
        commerce.cakto.client.close()
        auth.pool.close()


def test_delivery_failure_invalidates_code(app, monkeypatch):
    monkeypatch.setattr(app.state.commerce, 'send_code', lambda email, code: False)
    with TestClient(app) as client:
        login(client)
        assert client.post('/api/admin/request-code').status_code == 503
        with app.state.auth._connect() as db:
            assert db.execute('SELECT consumed FROM admin_challenges').fetchone()['consumed'] == 1


def test_expired_code_and_changed_admin_email_refuse_access(app, monkeypatch):
    codes = []
    monkeypatch.setattr(app.state.commerce, 'send_code', lambda email, code: codes.append(code) or True)
    with TestClient(app) as client:
        login(client)
        challenge = client.post('/api/admin/request-code').json()['challenge']
        now = app.state.analytics.clock()
        app.state.analytics.clock = lambda: now + 601
        assert client.post('/api/admin/verify', json={'challenge': challenge, 'code': codes[0]}).status_code == 400
        app.state.analytics.clock = lambda: now
        app.state.analytics.email = 'new-owner@example.com'
        assert client.post('/api/admin/verify', json={'challenge': challenge, 'code': codes[0]}).status_code == 400


def test_admin_rejected_cooldown_does_not_consume_hourly_allowance(app, monkeypatch):
    from fastapi import HTTPException
    analytics = app.state.analytics
    now = analytics.clock()
    monkeypatch.setattr(analytics, 'clock', lambda: now)
    delivered = []
    monkeypatch.setattr(app.state.commerce, 'send_code', lambda email, code: delivered.append(code) or True)
    analytics.challenge('test-session')
    for _ in range(8):
        with pytest.raises(HTTPException) as exc:
            analytics.challenge('test-session')
        assert exc.value.status_code == 429
        assert exc.value.headers['Retry-After'] == '60'
    with app.state.auth._connect() as db:
        row = db.execute('SELECT count FROM rate_limits WHERE bucket=?',
                         (app.state.auth.private_hash('admin-mail-hour'),)).fetchone()
        assert row['count'] == 1
    for index in range(1, 5):
        now += 61
        analytics.challenge('test-session')
    now += 61
    with pytest.raises(HTTPException) as exc:
        analytics.challenge('test-session')
    assert int(exc.value.headers['Retry-After']) > 3000
    assert len(delivered) == 5
