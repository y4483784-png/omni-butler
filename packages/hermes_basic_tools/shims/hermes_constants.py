from __future__ import annotations

import os
from pathlib import Path


def get_hermes_home() -> Path:
    override = os.environ.get("OMNI_DESKTOP_STATE", "").strip()
    if override:
        return Path(override)
    return Path.home() / ".omni-butler" / "desktop-state"


def get_hermes_dir() -> Path:
    return get_hermes_home()


def hermes_home_key() -> str:
    return str(get_hermes_home())


def display_hermes_home(home: Path | None = None) -> str:
    if home is None:
        home = get_hermes_home()
    try:
        return "~/" + home.relative_to(Path.home()).as_posix()
    except ValueError:
        return str(home)


def mkdir_under_hermes_home(path: str | Path) -> Path:
    target = Path(path)
    from hermes_dir_acl import make_user_dir

    make_user_dir(target, parents=True, exist_ok=True)
    return target
