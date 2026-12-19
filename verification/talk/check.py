#!/usr/bin/env python3

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NoReturn

ROOT = Path(__file__).resolve().parents[2]
SPEC_DIR = Path(__file__).resolve().parent
INBOX = ROOT / "backend" / "app" / "services" / "session_inbox.py"
CHAT = ROOT / "backend" / "app" / "api" / "chat.py"
JOB = ROOT / "backend" / "app" / "tasks" / "job_body.py"
sys.path.insert(0, str(ROOT))
from verification.tlc_jar import jar_path

HELD = (
    "TypeOK",
    "SteerTakenAtStepBoundary",
    "FollowupOnlyWhenLoopWouldStop",
    "HardStopWithdrawsUnconsumedSteer",
)

BREAKS = {
    "break_followup_mid_step": ("breakFollowupMidStep", "FollowupOnlyWhenLoopWouldStop"),
    "break_stop_keeps_steer": ("breakStopKeepsSteer", "HardStopWithdrawsUnconsumedSteer"),
}


def fail_model(message: str) -> NoReturn:
    print(f"modeling error: {message}", file=sys.stderr)
    raise SystemExit(2)


def require(condition: bool, message: str) -> None:
    if not condition:
        fail_model(message)


def anchors() -> None:
    inbox = INBOX.read_text(encoding="utf-8")
    chat = CHAT.read_text(encoding="utf-8")
    job = JOB.read_text(encoding="utf-8")
    require("def enqueue_steer(" in inbox, "session_inbox.py no longer writes steer rows")
    require("def plan(" in inbox, "session_inbox.py no longer plans inbox reach")
    require("def withdraw_pending_steers(" in inbox, "session_inbox.py no longer withdraws steers")
    require("enqueue_steer(" in chat, "chat.py no longer writes a steer inbox row")
    require("kind=followup" not in chat, "chat.py writes a followup inbox row")
    require("classify_message" not in chat, "chat.py still classifies talk")
    require("run_agent_workflow" not in chat, "chat.py still runs the foreground workflow")
    require("_promote_inbox" in job, "job_body.py no longer promotes inbox rows")
    require("withdraw_pending_steers" in chat, "chat stop no longer withdraws pending steers")


def write_cfg(directory: Path, flags: dict[str, bool]) -> Path:
    lines = ["SPECIFICATION Spec", "CONSTANT"]
    for name, (constant, _label) in BREAKS.items():
        lines.append(f"  {constant} = {'TRUE' if flags[name] else 'FALSE'}")
    for name in HELD:
        lines.append(f"INVARIANT {name}")
    lines.append("")
    path = directory / "Talk.cfg"
    path.write_text("\n".join(line for line in lines if line is not None), encoding="utf-8")
    return path


def run_tlc(flags: dict[str, bool]) -> subprocess.CompletedProcess[str]:
    if shutil.which("java") is None:
        fail_model("java is not on PATH. Install a JDK 21 and rerun.")
    with tempfile.TemporaryDirectory(prefix="talk-tlc-") as tmp:
        meta = Path(tmp)
        cfg = write_cfg(meta, flags)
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
                "Talk.tla",
            ],
            cwd=SPEC_DIR,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )


def violated(output: str) -> list[str]:
    return re.findall(r"Invariant (\w+) is violated", output)


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the inbox talk model.")
    parser.add_argument("--break-followup-mid-step", action="store_true")
    parser.add_argument("--break-stop-keeps-steer", action="store_true")
    args = parser.parse_args()
    flags = {
        "break_followup_mid_step": bool(args.break_followup_mid_step),
        "break_stop_keeps_steer": bool(args.break_stop_keeps_steer),
    }
    chosen = [name for name, enabled in flags.items() if enabled]
    if len(chosen) > 1:
        fail_model("pass only one break flag")
    anchors()
    try:
        result = run_tlc(flags)
    except subprocess.TimeoutExpired:
        fail_model("TLC timed out")
    output = f"{result.stdout}\n{result.stderr}"
    if "Deadlock reached" in output:
        print(output)
        fail_model("TLC deadlocked.")
    broken = violated(output)
    if chosen:
        expected = BREAKS[chosen[0]][1]
        if expected not in broken:
            print(output)
            fail_model(f"expected TLC to violate {expected}")
        print("violated: " + ", ".join(broken))
        raise SystemExit(1)
    if result.returncode != 0 and not broken and "No error has been found" not in output:
        print(output)
        fail_model(f"TLC exited {result.returncode} without a property violation.")
    if broken:
        print(output)
        print("violated: " + ", ".join(broken))
        raise SystemExit(1)
    print("Talk holds " + ", ".join(HELD) + ".")
    raise SystemExit(0)


if __name__ == "__main__":
    main()
