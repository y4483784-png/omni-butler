#!/usr/bin/env python3

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from verification.tlc_jar import fail, jar_path

HERE = Path(__file__).resolve().parent
SPEC = HERE / "FileWritePatch.tla"
HELD = ("TypeOK", "ConfirmedWrite")
FLAGS = ("breakTwice", "breakCrash", "breakGuard", "breakProtected", "breakDevice")


def fail_model(message: str) -> None:
    fail(message)


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def between(text: str, start: str, end: str) -> str:
    begin = text.find(start)
    stop = text.find(end, begin + len(start))
    if begin < 0 or stop < 0:
        fail_model(f"anchor missing: {start!r} .. {end!r}")
    return text[begin:stop]


def require(condition: bool, message: str) -> None:
    if not condition:
        fail_model(message)


def anchors() -> None:
    worker = read("desktop/tool_worker.py")
    confirmed = between(worker, "def execute_confirmed(", "def confirm_loop(")
    armed = confirmed.find('if kind != "armed"')
    inflight = confirmed.find('"mutating": True')
    guard = confirmed.find("path_guard.refusal(")
    write = confirmed.find("_run_write(")
    require(armed >= 0 and inflight > armed, "a confirm runs before the server arms it")
    require('"channel": "confirm"' in confirmed, "a confirm crash is recovered as a pickup")
    require(guard > inflight and write > guard, "a refused path still writes the file")
    require("device_id" not in between(worker, "def parse_confirm(", "def _run("), "a click can name another computer")

    guard = read("desktop/path_guard.py")
    refusal_at = guard.find("def refusal(")
    require(refusal_at >= 0, "path_guard.refusal is missing")
    refusal = guard[refusal_at:]
    empty = refusal.find("if not roots:")
    require(empty >= 0 and "return None" in refusal[empty:empty + 80], "an empty allowlist refuses an ordinary path")
    require("_collect_v4a_header_paths" in read("desktop/path_guard.py"), "a patch header can leave the allowlist")

    preload = read("desktop/preload.js")
    worker_card = between(preload, "? {", ": {")
    require("device_id" not in worker_card, "a write card still sends a device id")
    require("write_file" in read("desktop/actions.js") and "patch" in read("desktop/actions.js"), "write confirm actions are missing")
    main = read("desktop/main.js")
    handler = main.find('ipcMain.handle("desktop-confirm"')
    require(
        handler >= 0
        and main.find("confirmViaWorker(parsed)", handler) < main.find('runPackage(["confirm"]', handler),
        "a write click still spawns confirm_local",
    )
    require("desktop.confirm_local" in main, "desktop.run no longer confirms through confirm_local")

    registry = read("backend/app/agents/tools/registry.py")
    require(
        "write_file" not in registry.split("def _install_read_rows(")[1].split("def _calendar_needs_confirm(")[0],
        "write_file was registered as a read",
    )
    require('"terminal"' not in between(registry, "def _install_write_rows(", "def get_row("), "terminal was registered with the writes")


def write_cfg(directory: Path, flags: dict[str, bool], names: tuple[str, ...]) -> Path:
    lines = ["SPECIFICATION Spec", "CONSTANT"]
    for name in FLAGS:
        lines.append(f"  {name} = {'TRUE' if flags[name] else 'FALSE'}")
    for name in names:
        lines.append(f"INVARIANT {name}")
    path = directory / "FileWritePatch.cfg"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run_tlc(flags: dict[str, bool], names: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory(prefix="bt-file-write-patch-") as tmp:
        cfg = write_cfg(Path(tmp), flags, names)
        return subprocess.run(
            ["java", "-cp", str(jar_path()), "tlc2.TLC", str(SPEC), "-config", str(cfg), "-workers", "1"],
            cwd=tmp,
            capture_output=True,
            text=True,
            check=False,
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--break-twice", action="store_true")
    parser.add_argument("--break-crash", action="store_true")
    parser.add_argument("--break-guard", action="store_true")
    parser.add_argument("--break-protected", action="store_true")
    parser.add_argument("--break-device", action="store_true")
    args = parser.parse_args()
    flags = {
        "breakTwice": args.break_twice,
        "breakCrash": args.break_crash,
        "breakGuard": args.break_guard,
        "breakProtected": args.break_protected,
        "breakDevice": args.break_device,
    }
    if sum(1 for value in flags.values() if value) > 1:
        fail_model("pass only one break flag")
    anchors()
    result = run_tlc(flags, HELD)
    output = (result.stdout or "") + (result.stderr or "")
    print(output)
    active = next((name for name, enabled in flags.items() if enabled), None)
    if active:
        if "ConfirmedWrite" not in output or "No error has been found" in output:
            fail_model("the broken model did not violate ConfirmedWrite")
        raise SystemExit(1)
    if result.returncode != 0 or "No error has been found" not in output:
        fail_model("the held run failed")


if __name__ == "__main__":
    main()
