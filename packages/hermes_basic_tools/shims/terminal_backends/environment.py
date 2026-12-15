def env_uses_host_filesystem(env: object) -> bool:
    return getattr(env, "uses_host_filesystem", False) is True
