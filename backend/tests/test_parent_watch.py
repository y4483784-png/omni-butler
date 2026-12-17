"""The desktop parent watch exits only after the named parent has been gone for 5 seconds."""

from __future__ import annotations

import inspect
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from desktop import parent_watch
from desktop import tool_worker
from desktop.parent_watch import (
    _ACCESS,
    _ACCESS_DENIED,
    _PROCESS_TERMINATE,
    _WAIT_TIMEOUT,
    process_alive,
    run_parent_watch,
    windows_process_alive,
)


class _Stop(Exception):
    pass


def test_absent_parent_pid_does_not_probe_or_exit():
    def probe(_pid):
        raise AssertionError("probed")

    def exit_process(_code):
        raise AssertionError("exited")

    assert run_parent_watch({}, probe=probe, exit_process=exit_process) == "idle"
    assert run_parent_watch({"OMNI_PARENT_PID": "0"}, probe=probe, exit_process=exit_process) == "idle"
    assert run_parent_watch({"OMNI_PARENT_PID": "nope"}, probe=probe, exit_process=exit_process) == "idle"
    previous = os.environ.pop("OMNI_PARENT_PID", None)
    try:
        assert parent_watch.start_parent_watch() is None
    finally:
        if previous is not None:
            os.environ["OMNI_PARENT_PID"] = previous


def test_a_living_parent_does_not_exit():
    exits = []
    now = {"t": 0.0}

    def sleep(seconds):
        now["t"] += seconds
        if now["t"] >= 12:
            raise _Stop()

    try:
        run_parent_watch(
            {"OMNI_PARENT_PID": str(os.getpid())},
            probe=lambda _pid: True,
            exit_process=exits.append,
            sleep=sleep,
            clock=lambda: now["t"],
        )
    except _Stop:
        pass
    assert exits == []
    assert process_alive(os.getpid()) is True


def test_a_gone_parent_exits_after_five_seconds_and_a_return_resets_the_wait():
    exits = []
    now = {"t": 0.0}
    alive = {"value": False}

    def sleep(seconds):
        now["t"] += seconds

    run_parent_watch(
        {"OMNI_PARENT_PID": "424242"},
        probe=lambda _pid: alive["value"],
        exit_process=exits.append,
        sleep=sleep,
        clock=lambda: now["t"],
    )
    assert exits == [0]
    assert now["t"] >= 5.0

    exits.clear()
    now["t"] = 0.0
    seen = {"n": 0}

    def flickering(_pid):
        seen["n"] += 1
        if seen["n"] == 4:
            return True
        return False

    def stop_after_reset(seconds):
        now["t"] += seconds
        if seen["n"] >= 6 and now["t"] < 5:
            raise _Stop()

    try:
        run_parent_watch(
            {"OMNI_PARENT_PID": "424242"},
            probe=flickering,
            exit_process=exits.append,
            sleep=stop_after_reset,
            clock=lambda: now["t"],
        )
    except _Stop:
        pass
    assert exits == []


def test_windows_probe_uses_a_query_handle_and_does_not_signal():
    opened = []

    def open_process(access, inherit, pid):
        opened.append((access, inherit, pid))
        return 7

    waited = []

    def wait(handle, timeout):
        waited.append((handle, timeout))
        return _WAIT_TIMEOUT

    closed = []
    assert windows_process_alive(
        99,
        open_process=open_process,
        wait=wait,
        close=closed.append,
        last_error=lambda: 0,
    )
    assert opened == [(_ACCESS, False, 99)]
    assert _ACCESS & _PROCESS_TERMINATE == 0
    assert waited == [(7, 0)]
    assert closed == [7]
    assert (
        windows_process_alive(
            99,
            open_process=lambda *_args: None,
            wait=wait,
            close=closed.append,
            last_error=lambda: _ACCESS_DENIED,
        )
        is True
    )
    assert (
        windows_process_alive(
            99,
            open_process=lambda *_args: None,
            wait=wait,
            close=closed.append,
            last_error=lambda: 87,
        )
        is False
    )
    assert (
        windows_process_alive(
            99,
            open_process=lambda *_args: 3,
            wait=lambda *_args: 0,
            close=closed.append,
            last_error=lambda: 0,
        )
        is False
    )


def test_a_reaped_process_is_not_alive():
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert process_alive(proc.pid) is True
    finally:
        proc.kill()
        proc.wait(timeout=5)
    assert process_alive(proc.pid) is False


def test_the_default_exit_ends_the_process_when_the_parent_is_gone():
    script = """
import sys
sys.path.insert(0, sys.argv[1])
from desktop.parent_watch import run_parent_watch
now = {"t": 0.0}
def clock():
    return now["t"]
def sleep(seconds):
    now["t"] += seconds
run_parent_watch(
    environ={"OMNI_PARENT_PID": "424242"},
    probe=lambda pid: False,
    clock=clock,
    sleep=sleep,
)
sys.stdout.write("still-alive\\n")
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(REPO)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "still-alive" not in result.stdout
    assert "still-alive" not in result.stderr


def test_an_absent_watch_leaves_the_process_running():
    script = """
import sys
sys.path.insert(0, sys.argv[1])
from desktop.parent_watch import run_parent_watch
assert run_parent_watch(environ={}) == "idle"
sys.stdout.write("stayed\\n")
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(REPO)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout == "stayed\n"


def test_worker_and_backend_arm_the_same_watch(monkeypatch):
    calls = []
    monkeypatch.setattr(tool_worker, "start_parent_watch", lambda: calls.append("worker"))
    monkeypatch.setattr(tool_worker, "adopt_processes", lambda: None)
    monkeypatch.setattr(tool_worker, "configure_stdio", lambda: None)
    monkeypatch.delenv("DESKTOP_API_URL", raising=False)
    monkeypatch.delenv("OMNI_LOCAL_DESKTOP_TOKEN", raising=False)
    monkeypatch.delenv("DESKTOP_PACKAGE_TOKEN", raising=False)
    try:
        tool_worker.main()
    except SystemExit:
        pass
    else:
        raise AssertionError("main returned")
    assert calls == ["worker"]

    monkeypatch.setenv("OMNI_PARENT_PID", "123")
    monkeypatch.setattr(parent_watch, "start_parent_watch", lambda: calls.append("backend"))
    from app.core.parent_guard import install_parent_watch

    install_parent_watch()
    assert calls == ["worker", "backend"]
    import app.main as main

    assert "install_parent_watch()" in inspect.getsource(main.lifespan)
    source = (REPO / "desktop" / "parent_watch.py").read_text(encoding="utf-8")
    worker = (REPO / "desktop" / "tool_worker.py").read_text(encoding="utf-8")
    assert "os.kill" not in source
    assert "taskkill" not in source
    assert "os.kill" not in worker
    assert "start_parent_watch()" in worker
