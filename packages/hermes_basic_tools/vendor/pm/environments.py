"""No pm virtualenv is installed with the desktop worker."""

from pathlib import Path


def payload_command_dir(project_root: Path) -> Path | None:
    del project_root
    return None


def runtime_facts_path(project_root: Path) -> Path:
    return Path(project_root) / "runtime-facts.json"


def selected_venv(project_root: Path) -> Path | None:
    del project_root
    return None


def payload_venv(project_root: Path) -> Path | None:
    del project_root
    return None


def site_packages(venv: Path) -> Path:
    return Path(venv) / "lib" / "site-packages"
