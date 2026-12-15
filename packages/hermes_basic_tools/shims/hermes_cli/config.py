from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from hermes_cli.config_defaults import DEFAULT_CONFIG


def get_hermes_home() -> Path:
    return Path.home() / ".omni-butler" / "desktop-state"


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
