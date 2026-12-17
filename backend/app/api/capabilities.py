"""Desktop capability flags and the updater busy probe."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.config import settings
from app.core.db import maintenance_session
from app.services.desktop_runtime import hard_blocked, runtime_busy
from app.tasks.inproc_runner import hold_active, hold_for_update, release_update_hold

router = APIRouter(tags=["desktop"])


class HoldRelease(BaseModel):
    hold_token: str


@router.get("/api/capabilities")
def capabilities():
    return {
        "kb_enabled": bool(settings.kb_enabled),
        "sandbox_enabled": bool(settings.sandbox_enabled),
        "desktop_local": bool(settings.desktop_local_mode),
        "storage_backend": settings.storage_backend,
    }


@router.get("/api/desktop/runtime/busy")
def desktop_runtime_busy():
    db = maintenance_session()
    try:
        return runtime_busy(db)
    finally:
        db.close()


@router.post("/api/desktop/runtime/hold-for-update")
def desktop_hold_for_update():
    db = maintenance_session()
    try:
        if hard_blocked(db):
            raise HTTPException(status_code=409, detail="busy")
        granted = hold_for_update()
        if granted is None or hard_blocked(db):
            if granted is not None:
                release_update_hold(granted["hold_token"])
            raise HTTPException(status_code=409, detail="busy")
        return granted
    finally:
        db.close()


@router.post("/api/desktop/runtime/release-update-hold")
def desktop_release_update_hold(body: HoldRelease):
    if not hold_active() or not release_update_hold(body.hold_token):
        raise HTTPException(status_code=404, detail="hold")
    return {"released": True}
