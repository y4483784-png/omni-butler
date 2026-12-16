"""Host stand-in for the pm package. shell.py is the copied resolver."""

def installed_package(name: str):
    del name
    return None


def ensure_import(name: str):
    raise ImportError(name)


def env_for(name: str, base_env: dict | None = None) -> dict:
    del name
    return dict(base_env or {})
