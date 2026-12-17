"""Directory allowlist in front of the copied file tools.

An empty allowlist allows the path through. Hermes still applies its own read
blocks and protected-write blocks. A non-empty allowlist resolves the path the
same way a relative path and a symlink are resolved on this operating system,
then requires the resolved path to sit inside one allowed root.
"""

from __future__ import annotations

import ntpath
import os
import re
from typing import NamedTuple

_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")


class PathCheck(NamedTuple):
    paths: list[str]
    rejected: bool


def _expand_tilde(path: str) -> str:
    if not path or "~" not in path:
        return path
    try:
        from hermes_constants import get_subprocess_home

        home = get_subprocess_home()
    except Exception:
        home = None
    if home and (path == "~" or path.startswith("~/")):
        home_text = str(home)
        return home_text if path == "~" else os.path.join(home_text, path[2:])
    return os.path.expanduser(path)


def _windows_shaped(path: str) -> bool:
    text = path or ""
    return os.name == "nt" or "\\" in text or _DRIVE.match(text) is not None


def windows_key(path: str) -> str:
    """Windows path identity without ``normcase``. A POSIX path is returned unchanged."""
    if _windows_shaped(path):
        return ntpath.normpath(path)
    return path


def _path_api(path: str, workdir: str):
    if _windows_shaped(path) or _windows_shaped(workdir):
        return ntpath
    return os.path


def resolve_path(path: str, workdir: str) -> str:
    """Expand ``~``, join a relative path to ``workdir``, then realpath.

    A missing path uses the nearest existing ancestor's realpath and keeps the
    remaining segments, so ``..`` and a symlink parent cannot leave the root.
    A Windows-shaped path that does not exist on this host returns its
    ``ntpath.normpath`` form, so ``..`` is collapsed before the allowlist check.
    """
    raw = str(path or "")
    base = str(workdir or "")
    pathmod = _path_api(raw, base)
    expanded = _expand_tilde(raw)
    if not pathmod.isabs(expanded):
        expanded = pathmod.join(base, expanded)
    expanded = pathmod.normpath(expanded)
    current = expanded
    missing: list[str] = []
    while not os.path.exists(current):
        parent = pathmod.dirname(current)
        if parent == current:
            break
        missing.append(pathmod.basename(current))
        current = parent
    if os.path.exists(current):
        resolved = os.path.realpath(current)
        for part in reversed(missing):
            resolved = pathmod.join(resolved, part)
        return pathmod.normpath(resolved)
    return pathmod.normpath(expanded)


def _inside(resolved: str, root: str) -> bool:
    pathmod = _path_api(resolved, root)
    left = pathmod.normpath(resolved)
    right = pathmod.normpath(root)
    try:
        common = pathmod.commonpath([left, right])
    except ValueError:
        return False
    if pathmod is ntpath:
        # Drive letters differ in case. windows_key keeps the casing file-state stores.
        return ntpath.normcase(common) == ntpath.normcase(right)
    return common == right


def allowed(path: str, roots: list[str], workdir: str) -> bool:
    """True when ``roots`` is empty, or ``path`` resolves inside one root."""
    if not roots:
        return True
    resolved = resolve_path(path, workdir)
    for root in roots:
        resolved_root = resolve_path(root, workdir)
        if _inside(resolved, resolved_root):
            return True
    return False


def paths_for(action: str, arguments: dict | None) -> PathCheck:
    args = arguments if isinstance(arguments, dict) else {}
    if action == "read_file":
        return PathCheck([str(args.get("path") or "")], False)
    if action == "search_files":
        return PathCheck([str(args.get("path") or ".")], False)
    if action == "write_file":
        return PathCheck([str(args.get("path") or "")], False)
    if action == "patch":
        paths: list[str] = []
        path = args.get("path")
        if isinstance(path, str) and path.strip():
            paths.append(path)
        patch = args.get("patch")
        if isinstance(patch, str) and patch.strip():
            from tools.file_tools import _collect_v4a_header_paths

            collected = _collect_v4a_header_paths(patch)
            if isinstance(collected, str):
                return PathCheck(paths, True)
            paths.extend(collected[0])
        return PathCheck(paths, False)
    if action == "terminal":
        workdir_arg = args.get("workdir")
        if not isinstance(workdir_arg, str) or not workdir_arg.strip():
            workdir_arg = "."
        return PathCheck([workdir_arg], False)
    return PathCheck([], False)


def _process_block(arguments: dict | None, roots: list[str], workdir: str, task_id: str | None) -> str | None:
    args = arguments if isinstance(arguments, dict) else {}
    action = str(args.get("action") or "").strip()
    if action in {"", "list", "handoff"}:
        return None
    session_id = args.get("session_id")
    if not isinstance(session_id, str) or not session_id.strip():
        return None
    from terminal_backends.process_registry import process_registry
    from tools.process_registry_access import caller_session_key, session_action_allowed

    session = process_registry.get(session_id.strip())
    if session is None:
        return None
    if not session_action_allowed(session, str(task_id or ""), caller_session_key()):
        return "进程不属于当前任务。"
    if not roots:
        return None
    cwd = session.cwd or "."
    if not allowed(str(cwd), roots, workdir):
        return "路径不在允许的目录内。"
    return None


def refusal(
    action: str,
    arguments: dict | None,
    roots: list[str],
    workdir: str,
    task_id: str | None = None,
) -> str | None:
    if action == "process_manage":
        blocked = _process_block(arguments, roots, workdir, task_id)
        if blocked is not None:
            return blocked
    if not roots:
        return None
    paths, rejected = paths_for(action, arguments)
    if rejected:
        return "路径不在允许的目录内。"
    for path in paths:
        if not allowed(path, roots, workdir):
            return "路径不在允许的目录内。"
    return None
