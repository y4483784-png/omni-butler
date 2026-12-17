import random
import sqlite3
import tempfile
import threading
from pathlib import Path

import pytest
from sqlalchemy import Column, Integer, String, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool

from app.agents.harness.audit import _audit_dir, write_audit
from app.core.config import settings
from app.core.db import (
    _make_engine,
    begin_immediate,
    checkpoint_wal,
    engine,
    init_db,
    run_with_sqlite_retry,
    sqlite_file_url,
)
from app.models.models import (
    DesktopWorkItem,
    ScheduleConfirmClaim,
    Session as ChatSession,
    TaskRun,
    User,
)
from app.services.call_owner import insert_effect
from app.services.delivery_bind import _root
from app.services.desktop_work import lock_task_work
from app.services.loop_round import Hold, _lock_holder
from app.services.memory import create_memory
from app.services.resume import publish_event
from app.services.schedule_confirm import lock_open_claims
from app.services.task_run import _insert_running

ProbeBase = declarative_base()


class Probe(ProbeBase):
    __tablename__ = "probe_rows"
    id = Column(Integer, primary_key=True)
    name = Column(String)


def _file_engine(path: Path):
    return _make_engine(sqlite_file_url(path))


def _pragma(conn, name: str):
    return conn.exec_driver_sql(f"PRAGMA {name}").scalar()


def test_file_sqlite_pool_and_pragmas(tmp_path):
    file_engine = _file_engine(tmp_path / "file.db")
    memory_engine = _make_engine("sqlite:///:memory:")
    try:
        assert isinstance(file_engine.pool, NullPool)
        assert not isinstance(memory_engine.pool, NullPool)
        with file_engine.connect() as conn:
            assert _pragma(conn, "journal_mode") == "wal"
            assert _pragma(conn, "busy_timeout") == 15000
            assert _pragma(conn, "journal_size_limit") == 67108864
            assert _pragma(conn, "synchronous") == 1
            assert _pragma(conn, "foreign_keys") == 0
    finally:
        file_engine.dispose()
        memory_engine.dispose()


def test_init_db_adds_messages_reasoning(tmp_path, monkeypatch):
    import app.core.db as dbmod

    path = tmp_path / "legacy.db"
    raw = sqlite3.connect(path)
    raw.execute(
        "CREATE TABLE messages ("
        "id INTEGER PRIMARY KEY, session_id INTEGER, role TEXT, content TEXT)"
    )
    raw.commit()
    raw.close()
    url = sqlite_file_url(path)
    previous_engine = dbmod.engine
    previous_ddl = dbmod.ddl_engine
    previous_url = settings.database_url
    swapped = _make_engine(url)
    try:
        dbmod.engine = swapped
        dbmod.ddl_engine = swapped
        settings.database_url = url
        init_db()
        with swapped.connect() as conn:
            names = {row[1] for row in conn.execute(text("PRAGMA table_info(messages)"))}
        assert "reasoning" in names
    finally:
        settings.database_url = previous_url
        dbmod.engine = previous_engine
        dbmod.ddl_engine = previous_ddl
        swapped.dispose()


def test_begin_immediate_savepoint_and_second_transaction(tmp_path):
    file_engine = _file_engine(tmp_path / "savepoint.db")
    ProbeBase.metadata.create_all(file_engine)
    db = sessionmaker(bind=file_engine, autoflush=False, autocommit=False)()
    try:
        begin_immediate(db)
        db.add(Probe(name="outer"))
        db.flush()
        nested = db.begin_nested()
        db.add(Probe(name="inner"))
        db.flush()
        nested.rollback()
        assert db.info.get("sqlite_immediate") is True
        db.commit()
        assert "sqlite_immediate" not in db.info
        begin_immediate(db)
        db.add(Probe(name="second"))
        db.commit()
        assert "sqlite_immediate" not in db.info
        names = {row.name for row in db.query(Probe).all()}
        assert names == {"outer", "second"}
    finally:
        db.close()
        file_engine.dispose()


def test_begin_immediate_rejects_open_non_immediate_transaction(tmp_path):
    file_engine = _file_engine(tmp_path / "open.db")
    ProbeBase.metadata.create_all(file_engine)
    factory = sessionmaker(bind=file_engine, autoflush=False, autocommit=False)
    begun = factory()
    try:
        connection = begun.connection()
        connection.exec_driver_sql("BEGIN")
        connection.exec_driver_sql("SELECT 1")
        with pytest.raises(RuntimeError, match="non-IMMEDIATE SQLite transaction is already open"):
            begin_immediate(begun)
    finally:
        begun.rollback()
        begun.close()
    flushed = factory()
    try:
        flushed.add(Probe(name="kept"))
        flushed.flush()
        with pytest.raises(RuntimeError, match="non-IMMEDIATE SQLite transaction is already open"):
            begin_immediate(flushed)
        assert flushed.query(Probe).filter(Probe.name == "kept").one().name == "kept"
    finally:
        flushed.rollback()
        flushed.close()
        file_engine.dispose()


def test_run_with_sqlite_retry_backoff(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("app.core.db.time.sleep", lambda delay: sleeps.append(delay))
    monkeypatch.setattr("app.core.db.random.uniform", lambda _low, _high: 1.0)

    calls = {"n": 0}

    def succeed_on_third():
        calls["n"] += 1
        if calls["n"] < 3:
            raise OperationalError("SELECT 1", {}, Exception("database is locked"))
        return "ok"

    session = _RollbackCounter()
    assert run_with_sqlite_retry(succeed_on_third, session=session) == "ok"
    assert session.rollbacks == 2
    assert sleeps == [0.020, 0.050]
    sleeps.clear()

    def always_locked():
        raise OperationalError("UPDATE t", {}, Exception("Database is Busy"))

    session = _RollbackCounter()
    with pytest.raises(OperationalError):
        run_with_sqlite_retry(always_locked, session=session)
    assert session.rollbacks == 3
    assert len(sleeps) == 3
    assert 0.010 <= sleeps[0] <= 0.020
    assert 0.025 <= sleeps[1] <= 0.050
    assert 0.060 <= sleeps[2] <= 0.120

    def other():
        raise OperationalError("SELECT 1", {}, Exception("no such table: missing"))

    with pytest.raises(OperationalError, match="no such table"):
        run_with_sqlite_retry(other, session=_RollbackCounter())


class _RollbackCounter:
    def __init__(self) -> None:
        self.rollbacks = 0

    def rollback(self) -> None:
        self.rollbacks += 1


def test_retry_sleeps_are_jittered_below_the_base(monkeypatch):
    monkeypatch.setattr(random, "uniform", random.uniform)
    sleeps: list[float] = []
    monkeypatch.setattr("app.core.db.time.sleep", lambda delay: sleeps.append(delay))

    def always_locked():
        raise OperationalError("UPDATE t", {}, Exception("database is locked"))

    with pytest.raises(OperationalError):
        run_with_sqlite_retry(always_locked)
    assert len(sleeps) == 3
    assert 0.010 <= sleeps[0] <= 0.020
    assert 0.025 <= sleeps[1] <= 0.050
    assert 0.060 <= sleeps[2] <= 0.120


def test_checkpoint_wal_returns_under_a_read_lock():
    database = settings.database_url.split("sqlite:///", 1)[-1]
    raw = sqlite3.connect(database, timeout=0)
    raw.execute("BEGIN")
    raw.execute("SELECT 1")
    box: dict = {}

    def _run() -> None:
        try:
            checkpoint_wal(closing=True)
            box["ok"] = True
        except Exception as exc:
            box["exc"] = exc

    worker = threading.Thread(target=_run)
    worker.start()
    worker.join(5)
    try:
        assert not worker.is_alive()
        assert box.get("exc") is None
        assert box.get("ok") is True
        with engine.connect() as conn:
            assert _pragma(conn, "busy_timeout") == 15000
        checkpoint_wal()
    finally:
        raw.close()


def test_chinese_and_space_paths(tmp_path, monkeypatch):
    path = tmp_path / "中文 目录" / "butler.db"
    path.parent.mkdir(parents=True)
    file_engine = _file_engine(path)
    ProbeBase.metadata.create_all(file_engine)
    db = sessionmaker(bind=file_engine, autoflush=False, autocommit=False)()
    try:
        with file_engine.connect() as conn:
            assert _pragma(conn, "journal_mode") == "wal"
        begin_immediate(db)
        db.add(Probe(name="路径"))
        db.commit()
        assert db.query(Probe).one().name == "路径"
    finally:
        db.close()
        file_engine.dispose()

    data = tmp_path / "中文 数据"
    monkeypatch.delenv("OMNI_AUDIT_DIR", raising=False)
    monkeypatch.setenv("OMNI_DATA_DIR", str(data))
    directory = _audit_dir()
    write_audit({"tool": "probe", "decision": "allow", "ok": True, "args": {}})
    written = list(directory.glob("*.jsonl"))
    assert written
    assert written[0].is_file()
    assert "中文" in str(directory)
    assert " " in str(directory)


def test_eight_threads_two_hundred_writes(tmp_path):
    file_engine = _file_engine(tmp_path / "stress.db")
    from app.models.models import Base

    Base.metadata.create_all(file_engine)
    factory = sessionmaker(bind=file_engine, autoflush=False, autocommit=False)
    seed = factory()
    try:
        seed.add(User(id=1, external_id="writer", name="writer"))
        seed.add(ChatSession(id=1, user_id=1, title="chat"))
        seed.add(
            TaskRun(
                id=1,
                user_id=1,
                session_id=1,
                generation=1,
                status="running",
                allowed_tools="[]",
                kind="job",
                goal="",
                exec_token="held",
                exec_epoch=1,
                intent_version=1,
            )
        )
        seed.add(
            ScheduleConfirmClaim(
                token="claim-1",
                user_id=1,
                session_id=1,
                status="open",
                action="calendar.create",
                fingerprint="fp",
                scope="scope",
                generation_ids="[1]",
            )
        )
        seed.add(
            DesktopWorkItem(
                request_id="work-1",
                user_id=1,
                task_run_id=1,
                tool_call_pk=1,
                tool_call_id="call-1",
                action="read_file",
                payload_json="{}",
                status="queued",
            )
        )
        seed.commit()
        publish_event(seed, user_id=1, session_id=1, kind="notice", body="seed")
        seed.commit()
    finally:
        seed.close()

    hold = Hold(user_id=1, generation=1, exec_token="held", exec_epoch=1, intent_version=1)
    errors: list[BaseException] = []
    errors_lock = threading.Lock()
    per_thread = 25

    def _work(thread_id: int) -> None:
        for index in range(per_thread):
            db = factory()
            try:
                kind = (thread_id + index) % 6
                if kind == 0:
                    _insert_running(
                        db,
                        user_id=1,
                        session_id=1,
                        stop_others=False,
                    )
                    db.commit()
                elif kind == 1:
                    publish_event(
                        db,
                        user_id=1,
                        session_id=1,
                        kind="notice",
                        body=f"{thread_id}-{index}",
                    )
                    db.commit()
                elif kind == 2:
                    lock_open_claims(db, 1, [("calendar.create", "fp")])
                    db.commit()
                elif kind == 3:
                    lock_task_work(db, 1)
                    job = _lock_holder(db, hold)
                    if job is not None:
                        job.goal = f"{thread_id}-{index}"
                    db.commit()
                elif kind == 4:
                    create_memory(
                        db,
                        1,
                        kind="preference",
                        key="style",
                        content=f"thread {thread_id} row {index}",
                    )
                else:
                    begin_immediate(db)
                    insert_effect(
                        db,
                        tool_call_pk=1,
                        owner_token=f"{thread_id}-{index}",
                        attempt=index,
                        body="saved",
                    )
                    nested = db.begin_nested()
                    nested.rollback()
                    db.commit()
                assert "sqlite_immediate" not in db.info
            except Exception as exc:
                with errors_lock:
                    errors.append(exc)
                db.rollback()
            finally:
                db.close()

    threads = [threading.Thread(target=_work, args=(item,)) for item in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    file_engine.dispose()
    locked = [exc for exc in errors if "database is locked" in str(exc).lower() or "database is busy" in str(exc).lower()]
    assert locked == []
    assert errors == []


def test_delivery_root_fallback(tmp_path, monkeypatch):
    monkeypatch.delenv("OMNI_DELIVERY_DIR", raising=False)
    monkeypatch.delenv("OMNI_DATA_DIR", raising=False)
    monkeypatch.setattr(settings, "omni_delivery_dir", "")
    monkeypatch.setattr(settings, "omni_data_dir", "")
    assert _root() == Path(tempfile.gettempdir()) / "omni-deliveries"
    data = tmp_path / "data-root"
    monkeypatch.setenv("OMNI_DATA_DIR", str(data))
    assert _root() == data / "deliveries"
    custom = tmp_path / "custom deliveries"
    monkeypatch.setenv("OMNI_DELIVERY_DIR", str(custom))
    assert _root() == custom


def test_begin_immediate_is_postgres_noop():
    class _Dialect:
        name = "postgresql"

    class _Bind:
        dialect = _Dialect()

    class _Session:
        def __init__(self) -> None:
            self.info = {}
            self.connected = False

        def get_bind(self):
            return _Bind()

        def connection(self):
            self.connected = True
            raise AssertionError("postgres begin_immediate checked out a connection")

    session = _Session()
    begin_immediate(session)
    assert "sqlite_immediate" not in session.info
    assert session.connected is False


def test_begin_immediate_drops_the_restore_listener(tmp_path):
    file_engine = _file_engine(tmp_path / "listener.db")
    ProbeBase.metadata.create_all(file_engine)
    db = sessionmaker(bind=file_engine, autoflush=False, autocommit=False)()
    try:
        before = len(db.dispatch.after_transaction_end.listeners)
        for name in ("one", "two", "three"):
            begin_immediate(db)
            db.add(Probe(name=name))
            db.commit()
            assert "sqlite_immediate" not in db.info
        assert len(db.dispatch.after_transaction_end.listeners) == before
    finally:
        db.close()
        file_engine.dispose()
