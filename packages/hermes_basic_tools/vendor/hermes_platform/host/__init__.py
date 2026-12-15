# Source: NousResearch/hermes-agent@b8fc393c2430d8dd4d9faa051d0696919653a320
"""Cached facts about the machine running this Python process.

Facts use hardware sources without environment-variable input or subprocesses.
"""

from hermes_platform.host.facts import interactive_session, machine_name, windows_session_id

__all__ = ["interactive_session", "machine_name", "windows_session_id"]
