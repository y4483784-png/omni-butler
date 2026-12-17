#!/usr/bin/env python3

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from verification.tlc_jar import fail, jar_path

HERE = Path(__file__).resolve().parent
SPEC = HERE / "ProcessLifecycle.tla"
HELD = (
    "TypeOK",
    "NonPtySurvivesWorkerCrash",
    "NonPtyOutputPersistedFromStart",
    "StdinRequiresLivePty",
    "NoPidReuseKill",
)
FLAGS = ("BreakLog", "BreakStdin", "BreakReuse")


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def between(text: str, start: str, end: str) -> str:
    begin = text.find(start)
    stop = text.find(end, begin + len(start))
    if begin < 0 or stop < 0:
        fail(f"anchor missing: {start!r} .. {end!r}")
    return text[begin:stop]


def require(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


def anchors() -> None:
    worker = read("desktop/tool_worker.py")
    require("recover_from_checkpoint()" in worker, "the worker does not adopt processes on startup")
    require("is_worker_process() = True" not in worker and "is_worker_process = True" not in worker, "PTY was turned off")
    require("os.kill" not in worker, "the worker probes liveness with os.kill")
    require('force": True' in worker or "force=True" in worker, "terminal skips the hard floor")

    registry = read("packages/hermes_basic_tools/vendor/terminal_backends/process_registry.py")
    pty = registry.find("if use_pty and log is None:")
    pipe = registry.find("log = directory / f\"{session.id}.log\"", pty)
    require(pty >= 0 and pipe > pty, "a non-PTY command does not open its log after the PTY attempt")
    pipe_body = between(registry, "log = directory / f\"{session.id}.log\"", "def adopt_local")
    require("popen_detached" in pipe_body, "a persistent pipe task does not use popen_detached")
    require("windows_hide_flags" not in pipe_body, "a persistent pipe task still passes windows_hide_flags")
    require("append_pty_sidecar" in registry, "a live PTY does not keep a sidecar")
    sidecar = read("packages/hermes_basic_tools/vendor/terminal_backends/process_registry_output_log.py")
    sidecar_body = sidecar[sidecar.find("def append_pty_sidecar") :]
    require("session.output_log =" not in sidecar_body, "the PTY sidecar is stored as the recovery log")

    reason = read("packages/hermes_basic_tools/vendor/tools/process_registry_stdin.py")
    require("is_worker_process()" in reason, "the isolated-worker sentence is unconditional")
    compat = read("packages/hermes_basic_tools/vendor/hermes_cli/_subprocess_compat.py")
    body = between(compat, "def pid_exists_stdlib", "\ndef ")
    code = "\n".join(line for line in body.splitlines() if not line.strip().startswith("#"))
    require("os.kill(pid, 0)" not in code, "liveness uses os.kill(pid, 0)")
    require('os.path.isdir(f"/proc/{pid}")' in body or "os.path.isdir(f'/proc/{pid}')" in body, "Linux liveness left /proc")

    main = read("desktop/main.js")
    require("desktop.confirm_local" not in main, "confirm_local is still spawned")
    actions = read("desktop/actions.js")
    require("terminal" in actions and "process_manage" in actions, "the confirm card omits the new tools")
    require(not (ROOT / "desktop" / "confirm_local.py").exists(), "confirm_local.py is still in the tree")


def write_cfg(directory: Path, flags: dict[str, bool], names: tuple[str, ...]) -> Path:
    lines = ["SPECIFICATION Spec", "CONSTANT"]
    for name in FLAGS:
        lines.append(f"  {name} = {'TRUE' if flags[name] else 'FALSE'}")
    for name in names:
        lines.append(f"INVARIANT {name}")
    path = directory / "ProcessLifecycle.cfg"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run_tlc(flags: dict[str, bool], names: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory(prefix="process-lifecycle-") as tmp:
        folder = Path(tmp)
        spec = folder / "ProcessLifecycle.tla"
        shutil.copy(SPEC, spec)
        cfg = write_cfg(folder, flags, names)
        return subprocess.run(
            ["java", "-cp", str(jar_path()), "tlc2.TLC", "ProcessLifecycle.tla", "-config", str(cfg), "-workers", "1"],
            cwd=folder,
            capture_output=True,
            text=True,
            check=False,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Check background process lifetime.")
    parser.add_argument("--break-log", action="store_true")
    parser.add_argument("--break-stdin", action="store_true")
    parser.add_argument("--break-reuse", action="store_true")
    args = parser.parse_args()
    flags = {
        "BreakLog": args.break_log,
        "BreakStdin": args.break_stdin,
        "BreakReuse": args.break_reuse,
    }
    if sum(1 for value in flags.values() if value) > 1:
        fail("pass only one break flag")
    anchors()
    result = run_tlc(flags, HELD)
    output = (result.stdout or "") + (result.stderr or "")
    print(output)
    active = next((name for name, enabled in flags.items() if enabled), None)
    expected = {
        "BreakLog": "NonPtyOutputPersistedFromStart",
        "BreakStdin": "StdinRequiresLivePty",
        "BreakReuse": "NoPidReuseKill",
    }
    if active:
        label = expected[active]
        if label not in output or "No error has been found" in output:
            fail(f"the broken model did not violate {label}")
        raise SystemExit(1)
    if result.returncode != 0 or "No error has been found" not in output:
        fail("the held run failed")


if __name__ == "__main__":
    main()
