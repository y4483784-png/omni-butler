"""Local desktop: no hosted sandbox is bound."""


def hosted_scope():
    return None


def current_sandbox_key():
    return None


def sandbox_lexical_path(path):
    del path
    return None
