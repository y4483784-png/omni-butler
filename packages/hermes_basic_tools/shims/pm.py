def installed_package(name: str):
    del name
    return None


def ensure_import(name: str):
    raise ImportError(name)
