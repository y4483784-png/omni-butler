from __future__ import annotations

from typing import Any

import yaml


def safe_dump(data: Any, stream: Any = None, **kwargs: Any) -> Any:
    return yaml.safe_dump(data, stream, **kwargs)


def safe_load(stream: Any) -> Any:
    return yaml.safe_load(stream)
