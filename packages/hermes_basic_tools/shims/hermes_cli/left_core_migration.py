"""Env names core still strips from child processes after those features left core.

The migration installer is not copied. Only the secret and private env tuples that
terminal_backends.local_env_policy reads while it builds the spawn blocklist.
"""

from types import SimpleNamespace

_FEISHU_PRIVATE_ENV = (
    "FEISHU_APP_ID", "FEISHU_DOMAIN", "FEISHU_ALLOWED_USERS", "FEISHU_ALLOW_ALL_USERS",
    "FEISHU_HOME_CHANNEL", "FEISHU_HOME_CHANNEL_NAME",
)


def _row(secret=(), private=()):
    return SimpleNamespace(secret_env=tuple(secret), private_env=tuple(private), platform="")


LEFT_CORE = (
    _row(("HASS_TOKEN",), ("HASS_URL",)),
    _row(),
    _row(("HERMES_LANGFUSE_SECRET_KEY",), ("HERMES_LANGFUSE_PUBLIC_KEY", "HERMES_LANGFUSE_BASE_URL")),
    _row(),
    _row(),
    _row(),
    _row(("CAMOFOX_API_KEY",), ("CAMOFOX_URL",)),
    _row(),
    _row(),
    _row(private=("COPILOT_GITHUB_TOKEN", "COPILOT_API_BASE_URL", "COPILOT_ACP_BASE_URL")),
    _row(
        (
            "HERMES_GOOGLE_OAUTH_ACCESS_TOKEN",
            "HERMES_GOOGLE_OAUTH_REFRESH_TOKEN",
            "HERMES_GOOGLE_DPOP_PRIVATE_JWK",
        ),
        ("GOOGLE_API_KEY", "GEMINI_API_KEY", "GEMINI_BASE_URL"),
    ),
    _row(
        ("YUANBAO_APP_SECRET",),
        (
            "YUANBAO_APP_ID", "YUANBAO_BOT_ID", "YUANBAO_WS_URL", "YUANBAO_API_DOMAIN", "YUANBAO_ROUTE_ENV",
            "YUANBAO_DM_POLICY", "YUANBAO_DM_ALLOW_FROM", "YUANBAO_GROUP_POLICY", "YUANBAO_GROUP_ALLOW_FROM",
            "YUANBAO_ALLOWED_USERS", "YUANBAO_ALLOW_ALL_USERS", "YUANBAO_HOME_CHANNEL",
            "YUANBAO_HOME_CHANNEL_NAME",
        ),
    ),
    _row(
        ("DINGTALK_CLIENT_SECRET",),
        ("DINGTALK_CLIENT_ID", "DINGTALK_ALLOWED_USERS", "DINGTALK_HOME_CHANNEL",
         "DINGTALK_HOME_CHANNEL_NAME", "DINGTALK_WEBHOOK_URL"),
    ),
    _row(
        ("WECOM_SECRET",),
        ("WECOM_BOT_ID", "WECOM_WEBSOCKET_URL", "WECOM_ALLOWED_USERS", "WECOM_HOME_CHANNEL"),
    ),
    _row(
        ("WECOM_CALLBACK_CORP_SECRET", "WECOM_CALLBACK_TOKEN", "WECOM_CALLBACK_ENCODING_AES_KEY"),
        ("WECOM_CALLBACK_CORP_ID", "WECOM_CALLBACK_AGENT_ID"),
    ),
    _row(
        ("WEIXIN_TOKEN",),
        (
            "WEIXIN_ACCOUNT_ID", "WEIXIN_ALLOWED_USERS", "WEIXIN_ALLOW_ALL_USERS", "WEIXIN_BASE_URL",
            "WEIXIN_CDN_BASE_URL", "WEIXIN_DM_POLICY", "WEIXIN_GROUP_ALLOWED_USERS", "WEIXIN_GROUP_POLICY",
            "WEIXIN_HOME_CHANNEL", "WEIXIN_HOME_CHANNEL_NAME", "WEIXIN_SPLIT_MULTILINE_MESSAGES",
        ),
    ),
    _row(
        ("QQ_CLIENT_SECRET",),
        (
            "QQ_APP_ID", "QQ_ALLOWED_USERS", "QQ_GROUP_ALLOWED_USERS", "QQ_ALLOW_ALL_USERS",
            "QQBOT_HOME_CHANNEL", "QQBOT_HOME_CHANNEL_NAME", "QQBOT_HOME_CHANNEL_THREAD_ID",
            "QQ_MARKDOWN_SUPPORT", "QQ_SANDBOX", "QQ_PORTAL_HOST", "QQ_STT_BASE_URL", "QQ_STT_MODEL",
        ),
    ),
    _row(
        ("FEISHU_APP_SECRET", "FEISHU_ENCRYPT_KEY", "FEISHU_VERIFICATION_TOKEN"),
        _FEISHU_PRIVATE_ENV,
    ),
)
