from contextlib import contextmanager


def get_session_env(name: str, default: str = "") -> str:
    """Session var by legacy HERMES_SESSION_* name. The desktop worker reads the process env."""
    import os

    return os.getenv(name, default)


@contextmanager
def bound_turn_origin(*_args, **_kwargs):
    yield


@contextmanager
def scoped_current_session_id(session_id=None):
    del session_id
    yield
