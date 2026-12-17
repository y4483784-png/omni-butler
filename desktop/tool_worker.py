from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from desktop import path_guard
from desktop.parent_watch import start_parent_watch
from desktop.file_state_disk import load as load_file_state
from desktop.file_state_disk import save as save_file_state
from desktop.result_outbox import LOST_RESULT, ack, begin_inflight, recover, store_pending

_READONLY = frozenset({"read_file", "search_files"})
_PROCESS_READ = frozenset({"list", "poll", "log", "wait"})


def configure_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            continue


_CONFIRM = frozenset({"write_file", "patch", "terminal", "process_manage"})
_POLL_SECONDS = 2.0
_FILE_STATE_LOCK = threading.Lock()
_BEGUN: set[str] = set()


_gate: DeviceGate | None = None


def install_gate(gate: "DeviceGate | None") -> None:
    """Share the local binding with the confirm thread and the pickup thread."""
    global _gate
    _gate = gate


class DeviceGate:
    """Mutable local binding. Threads share the object, not a copied flag."""

    def __init__(self) -> None:
        self.device_id: int | None = None
        self.paused = False
        self.reason = ""
        self._lock = threading.Lock()

    def snapshot(self) -> tuple[int | None, bool]:
        with self._lock:
            return self.device_id, self.paused

    def ready(self, device_id: int) -> None:
        with self._lock:
            self.device_id = int(device_id)
            self.paused = False
            self.reason = ""

    def pause(self, reason: str = "revoked") -> None:
        with self._lock:
            self.paused = True
            self.device_id = None
            self.reason = reason

    def pause_reason(self) -> str:
        with self._lock:
            return self.reason

    def clear_id(self) -> None:
        with self._lock:
            self.device_id = None
            self.paused = False
            self.reason = ""


def local_mode() -> bool:
    return os.environ.get("DESKTOP_LOCAL_MODE", "").strip().lower() in {"1", "true", "yes", "on"}


def enrolled_device_id() -> int:
    gate = _gate
    if gate is not None:
        device_id, paused = gate.snapshot()
        if paused or device_id is None:
            raise RuntimeError("DESKTOP_DEVICE_ID")
        return int(device_id)
    raw = os.environ.get("DESKTOP_DEVICE_ID", "").strip()
    if not raw.isdigit():
        raise RuntimeError("DESKTOP_DEVICE_ID")
    return int(raw)


def binding_state(status: int, detail: object) -> str:
    text = detail if isinstance(detail, str) else ""
    if status == 200:
        return "ready"
    if status == 409 and text == "not_enrolled":
        return "not_enrolled"
    if status == 403 and text == "revoked":
        return "revoked"
    if status in (401, 403):
        return "forbidden"
    return "retry"


def apply_binding(gate: DeviceGate, state: str, device_id: object = None) -> str:
    if state == "ready" and type(device_id) is int:
        gate.ready(device_id)
        return "ready"
    if state == "not_enrolled":
        gate.clear_id()
        return "not_enrolled"
    if state == "revoked":
        gate.pause("revoked")
        return state
    if state == "forbidden":
        gate.pause("forbidden")
        return state
    return state


def parse_worker_command(line: str) -> str | None:
    try:
        raw = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(raw, dict) or "confirm_token" in raw:
        return None
    command = raw.get("cmd")
    if command in {"resume", "rebind"}:
        return command
    return None


def state_dir() -> Path:
    from hermes_constants import get_hermes_home

    return Path(get_hermes_home())


def allow_roots() -> list[str]:
    raw = os.environ.get("OMNI_PATH_ALLOWLIST", "")
    if not raw.strip():
        return []
    return [part for part in raw.split(os.pathsep) if part.strip()]


def workdir() -> str:
    return os.environ.get("OMNI_WORKDIR") or os.getcwd()


class UrllibTransport:
    def __init__(self, base: str, token: str, cookie: str) -> None:
        self.base = base.rstrip("/")
        self.token = token
        self.cookie = cookie

    def post(self, path: str, body: dict) -> dict:
        data = json.dumps(body).encode("utf-8")
        headers = {
            "X-Omni-Package": self.token,
            "Content-Type": "application/json",
        }
        if self.cookie:
            headers["Cookie"] = self.cookie
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method="POST")
        return self._json(request)

    def get(self, path: str) -> dict:
        headers = {"X-Omni-Package": self.token}
        if self.cookie:
            headers["Cookie"] = self.cookie
        request = urllib.request.Request(self.base + path, headers=headers, method="GET")
        return self._json(request)

    def _json(self, request: urllib.request.Request) -> dict:
        with urllib.request.urlopen(request, timeout=30) as response:
            parsed = json.loads(response.read().decode("utf-8"))
        if not isinstance(parsed, dict):
            raise RuntimeError("desktop work response")
        return parsed


def _scrub(text: str, tool_name: str, tool_use_id: str) -> str:
    from agent.redact import redact_sensitive_text
    from tools.results import maybe_persist_tool_result

    cleaned = redact_sensitive_text(text, force=True, file_read=True)
    return maybe_persist_tool_result(cleaned, tool_name, tool_use_id or "read")


def parse_confirm(line: str) -> dict | None:
    try:
        raw = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(raw, dict):
        return None
    token = raw.get("confirm_token")
    action = raw.get("action")
    fingerprint = raw.get("fingerprint")
    if not isinstance(token, str) or not token.strip():
        return None
    if action not in _CONFIRM:
        return None
    if not isinstance(fingerprint, str) or not fingerprint.strip():
        return None
    return {
        "confirm_token": token.strip(),
        "action": action,
        "fingerprint": fingerprint.strip(),
    }


def _quiet(action: str, arguments: dict) -> bool:
    if action in _READONLY:
        return True
    if action != "process_manage":
        return False
    return str(arguments.get("action") or "") in _PROCESS_READ


def _run_process(arguments: dict, task_id: str) -> str:
    if str(arguments.get("action") or "") == "handoff":
        return (
            '{"error": "handoff is only available to a running subagent with a live parent; you are not one."}'
        )
    from tools.process_manage_tool import _handle_process

    return _handle_process(arguments, task_id=task_id)


def _run_terminal(arguments: dict, task_id: str) -> str:
    from tools.terminal_tool import terminal_tool

    kwargs: dict = {
        "command": str(arguments.get("command") or ""),
        "force": True,
        "task_id": task_id,
    }
    for name in (
        "background",
        "timeout",
        "workdir",
        "pty",
        "notify_on_complete",
        "watch_patterns",
        "heartbeat",
        "persist_on_release",
    ):
        if name in arguments:
            kwargs[name] = arguments[name]
    return terminal_tool(**kwargs)


def _run(action: str, arguments: dict, task_id: str) -> str:
    from tools.file_tools import read_file_tool, search_tool

    if action == "process_manage":
        return _run_process(arguments, task_id)
    if action == "read_file":
        kwargs: dict = {"path": str(arguments.get("path") or ""), "task_id": task_id}
        if "offset" in arguments:
            kwargs["offset"] = arguments["offset"]
        if "limit" in arguments:
            kwargs["limit"] = arguments["limit"]
        return read_file_tool(**kwargs)
    kwargs = {"task_id": task_id, "path": str(arguments.get("path") or ".")}
    if "pattern" in arguments:
        kwargs["pattern"] = arguments["pattern"]
    else:
        kwargs["pattern"] = ""
    for name in ("target", "file_glob", "limit", "offset", "output_mode", "context", "order"):
        if name in arguments:
            kwargs[name] = arguments[name]
    return search_tool(**kwargs)


def _run_write(action: str, arguments: dict, task_id: str) -> str:
    from tools.file_tools import patch_tool, write_file_tool

    if action == "terminal":
        return _run_terminal(arguments, task_id)
    if action == "process_manage":
        return _run_process(arguments, task_id)
    if action == "write_file":
        content = arguments.get("content")
        if not isinstance(content, str):
            content = "" if content is None else content
        return write_file_tool(str(arguments.get("path") or ""), content, task_id=task_id)
    kwargs: dict = {"task_id": task_id}
    for name in ("path", "old_string", "new_string", "replace_all", "patch"):
        if name in arguments:
            kwargs[name] = arguments[name]
    return patch_tool(**kwargs)


def _deliver(transport, directory: Path, request_id: str, tool_result: str) -> None:
    transport.post(
        "/api/desktop/work/finish",
        {
            "device_id": enrolled_device_id(),
            "request_id": request_id,
            "tool_result": tool_result,
        },
    )
    ack(directory, request_id)


def _deliver_confirm(transport, directory: Path, record: dict, tool_result: str) -> None:
    transport.post(
        "/api/desktop/finish",
        {
            "confirm_token": record["confirm_token"],
            "action": record["action"],
            "fingerprint": record["fingerprint"],
            "device_id": enrolled_device_id(),
            "request_id": record["request_id"],
            "tool_result": tool_result,
        },
    )
    ack(directory, str(record["request_id"]))


def _with_file_state(directory: Path, task_id: str, run) -> str:
    with _FILE_STATE_LOCK:
        load_file_state(directory, task_id)
        try:
            result = run()
        except Exception as exc:
            result = json.dumps({"error": str(exc)}, ensure_ascii=False)
        save_file_state(directory, task_id)
    return result


def execute_claimed(claim: dict, *, directory: Path, transport, retried: bool = False) -> str:
    """Run one claimed read. The inflight file is written before the tool runs."""
    enrolled = enrolled_device_id()
    presented = claim.get("device_id")
    if type(presented) is not int or presented != enrolled:
        raise RuntimeError("device mismatch")
    action = str(claim.get("action") or "")
    arguments = claim.get("arguments") if isinstance(claim.get("arguments"), dict) else {}
    request_id = str(claim["request_id"])
    task_id = str(claim.get("task_run_id") or "default")
    record = {
        "request_id": request_id,
        "channel": "work",
        "action": action,
        "arguments": arguments,
        "task_run_id": claim.get("task_run_id"),
        "tool_call_id": claim.get("tool_call_id"),
        "device_id": enrolled,
        "mutating": False,
        "started_at": time.time(),
    }
    if retried:
        record["retried"] = True
    begin_inflight(directory, record)
    denial = path_guard.refusal(action, arguments, allow_roots(), workdir(), task_id=task_id)
    if denial is not None:
        result = json.dumps({"error": denial}, ensure_ascii=False)
    elif not _quiet(action, arguments):
        result = json.dumps({"error": "当前无法执行。"}, ensure_ascii=False)
    else:
        result = _with_file_state(directory, task_id, lambda: _run(action, arguments, task_id))
    result = _scrub(result, action, str(claim.get("tool_call_id") or request_id))
    store_pending(directory, request_id, result, record)
    _deliver(transport, directory, request_id, result)
    return result


def _ids(directory: Path, name: str) -> list[str]:
    folder = directory / name
    if not folder.is_dir():
        return []
    return sorted(path.stem for path in folder.glob("*.json"))


def recover_local(transport, directory: Path) -> None:
    transport.post(
        "/api/desktop/work/reconcile",
        {
            "device_id": enrolled_device_id(),
            "inflight_ids": _ids(directory, "inflight"),
            "pending_ids": _ids(directory, "pending-results"),
        },
    )
    recovered = recover(directory)
    for record in recovered["resend"]:
        request_id = str(record.get("request_id") or "")
        if not request_id:
            continue
        if record.get("channel") == "confirm":
            _deliver_confirm(transport, directory, record, str(record.get("tool_result") or ""))
        else:
            _deliver(transport, directory, request_id, str(record.get("tool_result") or ""))
    for record in recovered["redo"]:
        claim = dict(record)
        claim["device_id"] = enrolled_device_id()
        execute_claimed(claim, directory=directory, transport=transport, retried=True)


def pickup_once(transport, directory: Path) -> bool:
    claimed = transport.post("/api/desktop/work/claim", {"device_id": enrolled_device_id()})
    if claimed.get("kind") != "claimed":
        return False
    execute_claimed(claimed, directory=directory, transport=transport)
    return True


def _remember(request_id: str) -> None:
    if request_id:
        _BEGUN.add(request_id)


def _confirm_left_behind(directory: Path, request_id: str) -> bool:
    if not request_id:
        return False
    if request_id in _BEGUN:
        return True
    return (directory / "inflight" / f"{request_id}.json").is_file() or (
        directory / "pending-results" / f"{request_id}.json"
    ).is_file()


def _finish_lost(offer: dict, committed: dict, directory: Path, transport) -> dict:
    """The server armed the confirm and this process died before begin_inflight."""
    request_id = str(committed.get("request_id") or "")
    action = str(committed.get("action") or offer["action"])
    arguments = committed.get("arguments") if isinstance(committed.get("arguments"), dict) else {}
    record = {
        "request_id": request_id,
        "channel": "confirm",
        "action": action,
        "arguments": arguments,
        "task_run_id": committed.get("task_run_id"),
        "tool_call_id": committed.get("tool_call_id"),
        "device_id": enrolled_device_id(),
        "confirm_token": offer["confirm_token"],
        "fingerprint": offer["fingerprint"],
        "mutating": True,
    }
    store_pending(directory, request_id, LOST_RESULT, record)
    _deliver_confirm(transport, directory, record, LOST_RESULT)
    _remember(request_id)
    return {"confirm_token": offer["confirm_token"], "ok": True, "kind": "finished"}


def execute_confirmed(offer: dict, *, directory: Path, transport) -> dict:
    enrolled = enrolled_device_id()
    token = offer["confirm_token"]
    committed = transport.post(
        "/api/desktop/commit",
        {
            "confirm_token": token,
            "action": offer["action"],
            "fingerprint": offer["fingerprint"],
            "device_id": enrolled,
        },
    )
    kind = committed.get("kind")
    request_id = str(committed.get("request_id") or "")
    if kind != "armed" or committed.get("device_id") != enrolled:
        if (
            kind == "already_armed"
            and committed.get("device_id") == enrolled
            and request_id
            and not _confirm_left_behind(directory, request_id)
        ):
            return _finish_lost(offer, committed, directory, transport)
        settled = kind in {"already_armed", "finished"}
        return {"confirm_token": token, "ok": settled, "kind": kind or "error"}
    action = str(committed.get("action") or offer["action"])
    arguments = committed.get("arguments") if isinstance(committed.get("arguments"), dict) else {}
    task_raw = committed.get("task_run_id")
    task_id = str(task_raw) if task_raw is not None else "default"
    record = {
        "request_id": request_id,
        "channel": "confirm",
        "action": action,
        "arguments": arguments,
        "task_run_id": task_raw,
        "tool_call_id": committed.get("tool_call_id"),
        "device_id": enrolled,
        "confirm_token": token,
        "fingerprint": offer["fingerprint"],
        "mutating": True,
        "started_at": time.time(),
    }
    begin_inflight(directory, record)
    _remember(request_id)
    denial = path_guard.refusal(action, arguments, allow_roots(), workdir(), task_id=task_id)
    if denial is not None:
        result = json.dumps({"error": denial}, ensure_ascii=False)
    elif action not in _CONFIRM:
        result = json.dumps({"error": "当前无法执行。"}, ensure_ascii=False)
    else:
        result = _with_file_state(directory, task_id, lambda: _run_write(action, arguments, task_id))
    result = _scrub(result, action, str(committed.get("tool_call_id") or request_id))
    store_pending(directory, request_id, result, record)
    _deliver_confirm(transport, directory, record, result)
    _remember(request_id)
    return {"confirm_token": token, "ok": True, "kind": "finished"}


def confirm_loop(stream, reply, transport, directory: Path, stop: threading.Event, *, on_line=None) -> None:
    while not stop.is_set():
        line = stream.readline()
        if line == "":
            stop.set()
            return
        if on_line is not None and on_line(line):
            continue
        offer = parse_confirm(line)
        if offer is None:
            continue
        try:
            body = execute_confirmed(offer, directory=directory, transport=transport)
        except Exception:
            body = {"confirm_token": offer["confirm_token"], "ok": False, "kind": "error"}
        reply.write(json.dumps(body, ensure_ascii=False) + "\n")
        reply.flush()


def error_detail(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read()
    except Exception:
        raw = b""
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return ""
    if isinstance(parsed, dict) and isinstance(parsed.get("detail"), str):
        return parsed["detail"]
    return ""


def raise_for_legacy_http(exc: urllib.error.HTTPError) -> None:
    if exc.code in (401, 403):
        raise SystemExit(0) from exc


def refresh_binding(transport, gate: DeviceGate) -> str:
    try:
        body = transport.get("/api/desktop/local/binding")
    except urllib.error.HTTPError as exc:
        return apply_binding(gate, binding_state(exc.code, error_detail(exc)))
    return apply_binding(gate, "ready", body.get("device_id"))


def report_device(reply, state: str) -> None:
    if state != "revoked":
        return
    reply.write(
        json.dumps(
            {
                "kind": "device",
                "state": "paused_revoked",
                "detail": "本机设备已撤销（本地工具已停用）",
            },
            ensure_ascii=False,
        )
        + "\n"
    )
    reply.flush()


def pickup_loop(transport, directory: Path, stop: threading.Event, *, recover_first: bool = True) -> None:
    if recover_first:
        try:
            recover_local(transport, directory)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise SystemExit(0) from exc
        except Exception:
            pass
    while not stop.is_set():
        try:
            worked = pickup_once(transport, directory)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise SystemExit(0) from exc
            worked = False
        except Exception:
            worked = False
        if not worked:
            stop.wait(_POLL_SECONDS)


def adopt_processes() -> None:
    """Adopt background processes left by a crashed worker, including the first start."""
    from terminal_backends.process_registry import process_registry

    process_registry.recover_from_checkpoint()


def _package_token() -> str:
    if local_mode():
        local = os.environ.get("OMNI_LOCAL_DESKTOP_TOKEN", "").strip()
        if local:
            return local
    return os.environ.get("DESKTOP_PACKAGE_TOKEN", "").strip()


def _on_local_line(line: str, reply, transport, gate: DeviceGate) -> bool:
    command = parse_worker_command(line)
    if command in {"resume", "rebind"}:
        gate.clear_id()
        state = refresh_binding(transport, gate)
        if state == "revoked":
            report_device(reply, state)
        return True
    _device_id, paused = gate.snapshot()
    if paused and parse_confirm(line) is not None:
        reply.write(json.dumps({"ok": False, "kind": "paused_revoked"}, ensure_ascii=False) + "\n")
        reply.flush()
        return True
    return False


def local_pickup_loop(transport, directory: Path, stop: threading.Event, reply, gate: DeviceGate) -> None:
    recovered = False
    reported = False
    while not stop.is_set():
        _device_id, paused = gate.snapshot()
        if paused:
            if not reported and gate.pause_reason() == "revoked":
                report_device(reply, "revoked")
                reported = True
            stop.wait(_POLL_SECONDS)
            continue
        reported = False
        if gate.snapshot()[0] is None:
            state = refresh_binding(transport, gate)
            if state == "revoked":
                continue
            if state != "ready":
                stop.wait(_POLL_SECONDS)
                continue
        if not recovered:
            try:
                recover_local(transport, directory)
                recovered = True
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403, 409):
                    refresh_binding(transport, gate)
                    recovered = False
                    if gate.pause_reason() != "revoked":
                        stop.wait(_POLL_SECONDS)
                    continue
                stop.wait(_POLL_SECONDS)
                continue
            except Exception:
                stop.wait(_POLL_SECONDS)
                continue
        try:
            worked = pickup_once(transport, directory)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403, 409):
                refresh_binding(transport, gate)
                recovered = False
                if gate.pause_reason() != "revoked":
                    stop.wait(_POLL_SECONDS)
                continue
            worked = False
        except Exception:
            worked = False
        if not worked:
            stop.wait(_POLL_SECONDS)


def main() -> None:
    configure_stdio()
    start_parent_watch()
    adopt_processes()
    reply = sys.stdout
    sys.stdout = sys.stderr
    base = os.environ.get("DESKTOP_API_URL", "").strip()
    token = _package_token()
    if not base or not token:
        raise SystemExit("DESKTOP_API_URL")
    cookie = "" if local_mode() else os.environ.get("DESKTOP_COOKIE", "")
    transport = UrllibTransport(base, token, cookie)
    directory = state_dir()
    stop = threading.Event()
    if local_mode():
        gate = DeviceGate()
        install_gate(gate)
        threading.Thread(
            target=confirm_loop,
            args=(sys.stdin, reply, transport, directory, stop),
            kwargs={"on_line": lambda line: _on_local_line(line, reply, transport, gate)},
            daemon=True,
        ).start()
        local_pickup_loop(transport, directory, stop, reply, gate)
        return
    try:
        recover_local(transport, directory)
    except urllib.error.HTTPError as exc:
        raise_for_legacy_http(exc)
    except Exception:
        pass
    threading.Thread(
        target=confirm_loop,
        args=(sys.stdin, reply, transport, directory, stop),
        daemon=True,
    ).start()
    pickup_loop(transport, directory, stop, recover_first=False)


if __name__ == "__main__":
    main()
