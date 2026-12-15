import os


def startup_fast() -> bool:
    return False


def project_root_str() -> str:
    parent = os.path.dirname(os.path.realpath(os.path.dirname(__file__)))
    for folder in (parent, os.path.dirname(parent)):
        if os.path.isdir(os.path.join(folder, "hermes_agent", "compat")):
            return folder
    return parent
