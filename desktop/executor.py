from __future__ import annotations

import subprocess


def perform(license: object, *, open_file, run_program, enrolled_device_id: int) -> bool:
    if not isinstance(license, dict) or license.get("kind") != "armed":
        return False
    if license.get("device_id") != enrolled_device_id:
        return False
    del open_file, run_program
    return False


def run_argv(program: str, args: tuple[str, ...] | list[str]) -> None:
    subprocess.run([program, *args], shell=False, check=False)
