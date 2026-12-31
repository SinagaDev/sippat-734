from collections import deque
from threading import Lock
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models import (
    AuditLog,
    MappingTemplate,
    PPATAssignmentHistory,
    PPATMaster,
    ReportBatch,
    Section,
    User,
    utcnow,
)
from ..schemas import ChangePasswordRequest, LoginRequest
from ..security import (
    clear_session_cookie,
    create_session_token,
    get_client_ip,
    get_current_user,
    hash_password,
    record_audit,
    set_session_cookie,
    verify_password,
)
from ..seed import ensure_default_template
from ..serializers import (
    serialize_assignment_history,
    serialize_audit_log,
    serialize_batch,
    serialize_ppats_with_metrics,
    serialize_section,
    serialize_template,
    serialize_user,
)

router = APIRouter(tags=["auth"])

_LOGIN_MAX_FAILURES = 5
_LOGIN_WINDOW_SECONDS = 300.0
_login_failures: dict[tuple[str, str], deque[float]] = {}
_login_lock = Lock()


def _prune_login_failures(now: float) -> None:
    cutoff = now - _LOGIN_WINDOW_SECONDS
    for key in list(_login_failures.keys()):
        bucket = _login_failures[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if not bucket:
            del _login_failures[key]


def _check_login_rate_limit(ip: str, username: str) -> None:
    now = time.monotonic()
    cutoff = now - _LOGIN_WINDOW_SECONDS
    key = (ip, username)
    with _login_lock:
        if len(_login_failures) > 500:
            _prune_login_failures(now)
        bucket = _login_failures.get(key)
        if not bucket:
            return
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= _LOGIN_MAX_FAILURES:
            retry_after = max(1, int(_LOGIN_WINDOW_SECONDS - (now - bucket[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Terlalu banyak percobaan login gagal. Coba lagi dalam {retry_after} detik.",
                headers={"Retry-After": str(retry_after)},
            )


def _record_login_failure(ip: str, username: str) -> None:
    now = time.monotonic()
    cutoff = now - _LOGIN_WINDOW_SECONDS
    key = (ip, username)
    with _login_lock:
        if len(_login_failures) > 500:
            _prune_login_failures(now)
        bucket = _login_failures.setdefault(key, deque())
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        bucket.append(now)


def _clear_login_failures(ip: str, username: str) -> None:
    with _login_lock:
        _login_failures.pop((ip, username), None)


def reset_login_rate_limiter() -> None:
    with _login_lock:
        _login_failures.clear()


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    uname = payload.username.strip().lower()
    client_ip = get_client_ip(request)
    _check_login_rate_limit(client_ip, uname)

    user = db.scalar(
        select(User).options(joinedload(User.section)).where(User.username == uname)
    )
    if not user or not verify_password(payload.password, user.password_hash):
        _record_login_failure(client_ip, uname)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Username atau kata sandi salah.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akun pegawai sedang dinonaktifkan oleh administrator PKD.",
        )

    _clear_login_failures(client_ip, uname)
    user.last_login_at = utcnow()
    record_audit(
        db,
        user,
        "LOGIN",
        "USER",
        str(user.id),
        f"Login berhasil sebagai {user.role}",
        client_ip,
    )
    db.commit()
    db.refresh(user)

    token = create_session_token(user)
    set_session_cookie(response, token)
    return serialize_user(user)


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        user = get_current_user(request, db)
        record_audit(db, user, "LOGOUT", "USER", str(user.id), "Keluar dari sesi aplikasi", get_client_ip(request))
        db.commit()
    except HTTPException:
        pass
    clear_session_cookie(response)
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    loaded = db.scalar(select(User).options(joinedload(User.section)).where(User.id == user.id))
    return serialize_user(loaded or user)


@router.post("/auth/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Password lama tidak sesuai.")
    new_pw = payload.new_password.strip()
    if len(new_pw) < 6:
        raise HTTPException(status_code=400, detail="Password baru minimal 6 karakter.")
    user.password_hash = hash_password(new_pw)
    record_audit(
        db,
        user,
        "PASSWORD_CHANGE",
        "USER",
        str(user.id),
        f'Pengguna "{user.username}" mengganti password sendiri',
        get_client_ip(request),
    )
    db.commit()
    clear_session_cookie(response)
    return {"ok": True}


@router.get("/bootstrap")
def bootstrap(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Role-scoped initial state hydration for the SvelteKit client (never leaks cross-section data)."""
    loaded_user = db.scalar(select(User).options(joinedload(User.section)).where(User.id == user.id)) or user
    tpl = db.scalar(select(MappingTemplate).options(joinedload(MappingTemplate.updater)).where(MappingTemplate.is_default.is_(True)))
    if not tpl:
        ensure_default_template(db, updated_by=user.id if user.role == "PKD" else None)
        tpl = db.scalar(select(MappingTemplate).options(joinedload(MappingTemplate.updater)).where(MappingTemplate.is_default.is_(True)))
    if not tpl:
        raise HTTPException(status_code=500, detail="Default mapping template belum tersedia.")

    if user.role == "PELAYANAN":
        batches = list(
            db.scalars(
                select(ReportBatch)
                .options(
                    joinedload(ReportBatch.ppat).joinedload(PPATMaster.assigned_section),
                    joinedload(ReportBatch.uploader),
                )
                .where(ReportBatch.uploaded_by == user.id, ReportBatch.status != "CANCELLED")
                .order_by(ReportBatch.uploaded_at.desc())
            ).all()
        )
        return {
            "user": serialize_user(loaded_user),
            "template": serialize_template(tpl),
            "sections": [serialize_section(loaded_user.section)] if loaded_user.section else [],
            "users": [],
            "ppats": [],
            "assignment_history": [],
            "batches": [serialize_batch(b, compact=True) for b in batches],
            "transactions": [],
            "audit_logs": [],
        }

    if user.role == "PENGAWASAN":
        if not user.section_id:
            raise HTTPException(status_code=403, detail="Akun Pengawasan belum terhubung ke Seksi Pengawasan.")
        ppats = list(
            db.scalars(
                select(PPATMaster)
                .options(joinedload(PPATMaster.assigned_section), joinedload(PPATMaster.assigned_ar))
                .where(PPATMaster.assigned_section_id == user.section_id)
                .order_by(PPATMaster.id.asc())
            ).all()
        )
        ppat_ids = [p.id for p in ppats]
        batches = (
            list(
                db.scalars(
                    select(ReportBatch)
                    .options(
                        joinedload(ReportBatch.ppat).joinedload(PPATMaster.assigned_section),
                        joinedload(ReportBatch.uploader),
                    )
                    .where(
                        ReportBatch.ppat_id.in_(ppat_ids),
                        ReportBatch.status == "COMMITTED",
                        ReportBatch.is_active_version.is_(True),
                    )
                    .order_by(ReportBatch.uploaded_at.desc())
                ).all()
            )
            if ppat_ids
            else []
        )
        return {
            "user": serialize_user(loaded_user),
            "template": serialize_template(tpl),
            "sections": [serialize_section(loaded_user.section)] if loaded_user.section else [],
            "users": [],
            "ppats": serialize_ppats_with_metrics(db, ppats),
            "assignment_history": [],
            "batches": [serialize_batch(b, compact=True) for b in batches],
            "transactions": [],
            "audit_logs": [],
        }

    # PKD administrator — full visibility
    sections = list(db.scalars(select(Section).order_by(Section.id.asc())).all())
    users = list(db.scalars(select(User).options(joinedload(User.section)).order_by(User.id.asc())).all())
    ppats = list(db.scalars(select(PPATMaster).options(joinedload(PPATMaster.assigned_section), joinedload(PPATMaster.assigned_ar)).order_by(PPATMaster.id.asc())).all())
    history = list(
        db.scalars(
            select(PPATAssignmentHistory)
            .options(
                joinedload(PPATAssignmentHistory.from_section),
                joinedload(PPATAssignmentHistory.to_section),
                joinedload(PPATAssignmentHistory.assigner),
            )
            .order_by(PPATAssignmentHistory.assigned_at.desc())
        ).all()
    )
    batches = list(
        db.scalars(
            select(ReportBatch)
            .options(
                joinedload(ReportBatch.ppat).joinedload(PPATMaster.assigned_section),
                joinedload(ReportBatch.uploader),
            )
            .where(ReportBatch.status != "CANCELLED")
            .order_by(ReportBatch.uploaded_at.desc())
        ).all()
    )
    logs = list(
        db.scalars(
            select(AuditLog)
            .options(joinedload(AuditLog.user))
            .order_by(AuditLog.created_at.desc())
            .limit(300)
        ).all()
    )
    return {
        "user": serialize_user(loaded_user),
        "template": serialize_template(tpl),
        "sections": [serialize_section(s) for s in sections],
        "users": [serialize_user(u) for u in users],
        "ppats": serialize_ppats_with_metrics(db, ppats),
        "assignment_history": [serialize_assignment_history(h) for h in history],
        "batches": [serialize_batch(b, compact=True) for b in batches],
        "transactions": [],
        "audit_logs": [serialize_audit_log(a) for a in logs],
    }
