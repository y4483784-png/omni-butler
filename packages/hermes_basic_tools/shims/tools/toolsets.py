# Host substitute. Values copied from Hermes tools/toolsets.py at
# b8fc393c2430d8dd4d9faa051d0696919653a320.

_HERMES_CORE_TOOLS = [
    "web_search", "web_extract",
    "terminal", "process_manage",
    "read_file", "write_file", "patch", "search_files",
    "vision_analyze", "image_generate",
    "skills_list", "skill_view", "skill_manage",
    "browser_exec",
    "browser_cdp", "browser_dialog",
    "browser_vault",
    "text_to_speech",
    "todo_list", "memory",
    "session_search",
    "clarify",
    "execute_code", "delegate_task",
    "cronjob_manage",
    "kanban_show", "kanban_list",
    "kanban_complete", "kanban_block", "kanban_request_review",
    "kanban_request_changes",
    "kanban_heartbeat",
    "kanban_comment", "kanban_create", "kanban_link",
    "kanban_unblock",
    "kanban_attach", "kanban_attach_url", "kanban_attachments",
    "computer_use",
    "manage_connections",
]

CLIENT_SURFACE_TOOLSETS = frozenset({"project", "desktop_ui", "catalog"})

TOOLSET_SESSION_PLATFORMS = {
    "onboarding": frozenset({"desktop"}),
    "catalog": frozenset({"desktop"}),
}
