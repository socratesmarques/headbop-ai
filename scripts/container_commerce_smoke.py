"""Production-mode Docker smoke with disposable PostgreSQL + verified TLS.

No Supabase/Cakto account is contacted. Tests use local generated credentials and
clean up only their own containers/network. Requires Docker, openssl and httpx.
"""

import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="headbop-ai:commercial")
    parser.add_argument("--docker-host", default="unix:///var/run/docker.sock")
    args = parser.parse_args()
    docker = ["docker", "--host=" + args.docker_host]
    tag = "headbop-check-" + uuid4().hex[:8]
    db_name, app_name = tag + "-db", tag + "-app"
    env = {
        key: value
        for key, value in os.environ.items()
        if key
        not in {
            "DOCKER_HOST",
            "DOCKER_CONTEXT",
            "DOCKER_TLS",
            "DOCKER_TLS_VERIFY",
            "DOCKER_CERT_PATH",
        }
    }

    password = secrets.token_hex(24)

    def run(command, data=None, timeout=90):
        result = subprocess.run(
            command, input=data, text=True, capture_output=True, env=env, timeout=timeout
        )
        if result.returncode:
            # Only operation type, not potentially credential-bearing argv/output.
            raise RuntimeError("Container validation command failed: " + command[0] + "\n" + result.stderr[-2000:].replace(password, "[redacted]"))
        return result.stdout.strip()

    with tempfile.TemporaryDirectory(prefix=tag, dir=ROOT.parent) as temporary:
        directory = Path(temporary)
        directory.chmod(0o755)
        cert, key = directory / "server.crt", directory / "server.key"
        run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=headbop-db",
                "-addext",
                "subjectAltName=DNS:headbop-db",
                "-keyout",
                str(key),
                "-out",
                str(cert),
            ]
        )
        cert.chmod(0o644)
        db_env = directory / "db.env"
        db_env.write_text("POSTGRES_PASSWORD=" + password + "\n")
        db_env.chmod(0o600)
        run([*docker, "network", "create", tag])
        try:
            run(
                [
                    *docker,
                    "run",
                    "-d",
                    "--name",
                    db_name,
                    "--network",
                    tag,
                    "--network-alias",
                    "headbop-db",
                    "--env-file",
                    str(db_env),
                    "--mount",
                    f"type=bind,src={directory},dst=/certs,readonly",
                    "postgres:17-alpine",
                    "sh",
                    "-c",
                    "cp /certs/server.key /tmp/server.key && chown postgres:postgres /tmp/server.key && chmod 600 /tmp/server.key && exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=/certs/server.crt -c ssl_key_file=/tmp/server.key",
                ]
            )
            # The image starts a temporary socket-only server during initdb.
            # Wait for TCP so migration cannot race that server shutting down.
            for _ in range(120):
                result = subprocess.run(
                    [*docker, "exec", db_name, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                    capture_output=True,
                    env=env,
                )
                if result.returncode == 0:
                    break
                time.sleep(0.5)
            if result.returncode != 0:
                raise RuntimeError("PostgreSQL did not finish initialization")
            print("Database ready over TCP", flush=True)
            migration = "\n".join(path.read_text() for path in sorted((ROOT / "supabase/migrations").glob("*.sql")))
            run(
                [*docker, "exec", "-i", db_name, "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1"],
                migration + f"\nALTER ROLE headbop_server PASSWORD '{password}';",
            )
            app_env = directory / "app.env"
            app_env.write_text(
                "\n".join(
                    [
                        "HEADBOP_ENV=production",
                        "RENDER_EXTERNAL_URL=https://headbop.example",
                        "PORT=3107",
                        "HEADBOP_PRIVACY_KEY=" + secrets.token_hex(32),
                        "CAKTO_ENABLED=0",
                        f"SUPABASE_DB_URL=postgresql://headbop_server:{password}@headbop-db:5432/postgres?sslmode=verify-full&sslrootcert=/certs/server.crt",
                    ]
                )
                + "\n"
            )
            app_env.chmod(0o600)
            run(
                [
                    *docker,
                    "run",
                    "-d",
                    "--name",
                    app_name,
                    "--network",
                    tag,
                    "--env-file",
                    str(app_env),
                    "--mount",
                    f"type=bind,src={cert},dst=/certs/server.crt,readonly",
                    "-p",
                    "127.0.0.1::3107",
                    args.image,
                ]
            )
            mapping = run([*docker, "port", app_name, "3107/tcp"])
            base = "http://" + mapping
            for _ in range(80):
                try:
                    if httpx.get(base + "/api/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.5)
            assert httpx.get(base + "/api/health").json() == {"status": "ok", "ffmpeg": True}
            headers = {"Host": "headbop.example", "Origin": "https://headbop.example"}
            response = httpx.post(base + "/api/auth/guest", headers=headers)
            assert response.status_code == 200, response.status_code
            assert "Secure" in response.headers["set-cookie"]
            session = response.json()
            token = response.cookies.get("headbop_session")
            headers.update({"Cookie": "headbop_session=" + token, "X-CSRF-Token": session["csrf"]})
            user_id = session["user"]["id"]
            # Seed one completed reservation via the same server-only transactional API.
            # This is a test process, not an HTTP backdoor, and touches only the local DB.
            code = """import json
from pathlib import Path
from headbop.database import auth_store
from headbop.commerce import Commerce,CommerceConfig
store=auth_store(Path('/tmp/unused'));store.open()
service=Commerce(store,CommerceConfig.from_env('production'))
job,_=service.reserve(USER,'local-test-project','local-test-peer',600)
service.finish(job,True)
print(json.dumps(service.access(USER)))
""".replace("USER", repr(user_id))
            assert (
                json.loads(run([*docker, "exec", "-i", app_name, "python", "-"], code))["remaining"]
                == 1
            )
            run([*docker, "restart", app_name])
            # Docker can reassign an ephemeral published port on restart.
            base = "http://" + run([*docker, "port", app_name, "3107/tcp"])
            state = None
            for _ in range(80):
                try:
                    state = httpx.get(base + "/api/access", headers=headers)
                    if state.status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.5)
            if state is None or state.status_code != 200:
                diagnostic = subprocess.run([*docker, "logs", app_name], text=True, capture_output=True, env=env)
                logs = diagnostic.stdout + diagnostic.stderr
                raise AssertionError("App did not recover after restart: " + logs[-2000:].replace(password, "[redacted]"))
            assert state.json()["remaining"] == 1
            assert httpx.post(base + "/api/checkout", headers=headers, json={}).status_code == 503
            assert run([*docker, "exec", app_name, "id", "-u"]) == "10001"
            run([*docker, "exec", app_name, "python", "-m", "pip", "check"])
            print(
                "PASS: production Docker, PORT=3107, Render origin, Postgres TLS verify-full, secure cookie, usage/session persistence after container restart, checkout disabled, non-root, pip check"
            )
        finally:
            for name in (app_name, db_name):
                subprocess.run([*docker, "rm", "-fv", name], capture_output=True, env=env)
            subprocess.run([*docker, "network", "rm", tag], capture_output=True, env=env)


if __name__ == "__main__":
    main()
