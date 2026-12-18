"""Same-origin SPA hosting for the desktop build of the frontend."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

_IMMUTABLE = "public, max-age=31536000, immutable"
_NO_CACHE = "no-cache"
_FRAME = {
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
}


def resolve_inside(root: Path, rel: str) -> Path | None:
    root_resolved = root.resolve()
    text = (rel or "").replace("\\", "/").lstrip("/")
    if not text or text == ".":
        text = "index.html"
    if ":" in text or "\x00" in text:
        return None
    parts = [part for part in text.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return None
    candidate = root_resolved.joinpath(*parts).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError:
        return None
    return candidate


def mount_frontend(app: FastAPI, directory: str | Path) -> None:
    root = Path(directory)
    if not root.is_dir():
        return
    root = root.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def frontend_spa(full_path: str):
        normalized = full_path.replace("\\", "/").lstrip("/")
        if normalized == "api" or normalized.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        target = resolve_inside(root, full_path)
        if target is None:
            raise HTTPException(status_code=404)
        asset = full_path.replace("\\", "/").startswith("assets/")
        if target.is_file():
            headers = dict(_FRAME)
            headers["Cache-Control"] = _IMMUTABLE if asset else _NO_CACHE
            if target.name == "index.html":
                headers["Cache-Control"] = _NO_CACHE
            return FileResponse(target, headers=headers)
        index = resolve_inside(root, "index.html")
        if index is None or not index.is_file():
            raise HTTPException(status_code=404)
        headers = dict(_FRAME)
        headers["Cache-Control"] = _NO_CACHE
        return FileResponse(index, headers=headers)
