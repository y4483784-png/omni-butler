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


def hermes_home_key(path: str | Path | None = None) -> str:
    if path:
        return str(path)
    return str(get_hermes_home())


def display_hermes_home(home: Path | None = None) -> str:
    if home is None:
        home = get_hermes_home()
    try:
        return "~/" + home.relative_to(Path.home()).as_posix()
    except ValueError:
        return str(home)


def get_process_hermes_home() -> Path:
    return get_hermes_home()


def apply_subprocess_home_env(env: dict) -> None:
    real_home = get_real_home(env)
    if real_home:
        env["HERMES_REAL_HOME"] = real_home
    home = get_subprocess_home(env)
    if home:
        env["HOME"] = home


def get_subprocess_home(env: dict[str, str] | None = None) -> str | None:
    del env
    return str(Path.home())


def get_real_home(env: dict[str, str] | None = None) -> str:
    del env
    return str(Path.home())


def get_default_hermes_root(*, home: str | Path | None = None) -> Path:
    if home:
        return Path(home)
    return get_hermes_home()


def assert_named_profile_home_live(path: str | Path) -> Path | None:
    home = named_profile_home(path)
    if home is not None and not home.exists():
        raise FileNotFoundError(f"Named profile home does not exist: {home}")
    return home


def named_profile_home(path: str | Path) -> Path | None:
    del path
    return None


def project_venv_dir(project_root) -> Path | None:
    del project_root
    return None


def get_hermes_home_override() -> str | None:
    return None


def profile_name_for_home(path: str | Path | None) -> str | None:
    """The desktop worker has one home. A path that is that home is the default profile."""
    if path is None or not str(path).strip():
        return None
    try:
        current = Path(path).expanduser()
        home = get_hermes_home()
        if current == home or current.resolve() == home.resolve():
            return "default"
    except (OSError, RuntimeError, ValueError):
        return None
    return None


def _profile_home_path(env: dict[str, str] | None = None) -> str | None:
    del env
    return None


_PINNED_HOME: Path | None = None


def process_hermes_home_is_pinned() -> bool:
    return _PINNED_HOME is not None


def pin_process_hermes_home(path: str | Path | None) -> None:
    global _PINNED_HOME
    _PINNED_HOME = None if path is None else Path(path)


def get_routing_process_hermes_home() -> Path:
    return _PINNED_HOME or get_hermes_home()


def mkdir_under_hermes_home(path: str | Path) -> Path:
    target = Path(path)
    from hermes_dir_acl import make_user_dir

    make_user_dir(target, parents=True, exist_ok=True)
    return target
