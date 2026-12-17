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
    "DeviceAffinity",
    "MutatingSingleExecution",
    "ReadOnlyAtMostOneRetry",
    "NoFabricatedOutput",
)

FLAGS = ("breakAffinity", "breakDouble", "breakRetry", "breakFabricate")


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
    job = read("backend/app/tasks/job_body.py")
    reject = between(job, "def _reject_uninvoked(", "def _invoke(")
    legacy = reject.find('if legacy_desktop(row.name):')
    missing = reject.find('return "缺少设备，未打开。"')
    package = reject.find("if is_package_tool(row.name):")
    empty = reject.find("if not list_devices(db, user_id=user_id):")
    unavailable = reject.find('return "当前无法执行。"')
    require(0 <= legacy < missing < package < empty < unavailable, "the new-tool device check replaced the old one")
    require("len(" not in reject[package:unavailable], "more than one live registration refuses the call")
    one = between(job, "def _one_pass(", "def _stored(")
    park = one.find("return park_readonly(")
    begin = one.find("begin_read(")
    leave = one.find("return leave_for_desktop(")
    require(0 <= park < begin, "a package read reaches begin_read")
    require(one.find("open_cards(") > one.find("if claim_call("), "the confirm card opens before the claim decision")
    require(leave > one.find("open_cards("), "a parked read does not leave the job waiting")

    parts = between(read("backend/app/services/schedule_confirm.py"), "def write_parts(", "def write_fingerprint(")
    branch = parts.find("if is_package_tool(action) and not legacy_desktop(action):")
    legacy_parts = parts.find("if is_package_tool(action):")
    require(0 <= branch < legacy_parts, "a new package tool still requires local_target")
    require('return {"arguments": _canonical_arguments(body)}' in parts[branch:legacy_parts], "the fingerprint is not the canonical arguments")

    local = read("backend/app/services/local_action.py")
    commit = between(local, "def commit_package(", "def finish_package(")
    require('kind = "finished" if claim.status == "written" else "already_armed"' in commit, "a repeat commit returns armed")
    require("claim.device_id != device_id" in commit, "a repeat commit ignores the bound device")
    finish = between(local, "def finish_package(", "def finish_local(")
    require("claim.result_text = bound_tool_result(tool_result)" in finish, "finish does not keep the desktop result")
    require('claim.status == "written"' in finish, "a repeat finish is not idempotent")

    loop = read("backend/app/services/loop_round.py")
    require("(CallState.AWAITING_DESKTOP, LoopEvent.SAVE_RESULT): CallState.RESULT" in loop, "a desktop result has no edge")
    require("(CallState.PENDING, LoopEvent.PARK_DESKTOP): CallState.AWAITING_DESKTOP" in loop, "a read cannot park")
    note = between(loop, "def note_unknown(", "def _owner_gone(")
    require("if is_package_tool(call_row.name):" in note, "note_unknown fabricates a package result")
    stored = between(loop, "def _desktop_result_text(", "def _visible(")
    require("claim.result_text is not None" in stored and 'return f"已写入：{request_id}"' in stored, "a missing legacy marker changed")
    require(stored.find("claim.result_text is not None") < stored.find('return f"已写入：{request_id}"'), "the legacy marker is preferred over the stored result")
    card = between(loop, "def _card_body(", "def _desktop_result_text(")
    new_card = card.find("if is_package_tool(action) and not legacy_desktop(action):")
    old_card = card.find("elif is_package_tool(action):")
    require("device_id" not in card[new_card:old_card], "the new card names a device")
    require('"fingerprint"' in card[new_card:old_card] and '"summary"' in card[new_card:old_card], "the new card has no summary")
    require('"device_id": device_id' in card[old_card:], "the old card dropped its device")

    work = read("backend/app/services/desktop_work.py")
    claim = between(work, "def claim_work(", "def reconcile_work(")
    require('item.device_id = int(proof.device_id)' in claim, "claim does not bind the presented registration")
    reconcile = between(work, "def reconcile_work(", "def _all_terminal(")
    require('item.status = "queued"' in reconcile and "item.device_id = None" in reconcile, "a lost claim stays claimed")
    repair = between(work, "def repair_desktop_work(", "if changed == 0 and not job.continuation_due:")
    require("item.result_text if item.result_text is not None else UNAVAILABLE" in repair, "repair invents a success")

    resume = read("backend/app/services/resume.py")
    reserve = between(resume, "_RESERVE_RESOURCE = ", "_ADOPT = ")
    require("status = 'waiting_resource'" in reserve, "a finished read cannot wake the job")
    require("desktop_work_items" in reserve and "'queued', 'claimed'" in reserve, "any waiting_resource job is dispatched")

    outbox = read("desktop/result_outbox.py")
    recover = between(outbox, "def recover(", "return {")
    require('if not mutating and not retried:' in recover, "a read is not retried")
    require("LOST_RESULT" in recover, "a second crash retries the write")
    require(recover.find("if not mutating and not retried:") < recover.find("LOST_RESULT"), "the lost result is sent before the one retry")


def write_cfg(directory: Path, flags: dict[str, bool], names: tuple[str, ...]) -> Path:
    lines = ["SPECIFICATION Spec", "CONSTANT"]
    for name in FLAGS:
        lines.append(f"  {name} = {'TRUE' if flags[name] else 'FALSE'}")
    for name in names:
        lines.append(f"INVARIANT {name}")
    lines.append("")
    path = directory / "BtIoProtocol.cfg"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run_tlc(flags: dict[str, bool], names: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    if shutil.which("java") is None:
        fail_model("java is not on PATH")
    with tempfile.TemporaryDirectory(prefix="bt-io-protocol-tlc-") as tmp:
        meta = Path(tmp)
        shutil.copy(SPEC_DIR / "BtIoProtocol.tla", meta / "BtIoProtocol.tla")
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
                "BtIoProtocol.tla",
            ],
            cwd=meta,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the desktop tool result protocol.")
    parser.add_argument("--break-affinity", action="store_true")
    parser.add_argument("--break-double", action="store_true")
    parser.add_argument("--break-retry", action="store_true")
    parser.add_argument("--break-fabricate", action="store_true")
    args = parser.parse_args()
    flags = {
        "breakAffinity": args.break_affinity,
        "breakDouble": args.break_double,
        "breakRetry": args.break_retry,
        "breakFabricate": args.break_fabricate,
    }
    if sum(1 for value in flags.values() if value) > 1:
        fail_model("pass only one break flag")
    anchors()
    expected = {
        "breakAffinity": "DeviceAffinity",
        "breakDouble": "MutatingSingleExecution",
        "breakRetry": "ReadOnlyAtMostOneRetry",
        "breakFabricate": "NoFabricatedOutput",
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
