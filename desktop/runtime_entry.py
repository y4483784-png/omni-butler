"""Shared omni-runtime entry: backend, tool-worker, py, reset-admin-password."""

from __future__ import annotations

import os
import sys
from pathlib import Path


COMMANDS = ("backend", "tool-worker", "py", "reset-admin-password")


def _frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    if _frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def prepare_path() -> Path:
    root = resource_root()
    if _frozen():
        entries = [
            root,
            root / "packages" / "hermes_basic_tools" / "vendor",
            root / "packages" / "hermes_basic_tools" / "shims",
        ]
    else:
        entries = [
            root / "backend",
            root,
            root / "packages" / "hermes_basic_tools" / "vendor",
            root / "packages" / "hermes_basic_tools" / "shims",
        ]
    for entry in reversed(entries):
        text = str(entry)
        if text not in sys.path:
            sys.path.insert(0, text)
    return root


def run_backend() -> int:
    import uvicorn

    port_text = os.environ.get("OMNI_PORT", "").strip()
    if not port_text:
        print("OMNI_PORT is required", file=sys.stderr)
        return 2
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=int(port_text),
        workers=1,
        log_config=None,
    )
    return 0


def run_tool_worker() -> int:
    from desktop.tool_worker import main as tool_worker_main

    tool_worker_main()
    return 0


def run_py(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] != "-c":
        print("usage: omni-runtime py -c <script> [args...]", file=sys.stderr)
        return 2
    script = argv[1]
    sys.argv = ["-c", *argv[2:]]
    compiled = compile(script, "<string>", "exec")
    exec(compiled, {"__name__": "__main__"})
    return 0


def run_reset_admin_password() -> int:
    password = os.environ.get("ADMIN_PASSWORD", "")
    url = os.environ.get("DATABASE_URL", "")
    if not password or not url:
        return 3
    try:
        import bcrypt
        from sqlalchemy import create_engine, text
        from sqlalchemy.exc import OperationalError
    except Exception:
        return 2
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            try:
                updated = conn.execute(
                    text("UPDATE users SET password_hash = :h WHERE id = 1"),
                    {"h": hashed},
                ).rowcount
            except OperationalError:
                return 4
            if not updated:
                conn.execute(
                    text(
                        "INSERT INTO users (id, external_id, name, password_hash, is_active, is_admin) "
                        "VALUES (1, 'admin', :name, :h, 1, 1)"
                    ),
                    {"h": hashed, "name": "管理员"},
                )
    except OperationalError:
        return 4
    finally:
        engine.dispose()
    return 0


def dispatch(argv: list[str]) -> int:
    if not argv or argv[0] in {"-h", "--help"}:
        print("usage: omni-runtime backend|tool-worker|py|reset-admin-password")
        return 0 if argv and argv[0] in {"-h", "--help"} else 2
    command = argv[0]
    rest = argv[1:]
    prepare_path()
    if command == "backend":
        return run_backend()
    if command == "tool-worker":
        return run_tool_worker()
    if command == "py":
        return run_py(rest)
    if command == "reset-admin-password":
        return run_reset_admin_password()
    print(f"unknown command: {command}", file=sys.stderr)
    return 2


def main() -> None:
    raise SystemExit(dispatch(sys.argv[1:]))


if __name__ == "__main__":
    main()
