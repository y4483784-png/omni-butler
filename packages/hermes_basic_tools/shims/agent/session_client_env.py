def toolchain_environ(base=None) -> dict:
    import os

    return dict(os.environ if base is None else base)
