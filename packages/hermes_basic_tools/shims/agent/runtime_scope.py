from contextlib import contextmanager


@contextmanager
def bind_profile_scope(home, *, hydrate_secrets: bool = True):
    del home, hydrate_secrets
    yield None
