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

HELD = (
    "TypeOK",
    "BridgeHidden",
    "NoClaimOnRefusal",
    "ConfirmDoesNotRun",
    "ReadStillRuns",
)

FLAGS = ("breakBridge", "breakRefusal", "breakConfirm", "breakRead")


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
    register = between(registry, "def register(", "def ensure_builtin_tools")
    require(
        'if row.name in _BASIC and row.visibility != "always":' in register,
        "a basic tool can be registered as deferred",
    )
    require('raise ValueError(f"{row.name} stays visible")' in register, "the deferred basic tool has no refusal")
    get_tool = between(registry, "def get_tool(", "def all_tools")
    require("row.execute is None" in get_tool and "return None" in get_tool, "a package row is executable")
    bridge = between(registry, "def bridge_tool_defs(", "def ensure_hermes_path")
    require(
        bridge.find("if deferred_count() == 0:") < bridge.find("return []") < bridge.find("TOOL_SEARCH_NAME"),
        "bridge names are listed while nothing is deferred",
    )
    dispatch = between(registry, "def dispatch_refusal(", "def _schema_refusal")
    pre = dispatch.find("pre_dispatch_refusal")
    never = dispatch.find('if row.confirm == "never" and row.runner != "package":')
    schema = dispatch.find("return _schema_refusal")
    require(0 <= pre < never < schema, "schema refusal runs on a confirm=never server tool")
    require("return None" in dispatch[never:schema], "a server read is refused before it can run")
    needs = between(registry, "def needs_confirm(", "def model_name_for")
    require('if row.confirm == "always":' in needs and "return True" in needs, "an always-confirm row can skip the card")
    require("execute" not in needs, "needs_confirm calls execute")

    loop = read("backend/app/services/loop_round.py")
    require("CONFIRM_ONLY" not in loop, "confirm names are still a hardcoded set")
    require(
        "(CallState.PENDING, LoopEvent.SAVE_RESULT): CallState.RESULT" in loop,
        "a refusal cannot be stored as a result",
    )
    tools = between(loop, "def job_tools(", "def claim_call(")
    require("del constitution" in tools, "job_tools still reads the constitution tool list")
    require("model_rows(web_constraint)" in tools, "job_tools does not walk the table")
    require(
        tools.find("model_rows(web_constraint)") < tools.find("listed.extend(bridge_tool_defs())"),
        "bridge names are not appended after the table",
    )
    stored = between(loop, "def record_dispatch_result(", "def _deny_web(")
    require("state=CallState.RESULT.value" in stored, "the refusal is not stored as a result")
    require("LoopEvent.SAVE_RESULT" in stored, "the refusal does not take the result edge")
    require("open_cards" not in stored and "ScheduleConfirm" not in stored, "the refusal opens a confirm claim")

    job = read("backend/app/tasks/job_body.py")
    one = between(job, "def _one_pass(", "def _stored(")
    marks = (
        "dispatch_refusal(",
        "record_dispatch_result(",
        "_reject_uninvoked(",
        "if claim_call(",
        "begin_read(",
        "_invoke(",
    )
    positions = [one.find(mark) for mark in marks]
    require(all(pos >= 0 for pos in positions), "a dispatch step is missing from _one_pass")
    require(positions == sorted(positions) and len(set(positions)) == len(positions), "refusal is not before the claim and the invoke")
    require(one.find("open_cards(") > positions[3], "the confirm card is opened before the claim decision")

    local = read("backend/app/services/local_action.py")
    derived = between(local, "def _local_actions(", "LOCAL_ACTIONS = ")
    require("package_action_names()" in derived, "LOCAL_ACTIONS is not read from the table")


def write_cfg(directory: Path, flags: dict[str, bool], names: tuple[str, ...]) -> Path:
    lines = ["SPECIFICATION Spec", "CONSTANT"]
    for name in FLAGS:
        lines.append(f"  {name} = {'TRUE' if flags[name] else 'FALSE'}")
    for name in names:
        lines.append(f"INVARIANT {name}")
    lines.append("")
    path = directory / "BtRegistry.cfg"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run_tlc(flags: dict[str, bool], names: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    if shutil.which("java") is None:
        fail_model("java is not on PATH")
    with tempfile.TemporaryDirectory(prefix="bt-registry-tlc-") as tmp:
        meta = Path(tmp)
        shutil.copy(SPEC_DIR / "BtRegistry.tla", meta / "BtRegistry.tla")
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
                "BtRegistry.tla",
            ],
            cwd=meta,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the single tool table dispatch model.")
    parser.add_argument("--break-bridge", action="store_true")
    parser.add_argument("--break-refusal", action="store_true")
    parser.add_argument("--break-confirm", action="store_true")
    parser.add_argument("--break-read", action="store_true")
    args = parser.parse_args()
    flags = {
        "breakBridge": args.break_bridge,
        "breakRefusal": args.break_refusal,
        "breakConfirm": args.break_confirm,
        "breakRead": args.break_read,
    }
    if sum(1 for value in flags.values() if value) > 1:
        fail_model("pass only one break flag")
    anchors()
    expected = {
        "breakBridge": "BridgeHidden",
        "breakRefusal": "NoClaimOnRefusal",
        "breakConfirm": "ConfirmDoesNotRun",
        "breakRead": "ReadStillRuns",
    }
    active = next((name for name, enabled in flags.items() if enabled), None)
    names = ("TypeOK", expected[active]) if active else HELD
    result = run_tlc(flags, names)
    output = (result.stdout or "") + (result.stderr or "")
    print(output)
    if active:
        label = expected[active]
        if label not in output or "No error has been found" in output:
            fail_model(f"the broken model did not violate {label}")
        raise SystemExit(1)
    if result.returncode != 0 or "No error has been found" not in output:
        fail_model("the held run failed")


if __name__ == "__main__":
    main()
