"""No gateway push channel. Notifications are not surfaced."""


def format_process_notification(evt: dict) -> str | None:
    del evt
    return None


def heartbeat_output_tail(output: str, omitted: int = 0) -> tuple[str, int]:
    return (output or "")[-2000:], omitted


def is_child_process_notification(evt: dict) -> bool:
    del evt
    return False


def should_surface_notification(evt: dict, *, surface_child: bool | None = None) -> bool:
    del evt, surface_child
    return False
