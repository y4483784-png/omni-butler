#!/usr/bin/env python3
"""Build the Python 3.11 onedir omni-runtime used by the Windows desktop package."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


DESKTOP = Path(__file__).resolve().parents[1]
REPO = DESKTOP.parent
SPEC = DESKTOP / "pyinstaller" / "omni_runtime.spec"
REQUIREMENTS = REPO / "backend" / "requirements-desktop.txt"
DIST = DESKTOP / "dist"
WORK = DESKTOP / "build" / "pyinstaller"
RUNTIME_DIR = DIST / "omni-runtime"


def require_python_311() -> None:
    if sys.version_info[:2] != (3, 11):
        raise SystemExit(
            f"Python 3.11 is required to build omni-runtime, found {sys.version.split()[0]}"
        )


def run(command: list[str], cwd: Path) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def main() -> None:
    require_python_311()
    if not SPEC.is_file():
        raise SystemExit(f"missing spec: {SPEC}")
    if not REQUIREMENTS.is_file():
        raise SystemExit(f"missing requirements: {REQUIREMENTS}")

    run([sys.executable, "-m", "pip", "install", "--upgrade", "pip"], REPO)
    run([sys.executable, "-m", "pip", "install", "-r", str(REQUIREMENTS), "pyinstaller>=6.0,<7"], REPO)

    if RUNTIME_DIR.exists():
        shutil.rmtree(RUNTIME_DIR)
    WORK.mkdir(parents=True, exist_ok=True)
    DIST.mkdir(parents=True, exist_ok=True)

    run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--distpath",
            str(DIST),
            "--workpath",
            str(WORK),
            str(SPEC),
        ],
        DESKTOP,
    )

    exe_name = "omni-runtime.exe" if os.name == "nt" else "omni-runtime"
    exe = RUNTIME_DIR / exe_name
    if not exe.is_file():
        raise SystemExit(f"PyInstaller did not produce {exe}")
    print(f"runtime ready: {exe}")


if __name__ == "__main__":
    main()
