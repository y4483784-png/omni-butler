def profile_env() -> dict[str, str]:
    return {}


def load_env_file(path: object = None) -> dict[str, str]:
    del path
    return {}


def invalidate_env_file_cache() -> None:
    return None


def is_global_env(path: object = None) -> bool:
    del path
    return False


def is_process_home(hermes_home) -> bool:
    from pathlib import Path

    from hermes_constants import get_hermes_home

    try:
        return Path(hermes_home).resolve() == Path(get_hermes_home()).resolve()
    except OSError:
        return False
