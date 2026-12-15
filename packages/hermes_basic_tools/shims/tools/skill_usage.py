from __future__ import annotations

import json

from hermes_constants import get_hermes_home


def locked_skill_names(strict: bool = False) -> list[str]:
    path = get_hermes_home() / "skills" / ".usage.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    except (OSError, ValueError):
        if strict:
            raise
        return []
    if not isinstance(data, dict):
        if strict:
            raise ValueError(f"{path} holds a JSON {type(data).__name__}, not an object")
        return []
    return sorted(
        str(name)
        for name, record in data.items()
        if isinstance(record, dict) and record.get("locked")
    )
