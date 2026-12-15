# Host substitute for the context-length helpers deferral.py imports.

CHARS_PER_TOKEN = 4


def get_cached_context_length(model: str, base_url: str, *, bedrock_confirmed: bool = False):
    del model, base_url, bedrock_confirmed
    return None


def get_model_context_length(
    model: str,
    base_url: str = "",
    api_key: str = "",
    config_context_length=None,
    provider: str = "",
    **_kwargs,
):
    del model, base_url, api_key, provider, _kwargs
    if isinstance(config_context_length, int) and config_context_length > 0:
        return config_context_length
    return 0
