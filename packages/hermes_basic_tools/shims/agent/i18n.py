def t(message, **kwargs):
    if not kwargs:
        return message
    try:
        return str(message).format(**kwargs)
    except Exception:
        return message
