from __future__ import annotations

import os
import sys
from pathlib import Path


def install_parent_watch():
    if not os.environ.get("OMNI_PARENT_PID", "").strip():
        return None
    repo = Path(__file__).resolve().parents[3]
    if str(repo) not in sys.path:
        sys.path.append(str(repo))
    from desktop.parent_watch import start_parent_watch

    return start_parent_watch()
