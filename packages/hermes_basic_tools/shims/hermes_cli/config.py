from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Optional

from hermes_cli.config_defaults import DEFAULT_CONFIG


def get_hermes_home() -> Path:
    from hermes_constants import get_hermes_home as home

    return home()


def get_config_path() -> Path:
    return get_hermes_home() / "config.yaml"


def cfg_get(cfg: Optional[dict[str, Any]], *keys: str, default: Any = None) -> Any:
    node: Any = cfg
    for key in keys:
        if not isinstance(node, dict) or key not in node:
            return default
        node = node[key]
    return node


def split_model_config_default(raw_default: Any) -> tuple[str, str]:
    if isinstance(raw_default, dict):
        provider = str(raw_default.get("provider") or "").strip()
        model = raw_default.get("model") or raw_default.get("default")
        return (str(model or "").strip(), provider)
    return (str(raw_default or "").strip(), "")


def load_config() -> dict[str, Any]:
    return dict(DEFAULT_CONFIG)


def load_config_readonly() -> dict[str, Any]:
    return load_config()


def load_env() -> dict[str, str]:
    return {}


def read_raw_config():
    return {}


OPTIONAL_ENV_VARS: dict = {}
TERMINAL_CONFIG_ENV_MAP: dict = {}
CORE_DECLARED_ENV_NAMES: frozenset = frozenset()
PLATFORM_SECRET_ENV_SUFFIXES = ("_TOKEN", "_SECRET", "_KEY", "_PASSWORD", "_JSON")


def platform_manifest_secret_envs(home=None, source="user", *, strict=False):
    del home, source, strict
    return frozenset()


def platform_manifest_stamp(home=None):
    del home
    return ()


def platform_manifest_secret_scan(home=None):
    del home
    return frozenset(), True


def read_raw_config_readonly():
    return {}


def _is_ssh_remote_tilde_cwd(backend: str, cwd: str) -> bool:
    return (backend or "").strip().lower() == "ssh" and (cwd == "~" or str(cwd).startswith("~/"))


_ENV_REF_RE = re.compile(r"\${([^}]+)}")


def _env_ref_var_name(ref: str):
    ref = ref.strip()
    if ref.startswith("env:"):
        return ref[len("env:"):].strip() or None
    if ":" in ref:
        return None
    return ref or None


def _expand_env_vars(obj):
    if isinstance(obj, str):
        return _ENV_REF_RE.sub(lambda match: os.environ.get(_env_ref_var_name(match.group(1)) or "", match.group(0)), obj)
    if isinstance(obj, dict):
        return {key: _expand_env_vars(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_expand_env_vars(item) for item in obj]
    return obj


from hermes_cli.config_read_errors import FailedConfigRead as FailedConfigRead
