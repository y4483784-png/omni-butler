from __future__ import annotations

import base64
import json
import re
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.agents.harness.constitution import load_constitution
from app.core.config import settings
from app.core.llm import Role, resolve
from app.agents.harness.execution import execution_denial
from app.agents.harness.types import ToolResult
from app.core.db import SessionLocal, set_rls_context
from app.core.generation_stop import current_key
from app.models.models import CalendarEvent, Message, Session as ChatSession, TaskRun, TaskStep, ToolCall, User
from app.services.loop_round import WEB_DENIAL, ModelTurn, ToolCallSpec, job_tools
from app.services.task_images import LoadedImages
from app.tasks.job import set_executor

PNG = b"\x89PNG\r\n\x1a\nrest"


@pytest.fixture(autouse=True)
def _no_executor():
    set_executor(None)
    yield
    set_executor(None)


def _deliver(user_id, session_id, goal, web="allow", message_id=None):
    from app.services.resume import enqueue_job

    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        enqueue_job(
            db,
            user_id=user_id,
            session_id=session_id,
            goal=goal,
            web=web,
            message_id=message_id,
        )
    finally:
        db.close()


def _dispatch(user_id, session_id, *, expire=False):
    from app.services.resume import dispatch_task

    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        job = (
            db.query(TaskRun)
            .filter(TaskRun.user_id == user_id, TaskRun.session_id == session_id, TaskRun.kind == "job")
            .order_by(TaskRun.generation.desc())
            .first()
        )
        assert job is not None
        if expire:
            job.hold_until = datetime(2000, 1, 1)
            job.dispatch_until = datetime(2000, 1, 1)
            db.commit()
        dispatch_task(db, int(job.id))
    finally:
        db.close()


def _user() -> int:
    db = SessionLocal()
    try:
        external_id = f"loop-job-{uuid4().hex}"
        user = User(external_id=external_id, name=external_id, is_active=1, password_hash="")
        db.add(user)
        db.commit()
        db.refresh(user)
        return int(user.id)
    finally:
        db.close()


def _session(user_id: int) -> int:
    db = SessionLocal()
    try:
        row = ChatSession(user_id=user_id, title="loop job")
        db.add(row)
        db.commit()
        db.refresh(row)
        return int(row.id)
    finally:
        db.close()


def _pair() -> tuple[int, int]:
    user_id = _user()
    return user_id, _session(user_id)


def _admin_id() -> int:
    db = SessionLocal()
    try:
        return int(db.query(User).filter(User.external_id == "admin").one().id)
    finally:
        db.close()


def _job(session_id: int) -> TaskRun:
    db = SessionLocal()
    try:
        return db.query(TaskRun).filter(TaskRun.session_id == session_id, TaskRun.kind == "job").one()
    finally:
        db.close()


def _calls(task_id: int) -> list[ToolCall]:
    db = SessionLocal()
    try:
        step = (
            db.query(TaskStep)
            .filter(TaskStep.task_run_id == task_id)
            .order_by(TaskStep.seq.asc())
            .first()
        )
        return (
            db.query(ToolCall)
            .filter(ToolCall.task_step_id == step.id)
            .order_by(ToolCall.position.asc())
            .all()
        )
    finally:
        db.close()


def _notes(session_id: int) -> list[str]:
    db = SessionLocal()
    try:
        rows = db.query(Message).filter(Message.session_id == session_id, Message.role == "assistant").all()
        return [row.content for row in rows]
    finally:
        db.close()


def _turn(*specs: ToolCallSpec, content: str = "", finish: str = "tool_calls") -> ModelTurn:
    return ModelTurn(content=content, reasoning="", tool_calls=specs, finish=finish)


def test_two_reads_are_shown_and_the_job_finishes():
    user_id, session_id = _pair()
    seen: list[tuple[list, list]] = []
    invoked: list[str] = []
    answers = [
        _turn(ToolCallSpec("call-a", "kb", "{}"), ToolCallSpec("call-b", "web", "{}")),
        _turn(content="done", finish="stop"),
    ]

    def executor(messages, tools):
        seen.append((messages, tools))
        return answers.pop(0)

    def fake_invoke(name, _ctx, _args):
        invoked.append(name)
        return ToolResult(direct_answer=f"saw {name}")

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _deliver(user_id, session_id, "alpha")
    job = _job(session_id)
    assert job.status == "completed"
    assert job.exec_token is None
    assert job.continuation_due is False
    assert set(invoked) == {"kb", "web"}
    assert invoked.count("kb") == 1
    assert invoked.count("web") == 1
    assert _notes(session_id) == ["已开始：alpha", "saw kb", "saw web", "done"]
    assert current_key() is None
    second_tools = [item["function"]["name"] for item in seen[1][1]]
    assert "kb" in second_tools
    assert seen[1][0][1]["role"] == "assistant"
    assert seen[1][0][2]["role"] == "tool"
    assert seen[1][0][2]["tool_call_id"] == "call-a"


def test_a_provider_failure_leaves_the_hold():
    user_id, session_id = _pair()

    def executor(_messages, _tools):
        raise RuntimeError("down")

    set_executor(executor)
    with pytest.raises(RuntimeError, match="down"):
        _deliver(user_id, session_id, "alpha")
    job = _job(session_id)
    assert job.status == "running"
    assert job.exec_token
    assert _notes(session_id) == ["已开始：alpha"]
    db = SessionLocal()
    try:
        assert db.query(TaskStep).filter(TaskStep.task_run_id == job.id).count() == 0
    finally:
        db.close()


def test_a_crash_after_save_leaves_the_calls_pending():
    user_id, session_id = _pair()
    set_executor(lambda _messages, _tools: _turn(ToolCallSpec("call-a", "kb", "{}")))
    with patch("app.services.loop_round.begin_read", side_effect=SystemExit(7)):
        with pytest.raises(SystemExit):
            _deliver(user_id, session_id, "alpha")
    job = _job(session_id)
    assert job.status == "running"
    assert job.exec_token
    assert [(row.tool_call_id, row.state) for row in _calls(job.id)] == [("call-a", "pending")]


def test_a_calendar_write_waits_for_one_confirm(plain_client: TestClient):
    user_id = _admin_id()
    session_id = _session(user_id)
    title = f"loop-{uuid4().hex}"
    stamp = uuid4().int % 20000
    start = datetime(2031, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=stamp)
    raw = {
        "action": "create",
        "title": title,
        "start_at": start.strftime("%Y-%m-%dT%H:%M:%S"),
        "end_at": (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S"),
    }
    set_executor(lambda _messages, _tools: _turn(ToolCallSpec("call-a", "calendar", json.dumps(raw))))
    with patch("app.services.calendar.create_event", side_effect=AssertionError("created")):
        _deliver(user_id, session_id, "meet")
    job = _job(session_id)
    assert job.status == "waiting_person"
    assert job.exec_token is None
    db = SessionLocal()
    try:
        assert db.query(CalendarEvent).filter(CalendarEvent.title == title).count() == 0
        card = json.loads(
            db.query(Message)
            .filter(Message.session_id == session_id, Message.schedule_card != "")
            .one()
            .schedule_card
        )
    finally:
        db.close()
    body = {
        "title": title,
        "start_at": raw["start_at"],
        "end_at": raw["end_at"],
        "participants": [],
        "location": "",
        "description": "",
        "meet": False,
        "confirm_token": card["confirm_token"],
    }
    try:
        first = plain_client.post("/api/calendar", json=body)
        assert first.status_code == 200, first.text
        second = plain_client.post("/api/calendar", json=body)
        assert second.status_code == 409
        db = SessionLocal()
        try:
            assert db.query(CalendarEvent).filter(CalendarEvent.title == title).count() == 1
            assert _calls(job.id)[0].state == "result"
        finally:
            db.close()
    finally:
        db = SessionLocal()
        try:
            db.query(CalendarEvent).filter(CalendarEvent.title == title).delete()
            db.commit()
        finally:
            db.close()


def test_forbid_omits_search_and_denies_it_again():
    user_id, session_id = _pair()
    seen: list[list[str]] = []
    answers = [
        _turn(ToolCallSpec("call-a", "web", "{}")),
        _turn(content="done", finish="stop"),
    ]

    def executor(_messages, tools):
        seen.append([item["function"]["name"] for item in tools])
        return answers.pop(0)

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", side_effect=AssertionError("invoked")):
        _deliver(user_id, session_id, "look", "forbid")
    assert "web" not in seen[0]
    assert "web_fetch" not in seen[0]
    assert "mail_send" in seen[0]
    row = _calls(_job(session_id).id)[0]
    assert row.state == "rejected"
    assert row.result == WEB_DENIAL
    listed = job_tools(constitution=load_constitution(), web_constraint="allow")
    assert [item["function"]["name"] for item in listed] == [
        "kb",
        "web",
        "web_fetch",
        "calendar",
        "sandbox",
        "mail_send",
        "errand_place",
        "read_file",
        "search_files",
        "write_file",
        "patch",
        "terminal",
        "process_manage",
    ]
    by_name = {item["function"]["name"]: item["function"]["parameters"] for item in listed}
    assert by_name["kb"] == {"type": "object"}
    assert by_name["web"]["required"] == ["query"]
    assert by_name["web"]["properties"]["query"]["minLength"] == 1
    assert by_name["web"]["properties"]["query"]["maxLength"] == 128
    assert by_name["web"]["properties"]["ori_question"]["maxLength"] == 128
    assert "localization" not in by_name["web"]["properties"]
    assert by_name["web_fetch"]["required"] == ["url"]
    assert by_name["web_fetch"]["properties"]["url"]["maxLength"] == 8192
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        task_id = _job(session_id).id
        assert execution_denial(db, user_id=user_id, task_id=None, tool="web", require_task=False) is None
        assert execution_denial(db, user_id=user_id, task_id=None, tool="web", require_task=True) == "缺少任务，未执行。"
        assert execution_denial(db, user_id=user_id, task_id=task_id, tool="web", require_task=True) == WEB_DENIAL
        assert execution_denial(db, user_id=user_id, task_id=task_id, tool="web_fetch", require_task=True) == WEB_DENIAL
        assert _job(session_id).status == "completed"
    finally:
        db.close()


def test_a_stopped_job_does_not_call_the_model():
    user_id, session_id = _pair()
    called = {"model": 0, "tool": 0}

    def executor(_messages, _tools):
        called["model"] += 1
        return _turn(content="no", finish="stop")

    from app.tasks import job as job_mod

    original_commit = job_mod.commit_job_output

    def stop_on_start(*args, **kwargs):
        from app.services import task_run

        result = original_commit(*args, **kwargs)
        task_run.stop(user_id=kwargs["user_id"], generation=kwargs["generation"])
        return result

    set_executor(executor)
    with patch("app.tasks.job.commit_job_output", stop_on_start), patch(
        "app.agents.harness.gateway.invoke",
        side_effect=AssertionError("invoked"),
    ):
        _deliver(user_id, session_id, "alpha")
    assert called == {"model": 0, "tool": 0}
    assert _job(session_id).status == "stopped"


def test_a_stale_intent_does_not_invoke():
    user_id, session_id = _pair()

    def executor(_messages, _tools):
        db = SessionLocal()
        try:
            set_rls_context(db, user_id)
            row = db.query(TaskRun).filter(TaskRun.session_id == session_id, TaskRun.kind == "job").one()
            row.intent_version = 2
            db.commit()
        finally:
            db.close()
        return _turn(ToolCallSpec("call-a", "kb", "{}"))

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", side_effect=AssertionError("invoked")):
        _deliver(user_id, session_id, "alpha")
    job = _job(session_id)
    assert job.status == "running"
    assert job.intent_version == 2
    db = SessionLocal()
    try:
        assert db.query(TaskStep).filter(TaskStep.task_run_id == job.id).count() == 0
    finally:
        db.close()


def test_images_go_to_the_model_without_ocr():
    user_id, session_id = _pair()
    seen: list[list] = []
    url = "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")

    def executor(messages, _tools):
        seen.append(messages)
        return _turn(content="saw it", finish="stop")

    def fake_load(_db, *, user_id, task_run_id, store):
        return LoadedImages("unavailable", ({"type": "image_url", "image_url": {"url": url}},))

    set_executor(executor)
    with patch("app.services.task_images.load_image_blocks", fake_load), patch(
        "app.rag.vision_ocr.ocr_image_bytes",
        side_effect=AssertionError("ocr"),
    ) as ocr:
        _deliver(user_id, session_id, "picture")
    ocr.assert_not_called()
    content = seen[0][0]["content"]
    assert content[0] == {"type": "text", "text": "picture"}
    assert content[1]["type"] == "image_url"
    assert "ocr" not in json.dumps(content)


def test_dispatch_is_not_asked_to_plan():
    user_id, session_id = _pair()
    set_executor(lambda _messages, _tools: _turn(content="done", finish="stop"))
    with patch("app.agents.dispatch.assign_turn") as assigned, patch("app.agents.router.plan_tools") as planned:
        _deliver(user_id, session_id, "alpha")
    assigned.assert_not_called()
    planned.assert_not_called()
    assert _job(session_id).status == "completed"
    assert _job(session_id).dispatch_token is None


def test_a_secret_errand_is_rejected_without_invoke():
    user_id, session_id = _pair()
    raw = {
        "merchant_key": "shop",
        "lines": [{"sku": "tea", "qty": 1, "query": "tea"}],
        "ship_to": {"name": "Ada", "phone": "1", "region": "HZ", "address": "1 Road"},
        "pay_method": "card",
        "amount_cap": 10,
        "password": "hidden",
    }
    answers = [
        _turn(ToolCallSpec("call-a", "errand.place", json.dumps(raw))),
        _turn(content="done", finish="stop"),
    ]
    set_executor(lambda _messages, _tools: answers.pop(0))
    with patch("app.agents.harness.gateway.invoke", side_effect=AssertionError("invoked")):
        _deliver(user_id, session_id, "order")
    row = _calls(_job(session_id).id)[0]
    assert row.state == "rejected"
    assert "hidden" not in row.arguments
    assert "password" not in row.arguments


def _drive_held(user_id: int, session_id: int) -> None:
    from app.tasks.job import _drive

    job = _job(session_id)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        _drive(
            db,
            user_id=user_id,
            task_id=job.id,
            worker=job.exec_token,
            exec_epoch=int(job.exec_epoch or 0),
            intent_version=int(job.intent_version or 1),
        )
    finally:
        db.close()


def test_a_later_drive_runs_a_pending_read_before_the_model():
    user_id, session_id = _pair()
    order: list[str] = []

    def executor(messages, _tools):
        order.append("model")
        if any(item.get("role") == "tool" for item in messages):
            return _turn(content="done", finish="stop")
        return _turn(ToolCallSpec("call-a", "kb", "{}"))

    def fake_invoke(name, _ctx, _args):
        order.append("invoke")
        return ToolResult(direct_answer=f"saw {name}")

    set_executor(executor)
    with patch("app.services.loop_round.begin_read", side_effect=SystemExit(7)):
        with pytest.raises(SystemExit):
            _deliver(user_id, session_id, "alpha")
    assert [(row.tool_call_id, row.state) for row in _calls(_job(session_id).id)] == [("call-a", "pending")]
    order.clear()
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _drive_held(user_id, session_id)
    assert order == ["invoke", "model"]
    assert order.count("invoke") == 1
    assert order.index("invoke") < order.index("model")
    job = _job(session_id)
    assert job.status == "completed"
    row = _calls(job.id)[0]
    assert row.state == "result"
    assert row.result == "saw kb"
    assert row.tool_call_id == "call-a"


def test_a_later_drive_does_not_run_a_running_read_again():
    user_id, session_id = _pair()
    invokes: list[str] = []

    def executor(messages, _tools):
        if any(item.get("role") == "tool" for item in messages):
            return _turn(content="done", finish="stop")
        return _turn(ToolCallSpec("call-a", "kb", "{}"))

    def fake_invoke(name, _ctx, _args):
        invokes.append(name)
        if len(invokes) == 1:
            raise SystemExit(7)
        return ToolResult(direct_answer="again")

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        with pytest.raises(SystemExit):
            _deliver(user_id, session_id, "alpha")
    assert _calls(_job(session_id).id)[0].state == "running"
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _drive_held(user_id, session_id)
    assert invokes == ["kb"]
    assert invokes.count("kb") == 1
    job = _job(session_id)
    assert job.status == "running"
    row = _calls(job.id)[0]
    assert row.state == "running"
    assert row.result is None
    assert row.owner_token


def test_a_later_drive_sends_one_request_from_stored_results():
    user_id, session_id = _pair()
    sent: list[list[dict]] = []

    def executor(messages, _tools):
        sent.append(messages)
        if len(sent) == 1:
            return _turn(ToolCallSpec("call-a", "kb", "{}"), ToolCallSpec("call-b", "web", "{}"))
        return _turn(content="done", finish="stop")

    def fake_invoke(name, _ctx, _args):
        return ToolResult(direct_answer=f"saw {name}")

    from app.tasks import job as job_module

    real_request = job_module._request

    def stop_before_results(db, task, *rest):
        step = (
            db.query(TaskStep)
            .filter(TaskStep.task_run_id == task.id)
            .order_by(TaskStep.seq.desc())
            .first()
        )
        if step is not None and step.phase == "results_ready":
            raise SystemExit(7)
        return real_request(db, task, *rest)

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", fake_invoke), patch.object(job_module, "_request", stop_before_results):
        with pytest.raises(SystemExit):
            _deliver(user_id, session_id, "alpha")
    assert len(sent) == 1
    job = _job(session_id)
    assert job.status == "running"
    with patch("app.agents.harness.gateway.invoke", side_effect=AssertionError("invoked")):
        _drive_held(user_id, session_id)
    assert len(sent) == 2
    results = [item for item in sent[1] if item.get("role") == "tool"]
    assert [(item["tool_call_id"], item["content"]) for item in results] == [
        ("call-a", "saw kb"),
        ("call-b", "saw web"),
    ]
    assert _job(session_id).status == "completed"


def test_a_second_run_while_held_does_not_start_again():
    user_id, session_id = _pair()
    calls: list[str] = []

    def executor(_messages, _tools):
        calls.append("alpha")
        raise SystemExit(3)

    set_executor(executor)
    with pytest.raises(SystemExit):
        _deliver(user_id, session_id, "alpha")
    assert _notes(session_id) == ["已开始：alpha"]
    _dispatch(user_id, session_id)
    assert calls == ["alpha"]
    assert _notes(session_id) == ["已开始：alpha"]
    db = SessionLocal()
    try:
        assert db.query(TaskRun).filter(TaskRun.session_id == session_id, TaskRun.kind == "job").count() == 1
    finally:
        db.close()

    def finish(_messages, _tools):
        calls.append("beta")
        return _turn(content="done", finish="stop")

    set_executor(finish)
    _deliver(user_id, session_id, "beta")
    _dispatch(user_id, session_id, expire=True)
    assert calls == ["alpha", "beta"]
    assert _job(session_id).status == "completed"


def test_a_second_run_job_recovers_a_pending_read():
    user_id, session_id = _pair()
    order: list[str] = []

    def executor(messages, _tools):
        order.append("model")
        if any(item.get("role") == "tool" for item in messages):
            return _turn(content="done", finish="stop")
        return _turn(ToolCallSpec("call-a", "kb", "{}"))

    def fake_invoke(name, _ctx, _args):
        order.append("invoke")
        return ToolResult(direct_answer=f"saw {name}")

    set_executor(executor)
    with patch("app.services.loop_round.begin_read", side_effect=SystemExit(7)):
        with pytest.raises(SystemExit):
            _deliver(user_id, session_id, "alpha")
    assert [(row.tool_call_id, row.state) for row in _calls(_job(session_id).id)] == [("call-a", "pending")]
    assert _notes(session_id) == ["已开始：alpha"]
    order.clear()
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _dispatch(user_id, session_id, expire=True)
    assert order == ["invoke", "model"]
    assert order.count("invoke") == 1
    assert order.index("invoke") < order.index("model")
    assert _notes(session_id).count("已开始：alpha") == 1
    db = SessionLocal()
    try:
        assert db.query(TaskRun).filter(TaskRun.session_id == session_id, TaskRun.kind == "job").count() == 1
    finally:
        db.close()
    job = _job(session_id)
    assert job.status == "completed"
    row = _calls(job.id)[0]
    assert row.tool_call_id == "call-a"
    assert row.state == "result"
    assert row.result == "saw kb"


class _Fn:
    def __init__(self, name, arguments):
        self.name = name
        self.arguments = arguments


class _ToolPiece:
    def __init__(self, index, call_id, name, arguments):
        self.index = index
        self.id = call_id
        self.function = _Fn(name, arguments)


class _Delta:
    def __init__(self, content=None, tool_calls=None):
        self.content = content
        self.reasoning_content = None
        self.tool_calls = tool_calls


class _StreamChoice:
    def __init__(self, delta, finish_reason=None):
        self.delta = delta
        self.finish_reason = finish_reason


class _Chunk:
    def __init__(self, delta, finish_reason=None):
        self.choices = [_StreamChoice(delta, finish_reason)]
        self.usage = None


class _AsyncChunks:
    def __init__(self, chunks):
        self._it = iter(chunks)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._it)
        except StopIteration as exc:
            raise StopAsyncIteration from exc


def _install_job_stream(monkeypatch, outputs):
    from app.core import llm as llm_mod

    calls: list[dict] = []
    queue = list(outputs)

    class Completions:
        async def create(self, **kwargs):
            calls.append(kwargs)
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return _AsyncChunks(item)

    class Client:
        def __init__(self):
            self.chat = type("Chat", (), {})()
            self.chat.completions = Completions()

    monkeypatch.setattr(llm_mod, "_get_async_client", lambda: Client())
    return calls


def _search_client(monkeypatch, payload):
    posts: list[str] = []

    class Client:
        def __init__(self, *args, **kwargs):
            posts.append("client")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, headers=None):
            posts.append(url)
            response = type("Response", (), {})()
            response.status_code = 200
            response.json = lambda: payload
            return response

    monkeypatch.setattr("app.services.deepseek_search.httpx.Client", Client)
    return posts


def test_search_keeps_the_following_completion_on_the_chat_model(monkeypatch):
    monkeypatch.delenv("EXECUTOR_MODEL", raising=False)
    monkeypatch.setattr(settings, "chat_model", "sentinel-chat")
    monkeypatch.setattr(settings, "chat_thinking", "on")
    monkeypatch.setattr(settings, "llm_api_key", "llm-secret")
    monkeypatch.setattr(settings, "llm_base_url", "https://llm.example/")
    posts = _search_client(
        monkeypatch,
        {
            "results": [
                {
                    "title": "News",
                    "url": "https://news.example/a",
                    "snippet": "snip",
                    "summary": "sum",
                    "content": "body",
                }
            ]
        },
    )
    calls = _install_job_stream(
        monkeypatch,
        [
            [
                _Chunk(_Delta(tool_calls=[_ToolPiece(0, "call-web", "web", '{"query":"news"}')])),
                _Chunk(_Delta(), "tool_calls"),
            ],
            [_Chunk(_Delta(content="done"), "stop")],
        ],
    )
    user_id, session_id = _pair()
    _deliver(user_id, session_id, "today")
    search_posts = [url for url in posts if url != "client"]
    assert search_posts == ["https://llm.example/v1/tools/search"]
    assert all("web_search" not in url for url in posts)
    assert [item["model"] for item in calls] == [resolve(Role.CHAT).model, resolve(Role.CHAT).model]
    assert calls[1]["model"] == "sentinel-chat"
    link = "[News](https://news.example/a)"
    tool_messages = [item for item in calls[1]["messages"] if item.get("role") == "tool"]
    assert tool_messages and link in tool_messages[0]["content"]
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        stored = [
            row.content or ""
            for row in db.query(Message).filter(Message.session_id == session_id).all()
        ]
    finally:
        db.close()
    assert any(link in text for text in stored)
    assert _job(session_id).status == "completed"


def test_a_turn_without_a_tool_call_does_not_search(monkeypatch):
    posts = _search_client(monkeypatch, {"results": []})
    user_id, session_id = _pair()
    set_executor(lambda _messages, _tools: _turn(content="done", finish="stop"))
    _deliver(user_id, session_id, "today")
    assert posts == []
    assert _job(session_id).status == "completed"


def test_forbid_does_not_construct_a_search_client(monkeypatch):
    posts = _search_client(monkeypatch, {"results": []})
    user_id, session_id = _pair()
    answers = [
        _turn(ToolCallSpec("call-a", "web", '{"query":"news"}')),
        _turn(content="done", finish="stop"),
    ]

    def executor(_messages, _tools):
        return answers.pop(0)

    set_executor(executor)
    _deliver(user_id, session_id, "look", "forbid")
    assert posts == []
    row = _calls(_job(session_id).id)[0]
    assert row.state == "rejected"
    assert row.result == WEB_DENIAL


def test_a_saved_web_result_is_not_searched_again(monkeypatch):
    monkeypatch.setattr(settings, "llm_base_url", "https://llm.example")
    posts = _search_client(
        monkeypatch,
        {
            "results": [
                {
                    "title": "News",
                    "url": "https://news.example/a",
                    "snippet": "snip",
                    "summary": "sum",
                    "content": "body",
                }
            ]
        },
    )
    user_id, session_id = _pair()
    sent: list[list[dict]] = []

    def executor(messages, _tools):
        sent.append(messages)
        if any(item.get("role") == "tool" for item in messages):
            return _turn(content="done", finish="stop")
        return _turn(ToolCallSpec("call-a", "web", '{"query":"news"}'))

    from app.tasks import job as job_module

    real_request = job_module._request

    def stop_before_results(db, task, *rest):
        step = (
            db.query(TaskStep)
            .filter(TaskStep.task_run_id == task.id)
            .order_by(TaskStep.seq.desc())
            .first()
        )
        if step is not None and step.phase == "results_ready":
            raise SystemExit(7)
        return real_request(db, task, *rest)

    set_executor(executor)
    with patch.object(job_module, "_request", stop_before_results):
        with pytest.raises(SystemExit):
            _deliver(user_id, session_id, "today")
    assert posts == ["client", "https://llm.example/v1/tools/search"]
    saved = _calls(_job(session_id).id)[0]
    assert saved.state == "result"
    assert "[News](https://news.example/a)" in saved.result
    _drive_held(user_id, session_id)
    assert posts == ["client", "https://llm.example/v1/tools/search"]
    assert len(sent) == 2
    assert _job(session_id).status == "completed"


_PROVIDER_NAME = re.compile(r"^[a-zA-Z0-9_-]+$")


def test_job_tools_names_match_the_provider_pattern():
    constitution = load_constitution()
    allow = (
        "kb",
        "web",
        "web_fetch",
        "calendar",
        "sandbox",
        "mail_send",
        "errand_place",
        "read_file",
        "search_files",
        "write_file",
        "patch",
        "terminal",
        "process_manage",
    )
    forbid = (
        "kb",
        "calendar",
        "sandbox",
        "mail_send",
        "errand_place",
        "read_file",
        "search_files",
        "write_file",
        "patch",
        "terminal",
        "process_manage",
    )
    for constraint, required in (("allow", allow), ("forbid", forbid)):
        names = [
            item["function"]["name"]
            for item in job_tools(constitution=constitution, web_constraint=constraint)
        ]
        assert [name for name in names if _PROVIDER_NAME.fullmatch(name) is None] == []
        for name in required:
            assert name in names


def test_length_finish_does_not_invoke_truncated_calls():
    user_id, session_id = _pair()
    invoked: list[str] = []
    answers = [
        ModelTurn("looking", "", (ToolCallSpec("call-a", "kb", "{}"),), "length"),
        _turn(content="resent", finish="stop"),
    ]

    def executor(_messages, _tools):
        return answers.pop(0)

    def fake_invoke(name, _ctx, _args):
        invoked.append(name)
        return ToolResult(direct_answer=f"saw {name}")

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _deliver(user_id, session_id, "alpha")
    job = _job(session_id)
    rows = _calls(job.id)
    assert invoked == []
    assert [(row.tool_call_id, row.state, row.result) for row in rows] == [
        ("call-a", "rejected", "输出达到长度上限，参数可能不完整，需要重发。")
    ]
    assert job.status == "completed"


def test_step_fourteen_asks_to_wrap_up_and_step_fifteen_closes():
    user_id, session_id = _pair()
    seen: list[tuple[list, list]] = []

    def executor(messages, tools):
        seen.append((messages, tools))
        if len(seen) >= 15:
            return _turn(content="budget done", finish="stop")
        return _turn(ToolCallSpec(f"call-{len(seen)}", "kb", "{}"))

    def fake_invoke(name, _ctx, _args):
        return ToolResult(direct_answer=f"saw {name}")

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _deliver(user_id, session_id, "alpha")
    job = _job(session_id)
    assert job.status == "completed"
    assert len(seen) == 15
    assert any("步数即将用尽" in str(message.get("content")) for message in seen[13][0])
    assert seen[13][1]
    assert seen[14][1] == []
    assert any("工具步数已用尽" in str(message.get("content")) for message in seen[14][0])
    assert "budget done" in _notes(session_id)


def test_a_tool_call_after_the_budget_is_rejected_and_the_job_still_ends():
    user_id, session_id = _pair()
    invoked: list[str] = []
    seen = 0

    def executor(_messages, tools):
        nonlocal seen
        seen += 1
        return _turn(ToolCallSpec(f"call-{seen}", "kb", "{}"))

    def fake_invoke(name, _ctx, _args):
        invoked.append(name)
        return ToolResult(direct_answer=f"saw {name}")

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _deliver(user_id, session_id, "alpha")
    job = _job(session_id)
    db = SessionLocal()
    try:
        rows = (
            db.query(ToolCall)
            .join(TaskStep, ToolCall.task_step_id == TaskStep.id)
            .filter(TaskStep.task_run_id == job.id)
            .order_by(TaskStep.seq.asc(), ToolCall.position.asc())
            .all()
        )
        rejected = [(row.tool_call_id, row.state, row.result) for row in rows if row.state == "rejected"]
    finally:
        db.close()
    assert job.status == "completed"
    assert seen == 16
    assert invoked == ["kb"] * 14
    assert rejected == [
        ("call-15", "rejected", "本轮步数已用尽，未执行新的工具调用。"),
        ("call-16", "rejected", "本轮步数已用尽，未执行新的工具调用。"),
    ]
    assert "步数已用尽，先停在这里。" in "".join(_notes(session_id))


def test_steer_is_read_on_the_next_model_boundary():
    from app.core.db import begin_immediate
    from app.models.models import SessionInbox
    from app.services.session_doorbell import ring
    from app.services.session_inbox import enqueue_steer

    user_id, session_id = _pair()
    seen: list[list] = []

    def executor(messages, _tools):
        seen.append(messages)
        if len(seen) == 1:
            db = SessionLocal()
            try:
                set_rls_context(db, user_id)
                begin_immediate(db)
                enqueue_steer(db, user_id=user_id, session_id=session_id, text="改成只要结论")
                ring(db, session_id)
                db.commit()
            finally:
                db.close()
            return _turn(ToolCallSpec("call-a", "kb", "{}"))
        return _turn(content="done", finish="stop")

    def fake_invoke(_name, _ctx, _args):
        return ToolResult(direct_answer="saw kb")

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _deliver(user_id, session_id, "alpha")
    job = _job(session_id)
    assert job.goal == "alpha"
    assert job.status == "completed"
    assert any(
        item.get("role") == "user" and item.get("content") == "改成只要结论" for item in seen[-1]
    )
    db = SessionLocal()
    try:
        rows = db.query(SessionInbox).filter(SessionInbox.session_id == session_id).all()
        assert [row.status for row in rows] == ["consumed"]
        assert [row.kind for row in rows] == ["steer"]
    finally:
        db.close()


def test_steer_stays_before_later_tool_steps():
    from app.core.db import begin_immediate
    from app.services.session_doorbell import ring
    from app.services.session_inbox import enqueue_steer

    user_id, session_id = _pair()
    seen: list[list] = []

    def executor(messages, _tools):
        seen.append(messages)
        if len(seen) == 1:
            db = SessionLocal()
            try:
                set_rls_context(db, user_id)
                begin_immediate(db)
                enqueue_steer(db, user_id=user_id, session_id=session_id, text="改成只要结论")
                ring(db, session_id)
                db.commit()
            finally:
                db.close()
            return _turn(ToolCallSpec("call-a", "kb", "{}"))
        if len(seen) == 2:
            return _turn(ToolCallSpec("call-b", "kb", "{}"))
        return _turn(content="done", finish="stop")

    def fake_invoke(_name, _ctx, _args):
        return ToolResult(direct_answer="saw kb")

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _deliver(user_id, session_id, "alpha")
    assert len(seen) >= 3
    third = seen[2]
    steer_at = next(
        index
        for index, item in enumerate(third)
        if item.get("role") == "user" and item.get("content") == "改成只要结论"
    )
    later_tool = next(
        index
        for index, item in enumerate(third)
        if item.get("role") == "tool" and index > steer_at
    )
    assert later_tool > steer_at


def test_only_the_newest_open_job_reads_the_steer():
    from app.core.db import begin_immediate
    from app.services.session_doorbell import ring
    from app.services.session_inbox import enqueue_steer, is_consumer, promote_one

    user_id, session_id = _pair()
    _deliver(user_id, session_id, "first")
    first = _job(session_id)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        from app.services.resume import enqueue_job

        reused = enqueue_job(db, user_id=user_id, session_id=session_id, goal="second", dispatch=False)
        begin_immediate(db)
        row = enqueue_steer(db, user_id=user_id, session_id=session_id, text="steer-new")
        ring(db, session_id)
        db.commit()
        jobs = (
            db.query(TaskRun)
            .filter(TaskRun.session_id == session_id, TaskRun.kind == "job", TaskRun.status == "running")
            .all()
        )
        assert len(jobs) == 1
        assert int(jobs[0].id) == int(reused)
        assert is_consumer(db, jobs[0]) is True
        assert promote_one(db, row.id) == 1
        assert promote_one(db, row.id) == 0
        db.commit()
    finally:
        db.close()
    assert first.goal == "first"


def test_a_consumed_steer_does_not_enter_a_later_job_transcript():
    from app.core.db import begin_immediate
    from app.models.models import SessionInbox
    from app.services.resume import enqueue_job
    from app.services.session_doorbell import ring
    from app.services.session_inbox import enqueue_steer

    user_id, session_id = _pair()
    seen_a: list[list] = []
    seen_b: list[list] = []

    def executor_a(messages, _tools):
        seen_a.append(messages)
        if len(seen_a) == 1:
            return _turn(ToolCallSpec("call-a", "kb", "{}"))
        return _turn(content="done-a", finish="stop")

    def executor_b(messages, _tools):
        seen_b.append(messages)
        if len(seen_b) == 1:
            return _turn(ToolCallSpec("call-b", "kb", "{}"))
        return _turn(content="done-b", finish="stop")

    def fake_invoke(_name, _ctx, _args):
        return ToolResult(direct_answer="saw kb")

    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        enqueue_job(
            db,
            user_id=user_id,
            session_id=session_id,
            goal="job A goal",
            dispatch=False,
        )
        begin_immediate(db)
        enqueue_steer(db, user_id=user_id, session_id=session_id, text="STEER-FOR-A")
        ring(db, session_id)
        db.commit()
    finally:
        db.close()

    set_executor(executor_a)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _dispatch(user_id, session_id)
    assert any(
        item.get("role") == "user" and item.get("content") == "STEER-FOR-A"
        for messages in seen_a
        for item in messages
    )
    db = SessionLocal()
    try:
        job_a = (
            db.query(TaskRun)
            .filter(TaskRun.session_id == session_id, TaskRun.kind == "job", TaskRun.goal == "job A goal")
            .one()
        )
        row = db.query(SessionInbox).filter(SessionInbox.session_id == session_id).one()
        assert job_a.status == "completed"
        assert row.status == "consumed"
        assert row.text == "STEER-FOR-A"
    finally:
        db.close()

    set_executor(executor_b)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _deliver(user_id, session_id, "job B unrelated later goal")
    assert seen_b
    leaked = [
        item.get("content")
        for messages in seen_b
        for item in messages
        if item.get("role") == "user" and item.get("content") == "STEER-FOR-A"
    ]
    assert leaked == []
    first_user = next(item.get("content") for item in seen_b[0] if item.get("role") == "user")
    assert first_user == "job B unrelated later goal"


def test_a_steer_wakes_the_session_loop():
    from app.core.db import begin_immediate
    from app.models.models import SessionInbox
    from app.services.resume import enqueue_job
    from app.services.session_doorbell import ring
    from app.services.session_inbox import enqueue_steer

    user_id, session_id = _pair()
    seen: list[list] = []

    def executor(messages, _tools):
        seen.append(messages)
        return _turn(content="done", finish="stop")

    set_executor(executor)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        task_id = enqueue_job(
            db,
            user_id=user_id,
            session_id=session_id,
            goal="session loop",
            dispatch=False,
        )
        begin_immediate(db)
        enqueue_steer(db, user_id=user_id, session_id=session_id, text="STEER-FOR-LOOP")
        ring(db, session_id)
        db.commit()
    finally:
        db.close()
    _dispatch(user_id, session_id)
    assert seen
    assert any(
        item.get("role") == "user" and item.get("content") == "STEER-FOR-LOOP"
        for item in seen[0]
    )
    db = SessionLocal()
    try:
        job = db.get(TaskRun, task_id)
        row = db.query(SessionInbox).filter(SessionInbox.session_id == session_id).one()
        assert job is not None
        assert job.status == "completed"
        assert row.status == "consumed"
        assert row.text == "STEER-FOR-LOOP"
    finally:
        db.close()


def test_stop_withdraws_unconsumed_steers(plain_client: TestClient):
    from app.core.db import begin_immediate
    from app.models.models import SessionInbox
    from app.services.session_doorbell import ring
    from app.services.session_inbox import enqueue_steer

    user_id = _admin_id()
    session_id = _session(user_id)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        from app.services.resume import enqueue_job

        enqueue_job(db, user_id=user_id, session_id=session_id, goal="keep-going", dispatch=False)
        begin_immediate(db)
        enqueue_steer(db, user_id=user_id, session_id=session_id, text="please stop later")
        ring(db, session_id)
        db.commit()
    finally:
        db.close()
    response = plain_client.post("/api/chat/stop", json={"session_id": session_id})
    assert response.status_code == 200, response.text
    job = _job(session_id)
    assert job.status == "stopped"
    db = SessionLocal()
    try:
        row = db.query(SessionInbox).filter(SessionInbox.session_id == session_id).one()
        assert row.status == "cancelled"
        assert row.receipt == "withdrawn"
    finally:
        db.close()


def test_two_delayed_reads_overlap_and_keep_ledger_rows():
    import threading
    import time

    user_id, session_id = _pair()
    answers = [
        _turn(ToolCallSpec("call-a", "kb", '{"q":"a"}'), ToolCallSpec("call-b", "kb", '{"q":"b"}')),
        _turn(content="done", finish="stop"),
    ]
    spans: dict[str, list[float]] = {}
    lock = threading.Lock()
    running_seen = threading.Event()

    def executor(_messages, _tools):
        return answers.pop(0)

    def fake_invoke(name, _ctx, args):
        key = str((args or {}).get("q") or name)
        start = time.perf_counter()
        time.sleep(0.2)
        end = time.perf_counter()
        with lock:
            spans[key] = [start, end]
        return ToolResult(direct_answer=f"saw {name}")

    def watch_running() -> None:
        deadline = time.time() + 3
        while time.time() < deadline:
            db = SessionLocal()
            try:
                job = (
                    db.query(TaskRun)
                    .filter(TaskRun.session_id == session_id, TaskRun.kind == "job")
                    .first()
                )
                if job is None:
                    time.sleep(0.01)
                    continue
                step = (
                    db.query(TaskStep)
                    .filter(TaskStep.task_run_id == job.id)
                    .order_by(TaskStep.seq.asc())
                    .first()
                )
                if step is None:
                    time.sleep(0.01)
                    continue
                rows = (
                    db.query(ToolCall)
                    .filter(ToolCall.task_step_id == step.id)
                    .all()
                )
                if len(rows) == 2 and all(row.state == "running" for row in rows):
                    running_seen.set()
                    return
            finally:
                db.close()
            time.sleep(0.01)

    set_executor(executor)
    watcher = threading.Thread(target=watch_running)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        started = time.perf_counter()
        worker = threading.Thread(target=_deliver, args=(user_id, session_id, "alpha"))
        worker.start()
        watcher.start()
        worker.join(timeout=5)
        elapsed = time.perf_counter() - started
        watcher.join(timeout=2)
    job = _job(session_id)
    rows = _calls(job.id)
    assert [row.state for row in rows] == ["result", "result"]
    assert [row.result for row in rows] == ["saw kb", "saw kb"]
    assert running_seen.is_set()
    assert spans["a"][0] < spans["b"][1] and spans["b"][0] < spans["a"][1]
    serial = (spans["a"][1] - spans["a"][0]) + (spans["b"][1] - spans["b"][0])
    parallel = max(spans["a"][1], spans["b"][1]) - min(spans["a"][0], spans["b"][0])
    assert parallel < 0.75 * serial
    assert elapsed < 2
    assert _notes(session_id) == ["已开始：alpha", "saw kb", "saw kb", "done"]


def test_delayed_kb_and_web_reads_overlap():
    import threading
    import time

    user_id, session_id = _pair()
    answers = [
        _turn(ToolCallSpec("call-a", "kb", "{}"), ToolCallSpec("call-b", "web", "{}")),
        _turn(content="done", finish="stop"),
    ]
    spans: dict[str, list[float]] = {}
    lock = threading.Lock()

    def executor(_messages, _tools):
        return answers.pop(0)

    def fake_invoke(name, _ctx, _args):
        start = time.perf_counter()
        time.sleep(0.2)
        end = time.perf_counter()
        with lock:
            spans[name] = [start, end]
        return ToolResult(direct_answer=f"saw {name}")

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _deliver(user_id, session_id, "alpha")
    assert set(spans) == {"kb", "web"}
    assert spans["kb"][0] < spans["web"][1] and spans["web"][0] < spans["kb"][1]
    serial = (spans["kb"][1] - spans["kb"][0]) + (spans["web"][1] - spans["web"][0])
    parallel = max(spans["kb"][1], spans["web"][1]) - min(spans["kb"][0], spans["web"][0])
    assert parallel < 0.75 * serial
    rows = _calls(_job(session_id).id)
    assert [row.state for row in rows] == ["result", "result"]
    assert _notes(session_id) == ["已开始：alpha", "saw kb", "saw web", "done"]


def test_exclusive_sandbox_does_not_overlap_a_parallel_read():
    import threading
    import time

    user_id, session_id = _pair()
    answers = [
        _turn(ToolCallSpec("call-a", "kb", "{}"), ToolCallSpec("call-b", "sandbox", "{}")),
        _turn(content="done", finish="stop"),
    ]
    spans: dict[str, list[float]] = {}
    lock = threading.Lock()

    def executor(_messages, _tools):
        return answers.pop(0)

    def fake_invoke(name, _ctx, _args):
        start = time.perf_counter()
        time.sleep(0.15)
        end = time.perf_counter()
        with lock:
            spans[name] = [start, end]
        return ToolResult(direct_answer=f"saw {name}")

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _deliver(user_id, session_id, "alpha")
    assert "kb" in spans and "sandbox" in spans
    overlap = spans["kb"][0] < spans["sandbox"][1] and spans["sandbox"][0] < spans["kb"][1]
    assert overlap is False


def test_exclusive_calendar_create_does_not_overlap_a_parallel_read():
    import time

    user_id, session_id = _pair()
    answers = [
        _turn(
            ToolCallSpec("call-a", "kb", "{}"),
            ToolCallSpec(
                "call-b",
                "calendar",
                '{"action":"create","title":"meet","start_at":"2031-01-01T10:00:00","end_at":"2031-01-01T11:00:00"}',
            ),
        ),
        _turn(content="done", finish="stop"),
    ]
    invoked: list[str] = []
    kb_span: list[float] = []

    def executor(_messages, _tools):
        if not answers:
            return _turn(content="done", finish="stop")
        return answers.pop(0)

    def fake_invoke(name, _ctx, _args):
        invoked.append(name)
        start = time.perf_counter()
        time.sleep(0.15)
        kb_span.extend([start, time.perf_counter()])
        return ToolResult(direct_answer=f"saw {name}")

    set_executor(executor)
    with patch("app.agents.harness.gateway.invoke", fake_invoke):
        _deliver(user_id, session_id, "alpha")
    assert invoked == ["kb"]
    rows = {row.tool_call_id: row for row in _calls(_job(session_id).id)}
    assert rows["call-a"].state == "result"
    assert rows["call-b"].state == "awaiting_confirm"
    assert kb_span


def test_frozen_tool_order_matches_session_and_forbid_keeps_relative_order():
    user_id, session_id = _pair()
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        first = job_tools(
            constitution=load_constitution(),
            web_constraint="allow",
            db=db,
            session_id=session_id,
        )
        db.commit()
        session = db.get(ChatSession, session_id)
        frozen = json.loads(session.tool_names)
        second = job_tools(
            constitution=load_constitution(),
            web_constraint="allow",
            db=db,
            session_id=session_id,
        )
        assert [item["function"]["name"] for item in second] == frozen
        assert [item["function"]["name"] for item in first] == frozen
        forbidden = job_tools(
            constitution=load_constitution(),
            web_constraint="forbid",
            db=db,
            session_id=session_id,
        )
        names = [item["function"]["name"] for item in forbidden]
        assert "web" not in names and "web_fetch" not in names
        remaining = [name for name in frozen if name not in {"web", "web_fetch"}]
        assert names == remaining
        db.refresh(session)
        assert json.loads(session.tool_names) == frozen
    finally:
        db.close()

    seen: list[list] = []
    answers = [_turn(content="done", finish="stop")]

    def executor(_messages, tools):
        seen.append(tools)
        return answers.pop(0)

    set_executor(executor)
    _deliver(user_id, session_id, "alpha")
    assert seen
    assert all("toolsAdded" not in item and "toolsRemoved" not in item for item in seen[0])
    assert [item["function"]["name"] for item in seen[0]] == frozen

