#!/usr/bin/env python3

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NoReturn

ROOT = Path(__file__).resolve().parents[2]
SPEC_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from verification.tlc_jar import jar_path

HELD = ("TypeOK", "QuietContainedRead")
FLAGS = ("breakCard", "breakRetry", "breakGuard", "breakEmpty")


def fail_model(message: str) -> NoReturn:
    print(f"modeling error: {message}", file=sys.stderr)
    raise SystemExit(2)


def require(condition: bool, message: str) -> None:
    if not condition:
        fail_model(message)


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def between(text: str, start: str, end: str) -> str:
    at = text.find(start)
    require(at != -1, f"missing {start}")
    stop = text.find(end, at + len(start))
    require(stop != -1, f"missing {end}")
    return text[at:stop]


def anchors() -> None:
    registry = read("backend/app/agents/tools/registry.py")
    rows = between(registry, "def _install_read_rows(", "def _calendar_needs_confirm(")
    require('("read_file", READ_FILE_SCHEMA)' in rows, "read_file is not registered")
    require('("search_files", SEARCH_FILES_SCHEMA)' in rows, "search_files is not registered")
    require("write_file" not in rows and "terminal" not in rows, "a later tool is registered in this slice")
    require('confirm="never"' in rows and 'effect="read"' in rows, "the read tools ask for confirmation")
    order = between(registry, "_ORDER = (", "_WEB = ")
    require('"desktop.run"' not in order, "desktop.run is still in the tool table")
    require(order.find('"read_file"') < order.find('"search_files"'), "the read tools lost their order")

    job = read("backend/app/tasks/job_body.py")
    one = between(job, "def _one_pass(", "def _stored(")
    require(one.find("return park_readonly(") < one.find("begin_read("), "a package read reaches begin_read")
    reject = between(job, "def _reject_uninvoked(", "def _invoke(")
    package = reject.find("if is_package_tool(row.name):")
    empty = reject.find("if not list_devices(db, user_id=user_id):")
    unavailable = reject.find('return "当前无法执行。"')
    require(0 <= package < empty < unavailable, "zero registrations no longer refuse the read")
    require("len(" not in reject[package:unavailable], "more than one live registration refuses the call")

    guard_file = read("desktop/path_guard.py")
    inside = between(guard_file, "def _inside(", "def allowed(")
    require("commonpath" in inside, "the allowlist check lost the path boundary")
    guard = between(guard_file, "def allowed(", "def paths_for(")
    require(guard.find("if not roots:") < guard.find("return True") < guard.find("_inside("), "an empty allowlist refuses a path")

    worker = read("desktop/tool_worker.py")
    body = between(worker, "def execute_claimed(", "def _ids(")
    begin = body.find("begin_inflight(")
    denial = body.find("path_guard.refusal(")
    run = body.find("_run(")
    require(0 <= begin < denial < run, "the read runs before the allowlist check")
    require(body.find("if denial is not None:") < run, "a refused path still runs the tool")
    require("presented != enrolled" in body, "claim does not keep the presented registration")
    require('device_id": enrolled' in body or '"device_id": enrolled' in body, "the worker names another registration")
    readonly = between(worker, "_READONLY = ", "def configure_stdio(")
    require("read_file" in readonly and "search_files" in readonly, "the pickup thread lost the read tools")
    require("write_file" not in readonly and "terminal" not in readonly, "the pickup thread runs a later tool")
    require("os.kill" not in worker, "the worker probes liveness with os.kill")
    require("recover_from_checkpoint" in worker, "the worker does not adopt background processes on startup")

    outbox = between(read("desktop/result_outbox.py"), "def recover(", "return {")
    require("if not mutating and not retried:" in outbox, "a crashed read is not retried")
    require(outbox.find("if not mutating and not retried:") < outbox.find("LOST_RESULT"), "the second crash runs the read again")

    bound = between(read("backend/app/services/local_action.py"), "def bound_tool_result(", "def _require_proof(")
    require("redact_sensitive_text(body, force=True)" in bound, "a stored result skips the second scrub")

    main = read("desktop/main.js")
    require("function pythonExecutable()" in main, "the worker launcher is hardcoded")
    require("desktop.tool_worker" in main and "desktop.confirm_local" not in main, "confirm_local is still spawned")


def write_cfg(directory: Path, flags: dict[str, bool], names: tuple[str, ...]) -> Path:
    lines = ["SPECIFICATION Spec", "CONSTANT"]
    for name in FLAGS:
        lines.append(f"  {name} = {'TRUE' if flags[name] else 'FALSE'}")
    lines.append("CONSTRAINT Bound")
    for name in names:
        lines.append(f"INVARIANT {name}")
    lines.append("")
    path = directory / "FileReadSearch.cfg"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run_tlc(flags: dict[str, bool], names: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    if shutil.which("java") is None:
        fail_model("java is not on PATH")
    with tempfile.TemporaryDirectory(prefix="bt-file-read-search-tlc-") as tmp:
        meta = Path(tmp)
        shutil.copy(SPEC_DIR / "FileReadSearch.tla", meta / "FileReadSearch.tla")
        cfg = write_cfg(meta, flags, names)
        return subprocess.run(
            [
                "java",
                "-XX:+UseParallelGC",
                "-cp",
                str(jar_path()),
                "tlc2.TLC",
                "-workers",
                "1",
                "-nowarning",
                "-config",
                str(cfg),
                "-metadir",
                str(meta),
                "FileReadSearch.tla",
            ],
            cwd=meta,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the file read and search pickup.")
    parser.add_argument("--break-card", action="store_true")
    parser.add_argument("--break-retry", action="store_true")
    parser.add_argument("--break-guard", action="store_true")
    parser.add_argument("--break-empty", action="store_true")
    args = parser.parse_args()
    flags = {
        "breakCard": args.break_card,
        "breakRetry": args.break_retry,
        "breakGuard": args.break_guard,
        "breakEmpty": args.break_empty,
    }
    if sum(1 for value in flags.values() if value) > 1:
        fail_model("pass only one break flag")
    anchors()
    expected = {
        "breakCard": "QuietContainedRead",
        "breakRetry": "QuietContainedRead",
        "breakGuard": "QuietContainedRead",
        "breakEmpty": "QuietContainedRead",
    }
    active = next((name for name, enabled in flags.items() if enabled), None)
    names = ("TypeOK", expected[active]) if active else HELD
    result = run_tlc(flags, names)
    output = (result.stdout or "") + (result.stderr or "")
    print(output)
    if active:
        if "QuietContainedRead" not in output or "No error has been found" in output:
            fail_model("the broken model did not violate QuietContainedRead")
        raise SystemExit(1)
    if result.returncode != 0 or "No error has been found" not in output:
        fail_model("the held run failed")


if __name__ == "__main__":
    main()
