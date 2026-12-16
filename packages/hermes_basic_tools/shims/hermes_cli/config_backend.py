class ConfigBackendUnavailable(RuntimeError):
    pass


class _FileBackend:
    def supports_file_tooling(self) -> bool:
        return True


def get_config_backend():
    return _FileBackend()


def deployment_env_names():
    return ()
