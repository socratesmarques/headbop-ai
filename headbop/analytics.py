"""First-party, bounded analytics and session-bound operator authentication."""
from datetime import datetime, timedelta
import hmac
import logging
import math
import os
from pathlib import Path
import secrets
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .commerce import normalized_email
from .database import SupabaseAuthStore
from .security import COOKIE, fail

ZONE = ZoneInfo('America/Sao_Paulo')
STATIC = Path(__file__).parent / 'static'


class Visit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    visitor: str = Field(pattern=r'^[a-f0-9-]{36}$')
    page: Literal['home', 'studio', 'terms', 'privacy', 'support']
    source: Literal['direct', 'google', 'instagram', 'tiktok', 'youtube', 'facebook', 'other']
    device: Literal['mobile', 'tablet', 'desktop']
    view: bool = False


class AdminCode(BaseModel):
    model_config = ConfigDict(extra='forbid')
    challenge: str = Field(pattern=r'^[a-f0-9]{32}$')
    code: str = Field(pattern=r'^\d{8}$')


class Analytics:
    def __init__(self, commerce):
        self.commerce, self.auth = commerce, commerce.auth
        self.clock = self.auth.clock
        self.enabled = os.getenv('HEADBOP_ANALYTICS_ENABLED', '0') == '1'
        email = os.getenv('HEADBOP_ADMIN_EMAIL', '')
        self.email = normalized_email(email) if email else ''
        if self.enabled and not isinstance(self.auth, SupabaseAuthStore):
            with self.auth._connect() as db:
                db.executescript(Path(__file__).with_suffix('.sql').read_text())

    def day(self):
        return datetime.fromtimestamp(self.clock(), ZONE).date().isoformat()

    def session_hash(self, token):
        return self.auth.private_hash('admin:' + self.email + ':' + (token or ''))

    def collect(self, visit):
        if not self.enabled:
            return
        day = self.day()
        visitor = self.auth.private_hash('analytics:' + day + ':' + visit.visitor)
        with self.commerce.transaction() as db:
            first = db.execute('SELECT source,device FROM analytics_visits WHERE day=? AND visitor=? LIMIT 1', (day, visitor)).fetchone()
            source, device = (first['source'], first['device']) if first else (visit.source, visit.device)
            db.execute('''INSERT INTO analytics_visits VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(day,visitor,page) DO UPDATE SET
                views=analytics_visits.views+excluded.views,last_seen=excluded.last_seen''',
                (day, visitor, visit.page, source, device, int(visit.view), self.clock()))

    def checkout(self):
        if not self.enabled:
            return
        try:
            with self.commerce.transaction() as db:
                db.execute('''INSERT INTO analytics_counts VALUES(?,?,1)
                    ON CONFLICT(day,event) DO UPDATE SET count=analytics_counts.count+1''',
                    (self.day(), 'checkout'))
        except Exception:
            logging.getLogger('headbop').warning('Analytics checkout count unavailable')

    def challenge(self, token):
        if not self.enabled or not self.email:
            fail(503, 'admin_unavailable')
        # Check both windows before charging either; refused sends consume neither.
        now = self.clock()
        policies = [('admin-mail-hour', 5, 3600), ('admin-mail-minute', 1, 60)]
        with self.commerce.transaction() as db:
            buckets, retry = [], 0
            for key, limit, window in policies:
                bucket = self.auth.private_hash(key)
                row = db.execute('SELECT count,expires_at FROM rate_limits WHERE bucket=?', (bucket,)).fetchone()
                active = row is not None and row['expires_at'] > now
                if active and row['count'] >= limit:
                    retry = max(retry, max(1, math.ceil(row['expires_at'] - now)))
                buckets.append((bucket, window, active))
            if retry:
                fail(429, 'rate_limited', seconds=retry)
            for bucket, window, active in buckets:
                if active:
                    db.execute('UPDATE rate_limits SET count=count+1 WHERE bucket=?', (bucket,))
                else:
                    db.execute("""INSERT INTO rate_limits VALUES(?,?,?) ON CONFLICT(bucket)
                        DO UPDATE SET count=excluded.count,expires_at=excluded.expires_at""",
                               (bucket, 1, now + window))
        challenge, code = secrets.token_hex(16), f'{secrets.randbelow(100_000_000):08d}'
        session = self.session_hash(token)
        with self.commerce.transaction() as db:
            db.execute('UPDATE admin_challenges SET consumed=1 WHERE session_hash=?', (session,))
            db.execute('INSERT INTO admin_challenges VALUES(?,?,?,?,0,0)',
                       (challenge, session, self.auth.private_hash('admin-code:' + challenge + ':' + code), self.clock()+600))
        # The challenge is committed first; never automatically retry a delivery.
        if not self.commerce.send_code(self.email, code):
            with self.commerce.transaction() as db:
                db.execute('UPDATE admin_challenges SET consumed=1 WHERE id=?', (challenge,))
            fail(503, 'admin_email_unavailable')
        return challenge

    def verify(self, token, data, new_token):
        valid = False
        with self.commerce.transaction() as db:
            row = db.execute('SELECT * FROM admin_challenges WHERE id=? AND session_hash=?',
                             (data.challenge, self.session_hash(token))).fetchone()
            if row and not row['consumed'] and row['expires_at'] > self.clock() and row['attempts'] < 5:
                db.execute('UPDATE admin_challenges SET attempts=attempts+1 WHERE id=?', (data.challenge,))
                valid = hmac.compare_digest(row['code_hash'], self.auth.private_hash('admin-code:' + data.challenge + ':' + data.code))
                if valid:
                    db.execute('UPDATE admin_challenges SET consumed=1 WHERE id=?', (data.challenge,))
                    db.execute('INSERT INTO admin_sessions VALUES(?,?)', (self.session_hash(new_token), self.clock()+3600))
        if not valid:
            fail(400, 'invalid_recovery_code')

    def require_admin(self, token):
        if not self.enabled or not self.email or not token:
            fail(403, 'admin_required')
        with self.auth._connect() as db:
            row = db.execute('SELECT expires_at FROM admin_sessions WHERE session_hash=?', (self.session_hash(token),)).fetchone()
        if row is None or row['expires_at'] <= self.clock():
            fail(403, 'admin_required')

    def cleanup(self):
        if not self.enabled:
            return
        cutoff = (datetime.fromtimestamp(self.clock(), ZONE).date()-timedelta(days=90)).isoformat()
        with self.commerce.transaction() as db:
            for table in ['analytics_visits', 'analytics_counts']:
                db.execute(f'DELETE FROM {table} WHERE day<?', (cutoff,))
            for table in ['admin_sessions', 'admin_challenges']:
                db.execute(f'DELETE FROM {table} WHERE expires_at<=?', (self.clock(),))

    def snapshot(self, days):
        since = (datetime.fromtimestamp(self.clock(), ZONE).date()-timedelta(days=days-1)).isoformat()
        start = datetime.fromisoformat(since).replace(tzinfo=ZONE).timestamp()
        with self.auth._connect() as db:
            daily = [dict(r) for r in db.execute('''SELECT day,COUNT(DISTINCT visitor) AS visits,SUM(views) AS views
                FROM analytics_visits WHERE day>=? GROUP BY day ORDER BY day''', (since,)).fetchall()]
            sources = [dict(r) for r in db.execute('''SELECT source,COUNT(DISTINCT visitor) AS visits
                FROM analytics_visits WHERE day>=? GROUP BY source ORDER BY visits DESC''', (since,)).fetchall()]
            devices = [dict(r) for r in db.execute('''SELECT device,COUNT(DISTINCT visitor) AS visits
                FROM analytics_visits WHERE day>=? GROUP BY device ORDER BY visits DESC''', (since,)).fetchall()]
            def scalar(sql, params=()):
                return db.execute(sql, params).fetchone()['n']
            result = {'daily': daily, 'sources': sources, 'devices': devices, 'days': days,
                'active': scalar('SELECT COUNT(DISTINCT visitor) AS n FROM analytics_visits WHERE last_seen>?', (self.clock()-300,)),
                'studio': scalar("SELECT COUNT(*) AS n FROM analytics_visits WHERE day>=? AND page='studio'", (since,)),
                'checkout': scalar("SELECT COALESCE(SUM(count),0) AS n FROM analytics_counts WHERE day>=?", (since,)),
                'visits': sum(r['visits'] for r in daily), 'views': sum(r['views'] for r in daily)}
            if self.commerce.config.enabled:
                result.update({
                    'renders': [dict(r) for r in db.execute('SELECT state,free,COUNT(*) AS count FROM preview_jobs WHERE created_at>=? GROUP BY state,free', (start,)).fetchall()],
                    'paid': scalar("SELECT COUNT(*) AS n FROM licenses WHERE active=1"),
                    'gross_cents': scalar('SELECT COALESCE(SUM(o.amount_cents),0) AS n FROM orders o JOIN licenses l ON l.order_id=o.id WHERE l.active=1'),
                    'orders': [dict(r) for r in db.execute('SELECT status,COUNT(*) AS count FROM orders GROUP BY status').fetchall()],
                    'webhooks_pending': scalar("SELECT COUNT(*) AS n FROM webhook_events WHERE state='received'"),
                    'webhooks_retrying': scalar("SELECT COUNT(*) AS n FROM webhook_events WHERE state='received' AND attempts>0")})
        return result


def install_analytics(app, analytics, config, store):
    @app.get('/admin', include_in_schema=False)
    def admin_page():
        return FileResponse(STATIC / 'admin.html', headers={'X-Robots-Tag': 'noindex, nofollow'})

    @app.post('/api/analytics/event', status_code=204)
    def event(visit: Visit, request: Request):
        if request.headers.get('DNT') != '1' and request.headers.get('Sec-GPC') != '1':
            analytics.collect(visit)

    @app.post('/api/admin/request-code')
    def request_code(request: Request):
        return {'challenge': analytics.challenge(request.cookies.get(COOKIE))}

    @app.post('/api/admin/verify')
    def verify_code(data: AdminCode, request: Request):
        # A fresh session prevents privilege elevation of an existing bearer.
        session = analytics.auth.create_session(request.state.user['id'])
        try:
            analytics.verify(request.cookies.get(COOKIE), data, session['token'])
        except Exception:
            analytics.auth.revoke_session(session['token'])
            raise
        analytics.auth.revoke_session(request.cookies.get(COOKIE))
        response = JSONResponse({'csrf': session['csrf']})
        response.set_cookie(COOKIE, session['token'], max_age=int(analytics.auth.session_ttl_seconds),
                            httponly=True, secure=config.secure_cookie, samesite='strict')
        return response

    @app.post('/api/admin/logout', status_code=204)
    def logout(request: Request):
        with analytics.commerce.transaction() as db:
            db.execute('DELETE FROM admin_sessions WHERE session_hash=?',
                       (analytics.session_hash(request.cookies.get(COOKIE)),))

    @app.get('/api/admin/metrics')
    def metrics(request: Request, days: Literal['1', '7', '30', '90'] = '7'):
        analytics.require_admin(request.cookies.get(COOKIE))
        data = analytics.snapshot(int(days))
        with store.lock:
            states = [store.read(pid)['render']['status'] for pid in store.active]
        data['queue'] = {'running': states.count('rendering'), 'waiting': states.count('queued'), 'capacity': 4}
        return data
