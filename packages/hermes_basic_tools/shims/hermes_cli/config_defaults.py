# The tool_search.defer list is the Hermes default at b8fc393c2430d8dd4d9faa051d0696919653a320.
# deferral.py reads it while the module loads.

from typing import Any

DEFAULT_SANDBOX_IMAGE = "nousresearch/hermes-sandbox:desktop"

DEFAULT_CONFIG: dict[str, Any] = {
    "model": "",
    "tools": {
        "tool_search": {
            "enabled": "auto",
            "threshold_pct": 5,
            "search_default_limit": 5,
            "max_search_limit": 25,
            "listing": "auto",
            "listing_max_tokens": 4000,
            "defer": [
                "computer_use", "session_search", "image_generate",
                "todo_list", "process_manage", "cronjob_manage", "browser_vault", "text_to_speech", "manage_connections",
                "drive_preview", "gui_tour", "desktop_preview", "annotate_preview", "manage_catalog",
                "show_tip", "desktop_project", "close_terminal",
                "set_theme", "read_terminal", "read_window_below", "focus_pane",
            ],
        },
        "connectors": {"enabled": True},
    },
}
