"""Desktop switches stay off the VM path until a process asks for them."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.frontend_static import mount_frontend, resolve_inside
from app.core.secrets_check import insecure_secret_findings

ROOT = Path(__file__).resolve().parents[1]


def test_cors_and_secrets_follow_the_desktop_switches(monkeypatch):
    from app.main import _cors_origins

    monkeypatch.setattr(settings, "desktop_local_mode", True)
    monkeypatch.setattr(settings, "omni_port", 8765)
    assert _cors_origins() == ["http://127.0.0.1:8765"]
    monkeypatch.setattr(settings, "omni_port", 0)
    assert _cors_origins() == [item.strip() for item in settings.cors_origins.split(",") if item.strip()]

    monkeypatch.setattr(settings, "secret_key", "desktop-secret")
    monkeypatch.setattr(settings, "s3_access_key", "minioadmin")
    monkeypatch.setattr(settings, "s3_secret_key", "minioadmin")
    monkeypatch.setattr(settings, "storage_backend", "local")
    assert "MinIO minioadmin" not in insecure_secret_findings()
    monkeypatch.setattr(settings, "storage_backend", "s3")
    assert "MinIO minioadmin" in insecure_secret_findings()


def test_disabled_kb_and_sandbox_stay_out_of_the_model_and_the_api(monkeypatch, plain_client):
    from app.agents.tools.kb import execute_kb
    from app.agents.tools.registry import model_rows
    from app.agents.tools.sandbox_tool import execute_sandbox

    monkeypatch.setattr(settings, "kb_enabled", False)
    monkeypatch.setattr(settings, "sandbox_enabled", False)
    names = [row.name for row in model_rows("allow")]
    assert "kb" not in names
    assert "sandbox" not in names
    assert execute_kb(None, {}).ok is False
    called = {"n": 0}

    def _boom(*_args, **_kwargs):
        called["n"] += 1
        raise AssertionError("sandbox ran")

    monkeypatch.setattr("app.agents.tools.sandbox_tool.run_analysis", _boom)
    assert execute_sandbox(None, {}).ok is False
    assert called["n"] == 0
    listed = plain_client.get("/api/kb/documents")
    assert listed.status_code == 503
    assert "知识库" in listed.json()["detail"]
    flags = plain_client.get("/api/capabilities")
    assert flags.status_code == 200
    body = flags.json()
    assert body["kb_enabled"] is False
    assert body["sandbox_enabled"] is False
    assert body["storage_backend"] == settings.storage_backend


def test_static_host_rejects_traversal_and_sets_cache_headers(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("desktop", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    assert resolve_inside(dist, "../etc/passwd") is None
    assert resolve_inside(dist, "C:/Windows/system.ini") is None
    assert resolve_inside(dist, "assets/app.js") == (dist / "assets" / "app.js").resolve()

    app = FastAPI()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    mount_frontend(app, dist)
    client = TestClient(app)
    asset = client.get("/assets/app.js")
    assert asset.status_code == 200
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert asset.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in asset.headers["content-security-policy"]
    page = client.get("/chat/1")
    assert page.status_code == 200
    assert page.text == "desktop"
    assert page.headers["cache-control"] == "no-cache"
    assert client.get("/health").json()["status"] == "ok"
    missing_api = client.get("/api/does-not-exist")
    assert missing_api.status_code == 404
    assert missing_api.headers["content-type"].startswith("application/json")
    assert missing_api.json()["detail"]
    assert "desktop" not in missing_api.text
    missing_api_root = client.get("/api")
    assert missing_api_root.status_code == 404
    assert missing_api_root.headers["content-type"].startswith("application/json")
    assert resolve_inside(dist, "assets/../../index.html") is None


def test_busy_ignores_passive_session_events(plain_client, monkeypatch):
    import anyio

    from app.api import capabilities
    from app.core.auth import get_current_user
    from app.core.chat_activity import active_chat_streams, reset_chat_turns
    from app.core.db import SessionLocal
    from app.main import app
    from app.models.models import Session as ChatSession
    from app.models.models import User
    from app.tasks.inproc_runner import reset_update_hold

    reset_chat_turns()
    created = plain_client.post("/api/sessions")
    assert created.status_code == 200
    session_id = created.json()["id"]
    db = SessionLocal()
    try:
        owner = db.get(User, db.get(ChatSession, session_id).user_id)
    finally:
        db.close()
    app.dependency_overrides[get_current_user] = lambda: owner
    status: dict[str, int] = {}
    seen = {"n": 0}

    async def receive():
        seen["n"] += 1
        if seen["n"] == 1:
            return {"type": "http.request", "body": b"", "more_body": False}
        await anyio.sleep(0.05)
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.start":
            status["code"] = message["status"]

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": f"/api/sessions/{session_id}/events",
        "raw_path": f"/api/sessions/{session_id}/events".encode(),
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 123),
        "server": ("test", 80),
    }
    try:
        anyio.run(app, scope, receive, send)
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    assert status.get("code") == 200
    assert active_chat_streams() == 0
    busy = plain_client.get("/api/desktop/runtime/busy")
    assert busy.status_code == 200
    body = busy.json()
    assert body["hard"]["chat_streams"] == 0
    assert body["wait_ceiling_ms"] == 30 * 60 * 1000
    assert "events" not in body["hard"]

    monkeypatch.setattr(capabilities, "hard_blocked", lambda _db: False)
    reset_update_hold()
    granted = plain_client.post("/api/desktop/runtime/hold-for-update")
    assert granted.status_code == 200
    token = granted.json()["hold_token"]
    again = plain_client.post("/api/desktop/runtime/hold-for-update")
    assert again.status_code == 409
    wrong = plain_client.post("/api/desktop/runtime/release-update-hold", json={"hold_token": "nope"})
    assert wrong.status_code == 404
    released = plain_client.post("/api/desktop/runtime/release-update-hold", json={"hold_token": token})
    assert released.status_code == 200
    reset_update_hold()
    monkeypatch.setattr(capabilities, "hard_blocked", lambda _db: True)
    blocked = plain_client.post("/api/desktop/runtime/hold-for-update")
    assert blocked.status_code == 409


def test_local_factory_does_not_need_s3(tmp_path, monkeypatch):
    from app.storage import factory

    previous = factory._store
    factory._store = None
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "local_blob_dir", str(tmp_path))
    try:
        store = factory.get_blob_store()
        key = store.put("task-image/1/2/3", b"z")
        path = store.materialize(key)
        assert stat.S_IMODE(path.stat().st_mode) & 0o222 == 0
        store.release_materialized(path, key)
        assert path.is_file()
    finally:
        factory._store = previous


def test_desktop_process_boots_without_celery(tmp_path):
    db = tmp_path / "boot.db"
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("desktop", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    delivery = tmp_path / "deliveries"
    script = textwrap.dedent(
        """
        import os
        import sys

        os.environ.pop("PYTEST_CURRENT_TEST", None)
        db, dist, delivery = sys.argv[1:]
        os.environ["DATABASE_URL"] = "sqlite:///" + db
        os.environ["STORAGE_BACKEND"] = "local"
        os.environ["LOCAL_BLOB_DIR"] = delivery + "/blobs"
        os.environ["TASK_RUNNER_MODE"] = "inprocess"
        os.environ["KB_ENABLED"] = "false"
        os.environ["SANDBOX_ENABLED"] = "false"
        os.environ["DOCKER_SANDBOX_ENABLED"] = "false"
        os.environ["REDIS_ENABLED"] = "false"
        os.environ["RAG_HYBRID_ENABLED"] = "false"
        os.environ["VISION_OCR_ENABLED"] = "false"
        os.environ["RAG_RERANK_ENABLED"] = "false"
        os.environ["SECRET_KEY"] = "desktop-boot-secret"
        os.environ["ADMIN_USERNAME"] = "admin"
        os.environ["ADMIN_PASSWORD"] = "desktop-admin"
        os.environ["FRONTEND_DIST_DIR"] = dist
        os.environ["DESKTOP_LOCAL_MODE"] = "1"
        os.environ["OMNI_PORT"] = "8765"
        os.environ["OMNI_DELIVERY_DIR"] = delivery
        os.environ["OMNI_DATA_DIR"] = delivery

        order = []
        from app.core.db import SessionLocal, init_db
        from app.models.models import TaskDelivery
        import app.services.delivery_bind as delivery_bind
        import app.tasks.inproc_runner as runner

        init_db()
        seeded = SessionLocal()
        seeded.add(
            TaskDelivery(
                delivery_id="crashed",
                worker_incarnation="previous-parent",
                celery_request_id="inproc-crashed",
                child_pid=1,
            )
        )
        seeded.commit()
        seeded.close()

        real_publish = delivery_bind.publish_incarnation
        real_reconcile = delivery_bind.reconcile_stale_deliveries
        real_start = runner.start_runner

        def publish():
            order.append("publish")
            value = real_publish()
            db = SessionLocal()
            db.add(
                TaskDelivery(
                    delivery_id="live",
                    worker_incarnation=value,
                    celery_request_id="inproc-live",
                    child_pid=os.getpid(),
                )
            )
            db.commit()
            db.close()
            return value

        def reconcile(db, current):
            order.append("reconcile")
            return real_reconcile(db, current)

        def start():
            order.append("start")
            return real_start()

        delivery_bind.publish_incarnation = publish
        delivery_bind.reconcile_stale_deliveries = reconcile
        runner.start_runner = start

        from fastapi.testclient import TestClient
        from app.main import app

        assert "celery" not in sys.modules
        with TestClient(app) as client:
            order.append("http")
            assert client.get("/health").status_code == 200
            ready = client.get("/health/ready")
            assert ready.status_code == 200, ready.text
            assert ready.json()["checks"]["postgres"] == "ok"
            assert ready.json()["checks"]["redis"] == "disabled"
            assert "celery" not in sys.modules
            asset = client.get("/assets/app.js")
            assert asset.status_code == 200
            assert asset.headers["cache-control"].startswith("public, max-age=31536000")
            page = client.get("/")
            assert page.text == "desktop"
            assert page.headers["cache-control"] == "no-cache"
            allowed = client.get("/health", headers={"Origin": "http://127.0.0.1:8765"})
            assert allowed.headers["access-control-allow-origin"] == "http://127.0.0.1:8765"
            blocked = client.get("/health", headers={"Origin": "http://evil.example"})
            assert blocked.headers.get("access-control-allow-origin") != "http://evil.example"
        assert order[:4] == ["publish", "reconcile", "start", "http"]
        checked = SessionLocal()
        crashed = checked.get(TaskDelivery, "crashed")
        live = checked.get(TaskDelivery, "live")
        assert crashed.exited_at is not None
        assert crashed.exitcode == "startup_reconcile:incarnation_changed"
        assert live.exited_at is None
        checked.close()
        import app.tasks.job_body
        assert "celery" not in sys.modules
        print("boot-ok")
        """
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT), env.get("PYTHONPATH", ""), "/tmp/omni-py"]
    )
    env.pop("PYTEST_CURRENT_TEST", None)
    completed = subprocess.run(
        [sys.executable, "-c", script, str(db), str(dist), str(delivery)],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "boot-ok" in completed.stdout
