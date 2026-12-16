class ConfigReadError(Exception):
    pass


class FailedConfigRead(dict):
    def __init__(self, data=(), *, error, fallback=None, cache_key=None):
        super().__init__(data)
        self.read_error = error
        self.fallback = fallback
        self.cache_key = cache_key
