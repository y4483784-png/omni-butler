def bound_env_type(overrides: dict | None) -> str | None:
    if not overrides:
        return None
    value = overrides.get("env_type") or overrides.get("backend")
    return str(value) if value else None


def task_env_type(config: dict, overrides: dict | None) -> str:
    return bound_env_type(overrides) or str((config or {}).get("env_type") or "local")
