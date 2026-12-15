"""Stand-in for the terminal tool until that slice is copied.

Path resolution asks these names and treats an import failure as "local".
Returning an empty override keeps that same local answer without importing
the terminal backend.
"""


def resolve_task_overrides(task_id: str) -> dict:
    del task_id
    return {}


def tool_session_cwd(task_id: str):
    del task_id
    return None
