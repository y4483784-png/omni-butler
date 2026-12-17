from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.harness.desktop_channel import PackageProof, recognize_package
from app.agents.harness.surface import ServerSurface, local_tool_denial
from app.core.auth import get_current_user, load_session_token
from app.core.config import settings
from app.core.db import SessionLocal, set_rls_context
from app.core.deps import get_db_scoped
from app.models.models import User
from app.services import desktop_devices
from app.services.desktop_work import claim_work, finish_work, reconcile_work
from app.tasks.inproc_runner import hold_active
from app.services.local_action import (
    LocalClosed,
    commit_local,
    commit_package,
    finish_local,
    finish_package,
    parse_local_action,
    propose_local,
)

router = APIRouter(prefix="/api/desktop", tags=["desktop"])

_DENIAL = local_tool_denial(local=True, surface=ServerSurface.WEB) or ""


class DeviceEnroll(BaseModel):
    model_config = ConfigDict(extra="ignore")

    label: str

    @field_validator("label")
    @classmethod
    def label_has_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("设备名不能为空")
        return value


class DeviceEnrolled(BaseModel):
    id: int
    token: str
    label: str


class DeviceListItem(BaseModel):
    id: int
    label: str
    created_at: datetime


class DeviceRevoked(BaseModel):
    id: int


class LocalRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    session_id: int | None = None
    action: str = ""
    device_id: int | None = None
    local_target: str = ""
    local_args: list[str] = Field(default_factory=list)
    confirm_token: str = ""
    request_id: str = ""
    fingerprint: str | None = None
    tool_result: str | None = None
    arguments: dict[str, Any] | None = None


class WorkClaim(BaseModel):
    model_config = ConfigDict(extra="ignore")

    device_id: int


class WorkReconcile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    device_id: int
    inflight_ids: list[str] = Field(default_factory=list)
    pending_ids: list[str] = Field(default_factory=list)


class WorkFinish(BaseModel):
    model_config = ConfigDict(extra="ignore")

    device_id: int
    request_id: str = ""
    tool_result: str | None = None


def _package_branch(action: str) -> bool:
    from app.agents.tools.registry import get_row, legacy_desktop

    row = get_row(action)
    return row is not None and row.runner == "package" and not legacy_desktop(action)


def _header(request: Request) -> str | None:
    return request.headers.get("x-omni-package")


def _cookie_user_id(request: Request) -> int | None:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        return None
    try:
        user_id = load_session_token(token)
    except SignatureExpired:
        raise HTTPException(status_code=401, detail="会话已过期，请重新登录") from None
    except BadSignature:
        raise HTTPException(status_code=401, detail="会话无效，请重新登录") from None
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if not user or not user.is_active:
            raise HTTPException(status_code=401, detail="用户不可用")
        return int(user.id)
    finally:
        db.close()


def _resolve_desktop_caller(request: Request) -> tuple[int, PackageProof]:
    """Package proof alone in desktop mode. Cookie plus package proof in VM mode."""
    header = _header(request)
    if settings.desktop_local_mode:
        proof = recognize_package(header)
        if not isinstance(proof, PackageProof):
            raise HTTPException(status_code=403, detail=_DENIAL)
        cookie_user_id = _cookie_user_id(request)
        if cookie_user_id is not None and cookie_user_id != proof.user_id:
            raise HTTPException(status_code=403, detail=_DENIAL)
        return int(proof.user_id), proof
    cookie_user_id = _cookie_user_id(request)
    if cookie_user_id is None:
        raise HTTPException(status_code=401, detail="未登录")
    proof = recognize_package(header)
    if not isinstance(proof, PackageProof) or proof.user_id != cookie_user_id:
        raise HTTPException(status_code=403, detail=_DENIAL)
    return cookie_user_id, proof


def _desktop_call(request: Request):
    user_id, proof = _resolve_desktop_caller(request)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        yield user_id, proof, db
    finally:
        db.close()


def _closed(exc: LocalClosed) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=exc.detail)


@router.post("/propose")
def propose(
    body: LocalRequest,
    bundle: tuple[int, PackageProof, Session] = Depends(_desktop_call),
):
    user_id, proof, db = bundle
    if body.session_id is None:
        raise HTTPException(status_code=422, detail="会话无效")
    try:
        action = parse_local_action(body.action, body.local_target, body.local_args, body.device_id)
        offer = propose_local(
            db,
            user_id=user_id,
            session_id=body.session_id,
            action=action,
            proof=proof,
        )
    except LocalClosed as exc:
        raise _closed(exc) from None
    return offer.as_dict()


@router.post("/commit")
def commit(
    body: LocalRequest,
    bundle: tuple[int, PackageProof, Session] = Depends(_desktop_call),
):
    user_id, proof, db = bundle
    if _package_branch(body.action):
        if body.device_id is None:
            raise HTTPException(status_code=422, detail="缺少设备")
        try:
            return commit_package(
                db,
                user_id=user_id,
                token=body.confirm_token,
                action=body.action,
                fingerprint=body.fingerprint or "",
                device_id=body.device_id,
                proof=proof,
            )
        except LocalClosed as exc:
            raise _closed(exc) from None
    try:
        action = parse_local_action(body.action, body.local_target, body.local_args, body.device_id)
        return commit_local(
            db,
            user_id=user_id,
            token=body.confirm_token,
            action=action,
            proof=proof,
        )
    except LocalClosed as exc:
        raise _closed(exc) from None


@router.post("/finish")
def finish(
    body: LocalRequest,
    bundle: tuple[int, PackageProof, Session] = Depends(_desktop_call),
):
    user_id, proof, db = bundle
    if _package_branch(body.action):
        if body.device_id is None:
            raise HTTPException(status_code=422, detail="缺少设备")
        try:
            return finish_package(
                db,
                user_id=user_id,
                token=body.confirm_token,
                request_id=body.request_id,
                action=body.action,
                fingerprint=body.fingerprint or "",
                device_id=body.device_id,
                tool_result=body.tool_result,
                proof=proof,
            )
        except LocalClosed as exc:
            raise _closed(exc) from None
    try:
        action = parse_local_action(body.action, body.local_target, body.local_args, body.device_id)
        return finish_local(
            db,
            user_id=user_id,
            token=body.confirm_token,
            request_id=body.request_id,
            action=action,
            proof=proof,
        )
    except LocalClosed as exc:
        raise _closed(exc) from None


@router.post("/devices", response_model=DeviceEnrolled)
def enroll_device(
    body: DeviceEnroll,
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    if settings.desktop_local_mode:
        raise HTTPException(status_code=404, detail="未找到")
    try:
        device_id, token, label = desktop_devices.enroll(
            db, user_id=current_user.id, label=body.label
        )
    except IntegrityError:
        raise HTTPException(status_code=409, detail="设备已存在") from None
    return {"id": device_id, "token": token, "label": label}


@router.get("/devices", response_model=list[DeviceListItem])
def list_devices(
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    return desktop_devices.list_devices(db, user_id=current_user.id)


@router.post("/devices/{device_id}/revoke", response_model=DeviceRevoked)
def revoke_device(
    device_id: int,
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    revoked = desktop_devices.revoke(db, user_id=current_user.id, device_id=device_id)
    if revoked is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    return {"id": revoked}


@router.get("/local/binding")
def local_binding(request: Request):
    if not settings.desktop_local_mode:
        raise HTTPException(status_code=404, detail="未找到")
    view = desktop_devices.local_device_view(request.headers.get("x-omni-package"))
    state = view["state"]
    if state == "not_enrolled":
        raise HTTPException(status_code=409, detail="not_enrolled")
    if state == "revoked":
        raise HTTPException(status_code=403, detail="revoked")
    if state != "active":
        raise HTTPException(status_code=403, detail="forbidden")
    return {
        "device_id": view["device_id"],
        "user_id": view["user_id"],
        "label": view["label"],
    }


class LocalLlm(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    base_url: str = Field(default="", alias="baseUrl")
    api_key: str = Field(default="", alias="apiKey")


@router.get("/local/status")
def local_status(_current_user: User = Depends(get_current_user)):
    if not settings.desktop_local_mode:
        raise HTTPException(status_code=404, detail="未找到")
    return desktop_devices.local_status()


@router.post("/local/llm")
def set_local_llm(
    body: LocalLlm,
    request: Request,
    _current_user: User = Depends(get_current_user),
):
    if not settings.desktop_local_mode:
        raise HTTPException(status_code=404, detail="未找到")
    if not desktop_devices.desktop_signature_ok(request.headers, "llm"):
        raise HTTPException(status_code=403, detail="forbidden")
    url = body.base_url.strip()
    key = body.api_key.strip()
    if url:
        settings.llm_base_url = url
    else:
        default_url = type(settings).model_fields["llm_base_url"].default
        if isinstance(default_url, str):
            settings.llm_base_url = default_url
    if key:
        settings.llm_api_key = key
    return {"llmBaseUrl": url, "apiKeySet": bool(settings.llm_api_key)}


@router.post("/devices/local/recreate")
def recreate_local_device(
    request: Request,
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    if not settings.desktop_local_mode:
        raise HTTPException(status_code=404, detail="未找到")
    if not desktop_devices.recreate_signature_ok(request.headers):
        raise HTTPException(status_code=403, detail="forbidden")
    try:
        return desktop_devices.recreate_local_device(db, user_id=current_user.id)
    except ValueError:
        raise HTTPException(status_code=403, detail="forbidden") from None
    except IntegrityError:
        raise HTTPException(status_code=409, detail="设备已存在") from None


@router.post("/work/claim")
def work_claim(
    body: WorkClaim,
    bundle: tuple[int, PackageProof, Session] = Depends(_desktop_call),
):
    user_id, proof, db = bundle
    if settings.desktop_local_mode and hold_active():
        return {"kind": "empty"}
    try:
        return claim_work(db, user_id=user_id, proof=proof, device_id=body.device_id)
    except LocalClosed as exc:
        raise _closed(exc) from None


@router.post("/work/reconcile")
def work_reconcile(
    body: WorkReconcile,
    bundle: tuple[int, PackageProof, Session] = Depends(_desktop_call),
):
    user_id, proof, db = bundle
    try:
        return reconcile_work(
            db,
            user_id=user_id,
            proof=proof,
            device_id=body.device_id,
            inflight_ids=body.inflight_ids,
            pending_ids=body.pending_ids,
        )
    except LocalClosed as exc:
        raise _closed(exc) from None


@router.post("/work/finish")
def work_finish(
    body: WorkFinish,
    bundle: tuple[int, PackageProof, Session] = Depends(_desktop_call),
):
    user_id, proof, db = bundle
    try:
        return finish_work(
            db,
            user_id=user_id,
            proof=proof,
            device_id=body.device_id,
            request_id=body.request_id,
            tool_result=body.tool_result,
        )
    except LocalClosed as exc:
        raise _closed(exc) from None
