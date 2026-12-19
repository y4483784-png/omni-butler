#!/usr/bin/env python3

from __future__ import annotations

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
    "DisconnectDoesNotStopJob",
    "ReservationThenAdopt",
    "PublishCrashRecovers",
    "LiveHolderNotReclaimed",
    "CallsSavedBeforeModel",
    "ArmedWriteNotSent",
    "StaleEpochDropped",
    "CommitOrderedCursor",
)

BELL_HELD = (
    "TypeOK",
    "DoorbellAccounted",
)


def fail_model(message: str) -> NoReturn:
    print(f"modeling error: {message}", file=sys.stderr)
    raise SystemExit(2)


def require(condition: bool, message: str) -> None:
    if not condition:
        fail_model(message)


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def between(text: str, start: str, end: str) -> str:
    at = text.find(start)
    require(at != -1, f"missing {start}")
    stop = text.find(end, at + len(start))
    require(stop != -1, f"missing {end}")
    return text[at:stop]


def anchors() -> None:
    resume = read("backend/app/services/resume.py")
    require("AND exec_token IS NULL" in resume, "reserve no longer requires a null exec token")
    require("SET exec_token = :worker" in resume, "adopt no longer sets exec_token")
    require("continuation_due = false" in resume, "adopt no longer clears continuation_due")
    require("dispatch_token = :token" in resume, "reserve no longer stores a dispatch token")
    sessions = read("backend/app/api/sessions.py")
    events = between(sessions, "def get_events(", "def rename(")
    require("events_after" in events, "events route does not read by seq")
    require("task_run.stop" not in events, "events route stops a job")
    jobs = between(sessions, "def get_jobs(", "def get_events(")
    require("read_snapshot" in jobs, "jobs route does not take the cursor lock")
    snapshot = between(resume, "def read_snapshot(", "def events_after(")
    require('"cursor": published_seq' in snapshot, "jobs cursor is not published_seq")
    require("max(" not in snapshot, "jobs cursor uses a max id")
    doorbell = read("backend/app/services/session_doorbell.py")
    require("def ring(" in doorbell, "session_doorbell.py no longer has ring")
    require("def claim_and_take(" in doorbell, "session_doorbell.py no longer has claim_and_take")
    require("def take(" in doorbell, "session_doorbell.py no longer has take")
    resume = read("backend/app/services/resume.py")
    require("claim_and_take" in resume, "dispatch_task no longer claims the doorbell")
    chat = read("backend/app/api/chat.py")
    require("if await request.is_disconnected():" in chat, "chat.py no longer watches SSE disconnect")
    disconnect = chat[chat.find("if await request.is_disconnected():") :]
    require("return" in disconnect[:80], "SSE disconnect no longer leaves the session loop running")
    require("task_run.stop" not in disconnect[:80], "SSE disconnect still stops the session loop")


FLAGS = {
    "--stop-on-disconnect": ("allowDisconnectStop", "DisconnectDoesNotStopJob"),
    "--hold-without-reserve": ("allowHoldEarly", "ReservationThenAdopt"),
    "--publish-during-crash": ("allowPublishCrash", "PublishCrashRecovers"),
    "--reclaim-live": ("allowReclaim", "LiveHolderNotReclaimed"),
    "--model-before-calls": ("allowEarlyModel", "CallsSavedBeforeModel"),
    "--allow-resend": ("allowResend", "ArmedWriteNotSent"),
    "--allow-stale": ("allowStale", "StaleEpochDropped"),
    "--allow-dirty": ("allowDirty", "CommitOrderedCursor"),
    "--drop-recover": ("allowRecover", "LiveRecovery"),
    "--drop-rering": ("allowDropRering", "DoorbellAccounted"),
}

CONSTANTS = (
    "allowDisconnectStop",
    "allowHoldEarly",
    "allowPublishCrash",
    "allowReclaim",
    "allowEarlyModel",
    "allowResend",
    "allowStale",
    "allowDirty",
    "allowRecover",
    "allowDropRering",
)


def write_cfg(directory: Path, broken: str | None, spec: str) -> Path:
    values = {name: "FALSE" for name in CONSTANTS}
    values["allowRecover"] = "TRUE"
    if broken is not None:
        name, _expected = FLAGS[broken]
        values[name] = "FALSE" if name == "allowRecover" else "TRUE"
    lines = ["CONSTANTS"]
    for name in CONSTANTS:
        lines.append(f"{name} = {values[name]}")
    lines.append(f"SPECIFICATION {spec}")
    held = BELL_HELD if spec == "BellSpec" else HELD
    for name in held:
        lines.append(f"INVARIANT {name}")
    if spec == "BellSpec":
        lines.append("PROPERTY RingingUnclaimedEventuallyDispatches")
        lines.append("PROPERTY ReringDuringDrainIsNeverLost")
        lines.append("CHECK_DEADLOCK FALSE")
    else:
        lines.append("PROPERTY LiveRecovery")
    lines.append("")
    path = directory / "Resume.cfg"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run_tlc_once(meta: Path, broken: str | None, spec: str) -> subprocess.CompletedProcess[str]:
    cfg = write_cfg(meta, broken, spec)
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
            str(meta / spec),
            "Resume.tla",
        ],
        cwd=meta,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def run_tlc(broken: str | None) -> subprocess.CompletedProcess[str]:
    if shutil.which("java") is None:
        fail_model("java is not on PATH")
    with tempfile.TemporaryDirectory(prefix="resume-tlc-") as tmp:
        meta = Path(tmp)
        shutil.copy(SPEC_DIR / "Resume.tla", meta / "Resume.tla")
        specs = ("BellSpec",) if broken == "--drop-rering" else ("JobSpec", "BellSpec")
        outputs: list[str] = []
        last: subprocess.CompletedProcess[str] | None = None
        for spec in specs:
            last = run_tlc_once(meta, broken, spec)
            outputs.append(f"{last.stdout}\n{last.stderr}")
            if last.returncode != 0 and "No error has been found" not in outputs[-1]:
                break
        assert last is not None
        return subprocess.CompletedProcess(
            last.args,
            last.returncode,
            "\n".join(outputs),
            "",
        )


def violated_names(output: str) -> list[str]:
    import re

    found = re.findall(r"Invariant (\w+) is violated", output)
    if re.search(r"Temporal property LiveRecovery was violated", output):
        found.append("LiveRecovery")
    if re.search(r"Temporal property RingingUnclaimedEventuallyDispatches was violated", output):
        found.append("RingingUnclaimedEventuallyDispatches")
    if re.search(r"Temporal property ReringDuringDrainIsNeverLost was violated", output):
        found.append("ReringDuringDrainIsNeverLost")
    return found


def main() -> None:
    chosen = [arg for arg in sys.argv[1:] if arg in FLAGS]
    if len(chosen) > 1:
        fail_model("pass one break flag")
    broken = chosen[0] if chosen else None
    anchors()
    try:
        result = run_tlc(broken)
    except subprocess.TimeoutExpired:
        fail_model("TLC timed out")
    output = f"{result.stdout}\n{result.stderr}"
    if "Deadlock reached" in output:
        print(output)
        fail_model("TLC deadlocked.")
    names = violated_names(output)
    if broken is None:
        if result.returncode != 0 and not names and "No error has been found" not in output:
            print(output)
            fail_model(f"TLC exited {result.returncode} without a property violation.")
        if names:
            print(output)
            print("violated: " + ", ".join(names))
            raise SystemExit(1)
        print(
            "Resume holds "
            + ", ".join(HELD)
            + " and LiveRecovery, RingingUnclaimedEventuallyDispatches, ReringDuringDrainIsNeverLost."
        )
        raise SystemExit(0)
    expected = FLAGS[broken][1]
    if expected not in names:
        print(output)
        fail_model(f"{broken} did not violate {expected}.")
    print(f"{broken} violates {expected}.")
    raise SystemExit(0)


if __name__ == "__main__":
    main()
