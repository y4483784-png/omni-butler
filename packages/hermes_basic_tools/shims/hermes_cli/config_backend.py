class ConfigBackendUnavailable(RuntimeError):
    pass


def get_config_backend():
    return None
