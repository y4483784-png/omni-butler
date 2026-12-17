"""Resolve a name through the Celery adapter module when tests patch it.

In-process mode never imports the adapter, so the local function is used.
"""

from __future__ import annotations

import sys

_MISSING = object()


def facade_get(module_globals: dict, facade_name: str, name: str):
    local = module_globals[name]
    facade = sys.modules.get(facade_name)
    if facade is None:
        return local
    found = facade.__dict__.get(name, _MISSING)
    if found is _MISSING or found is local:
        return local
    return found
