def _host_path_key(path: str) -> str:
    """Compare host paths without caring about slash style or drive-letter case.

    A trailing slash is not significant, except we never collapse a drive root
    (``C:/``) into a bare ``C:`` that would prefix-match every path on that drive.
    """
    text = (path or "").replace("\\", "/")
    if len(text) >= 2 and text[1] == ":":
        text = text[0].lower() + text[1:]
    if len(text) > 3:
        text = text.rstrip("/")
    return text


def translate_mounted_host_path(path: str, host_root: str, container_root: str) -> str | None:
    """Map *path* onto *container_root* when it is *host_root* or a child of it.

    Returns None when *path* is not under that host directory. Slash style and
    drive-letter case do not matter; a sibling directory (``proj`` vs ``proj-other``)
    is not a child.
    """
    if not isinstance(path, str) or not isinstance(host_root, str) or not isinstance(container_root, str):
        return None
    if not path or not host_root or not container_root:
        return None
    key = _host_path_key(path)
    root = _host_path_key(host_root)
    if not key or not root:
        return None
    mount = container_root.rstrip("/") or "/"
    if key == root:
        return mount
    prefix = root if root.endswith("/") else root + "/"
    if not key.startswith(prefix):
        return None
    return f"{mount}/{key[len(prefix):]}"


def _is_container_backend(env_type: object) -> bool:
    return str(env_type or "").lower() in {"docker", "modal", "daytona", "singularity"}


def coerce_ssh_remote_cwd(cwd, env_type):
    del env_type
    return cwd


def plugin_sandbox_home(env):
    del env
    return None
