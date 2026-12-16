class _EmptyRegistry:
    def required_env_names(self):
        return ()

    def registered_names(self):
        return ()


platform_registry = _EmptyRegistry()
