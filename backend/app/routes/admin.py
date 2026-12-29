import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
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
)
from ..schemas import (
    MappingTemplateUpdateRequest,
    PPATAssignRequest,
    PPATCreateRequest,
    PPATUpdateRequest,
    SectionSaveRequest,
    UserSaveRequest,
)
from ..security import get_client_ip, hash_password, record_audit, require_roles
from ..serializers import (
    serialize_assignment_history,
    serialize_audit_log,
    serialize_ppats_with_metrics,
    serialize_section,
    serialize_template,
    serialize_user,
)

router = APIRouter(tags=["admin"])


# ==================== MASTER PPAT & ASSIGNMENT ====================
@router.get("/ppat")
def list_ppat(
    status_filter: str | None = Query(None, alias="status"),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    stmt = select(PPATMaster).options(joinedload(PPATMaster.assigned_section))
    if user.role == "PENGAWASAN":
        if not user.section_id:
            return []
        stmt = stmt.where(PPATMaster.assigned_section_id == user.section_id)
    elif status_filter:
        stmt = stmt.where(PPATMaster.status == status_filter)
    ppats = list(db.scalars(stmt.order_by(PPATMaster.id.asc())).all())
    return serialize_ppats_with_metrics(db, ppats)


def _commit_or_409(db: Session, detail: str) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=detail)


@router.post("/ppat", status_code=status.HTTP_201_CREATED)
def create_ppat(
    payload: PPATCreateRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    clean_nik = re.sub(r"\s+", "", payload.nik_notaris.strip())
    if not re.match(r"^\d{16}$", clean_nik):
        raise HTTPException(status_code=400, detail="NIK Notaris wajib terdiri dari tepat 16 digit angka.")
    if db.scalar(select(PPATMaster).where(PPATMaster.nik_notaris == clean_nik)):
        raise HTTPException(status_code=409, detail=f"NIK Notaris {clean_nik} sudah terdaftar di Master Data PPAT.")
    if not payload.nama_notaris.strip():
        raise HTTPException(status_code=400, detail="Nama PPAT/Notaris wajib diisi.")

    sec = None
    if payload.assigned_section_id is not None:
        sec = db.scalar(
            select(Section).where(Section.id == payload.assigned_section_id, Section.section_type == "PENGAWASAN")
        )
        if not sec:
            raise HTTPException(status_code=400, detail="Seksi Pengawasan tujuan tidak valid.")

    ppat = PPATMaster(
        nik_notaris=clean_nik,
        nama_notaris=payload.nama_notaris.strip(),
        wilayah_kerja=payload.wilayah_kerja.strip() or "Kab. Tanah Bumbu / Kotabaru",
        assigned_section_id=sec.id if sec else None,
        status="ASSIGNED" if sec else "UNASSIGNED",
        auto_created=False,
        created_by=user.id,
    )
    db.add(ppat)
    db.flush()

    if sec:
        db.add(
            PPATAssignmentHistory(
                ppat_id=ppat.id,
                from_section_id=None,
                to_section_id=sec.id,
                assigned_by=user.id,
                reason="Pendaftaran Master PPAT baru oleh Seksi PKD",
            )
        )

    record_audit(db, user, "PPAT_CREATE", "PPAT_MASTER", str(ppat.id), f'Tambah Master PPAT "{ppat.nama_notaris}" (NIK {clean_nik})', get_client_ip(request))
    _commit_or_409(db, f"NIK Notaris {clean_nik} sudah terdaftar di Master Data PPAT.")
    loaded = db.scalar(select(PPATMaster).options(joinedload(PPATMaster.assigned_section)).where(PPATMaster.id == ppat.id))
    assert loaded is not None
    return serialize_ppats_with_metrics(db, [loaded])[0]


@router.patch("/ppat/{ppat_id}")
def update_ppat(
    ppat_id: int,
    payload: PPATUpdateRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    ppat = db.scalar(select(PPATMaster).options(joinedload(PPATMaster.assigned_section)).where(PPATMaster.id == ppat_id))
    if not ppat:
        raise HTTPException(status_code=404, detail="Data PPAT tidak ditemukan.")
    if payload.status == "ASSIGNED" and ppat.assigned_section_id is None:
        raise HTTPException(
            status_code=400,
            detail="Pilih Seksi Pengawasan terlebih dahulu melalui menu Tugaskan Seksi sebelum mengaktifkan status ASSIGNED.",
        )
    if payload.nama_notaris is not None and payload.nama_notaris.strip():
        ppat.nama_notaris = payload.nama_notaris.strip()
    if payload.wilayah_kerja is not None:
        ppat.wilayah_kerja = payload.wilayah_kerja.strip()
    if payload.status is not None:
        if payload.status == "UNASSIGNED" and ppat.assigned_section_id is not None:
            prev_id = ppat.assigned_section_id
            ppat.assigned_section_id = None
            db.add(
                PPATAssignmentHistory(
                    ppat_id=ppat.id,
                    from_section_id=prev_id,
                    to_section_id=None,
                    assigned_by=user.id,
                    reason="Status diubah ke Belum Ditugaskan oleh Seksi PKD",
                )
            )
        ppat.status = payload.status
    record_audit(db, user, "PPAT_UPDATE", "PPAT_MASTER", str(ppat.id), f'Perbarui Master PPAT "{ppat.nama_notaris}" ({ppat.status})', get_client_ip(request))
    db.commit()
    loaded = db.scalar(select(PPATMaster).options(joinedload(PPATMaster.assigned_section)).where(PPATMaster.id == ppat.id))
    assert loaded is not None
    return serialize_ppats_with_metrics(db, [loaded])[0]


def _apply_assignment(db: Session, user: User, ppat_ids: list[int], section_id: int | None, reason: str, ip: str) -> None:
    target_sec = None
    if section_id is not None:
        target_sec = db.scalar(select(Section).where(Section.id == section_id, Section.section_type == "PENGAWASAN"))
        if not target_sec:
            raise HTTPException(status_code=400, detail="Seksi Pengawasan tujuan tidak valid.")

    ppats_by_id = {
        p.id: p
        for p in db.scalars(
            select(PPATMaster)
            .options(joinedload(PPATMaster.assigned_section))
            .where(PPATMaster.id.in_(set(ppat_ids)))
        ).all()
    }
    seen: set[int] = set()
    for pid in ppat_ids:
        if pid in seen:
            continue
        seen.add(pid)
        ppat = ppats_by_id.get(pid)
        if not ppat:
            continue
        prev_id = ppat.assigned_section_id
        prev_name = ppat.assigned_section.name if ppat.assigned_section else "Belum Di-assign"
        new_id = target_sec.id if target_sec else None
        expected_status = "ASSIGNED" if target_sec else "UNASSIGNED"
        if prev_id == new_id and (ppat.status == "INACTIVE" or ppat.status == expected_status):
            continue
        ppat.assigned_section_id = new_id
        if ppat.status != "INACTIVE":
            ppat.status = expected_status
        db.add(
            PPATAssignmentHistory(
                ppat_id=ppat.id,
                from_section_id=prev_id,
                to_section_id=new_id,
                assigned_by=user.id,
                reason=reason.strip() or "Penugasan wilayah pengawasan oleh Seksi PKD",
            )
        )
        new_name = target_sec.name if target_sec else "Belum Di-assign"
        record_audit(db, user, "PPAT_ASSIGN", "PPAT_MASTER", str(ppat.id), f'Penugasan "{ppat.nama_notaris}" dari {prev_name} ke {new_name}', ip)


@router.post("/ppat/bulk-assign")
def bulk_assign_ppat(
    payload: PPATAssignRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    ids = payload.ppat_ids or []
    if not ids:
        raise HTTPException(status_code=400, detail="Daftar ppat_ids tidak boleh kosong.")
    _apply_assignment(db, user, ids, payload.section_id, payload.reason, get_client_ip(request))
    db.commit()
    return {"ok": True, "count": len(ids)}


@router.post("/ppat/{ppat_id}/assign")
def assign_ppat(
    ppat_id: int,
    payload: PPATAssignRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    if not db.get(PPATMaster, ppat_id):
        raise HTTPException(status_code=404, detail="Data PPAT tidak ditemukan.")
    _apply_assignment(db, user, [ppat_id], payload.section_id, payload.reason, get_client_ip(request))
    db.commit()
    return {"ok": True}


@router.get("/ppat/{ppat_id}/history")
def ppat_history(
    ppat_id: int,
    _user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    items = list(
        db.scalars(
            select(PPATAssignmentHistory)
            .options(
                joinedload(PPATAssignmentHistory.from_section),
                joinedload(PPATAssignmentHistory.to_section),
                joinedload(PPATAssignmentHistory.assigner),
            )
            .where(PPATAssignmentHistory.ppat_id == ppat_id)
            .order_by(PPATAssignmentHistory.assigned_at.desc())
        ).all()
    )
    return [serialize_assignment_history(h) for h in items]


# ==================== ADMIN SECTIONS ====================
@router.get("/admin/sections")
def list_sections(_user: User = Depends(require_roles("PKD")), db: Session = Depends(get_db)):
    return [serialize_section(s) for s in db.scalars(select(Section).order_by(Section.id.asc())).all()]


@router.post("/admin/sections")
def create_section(
    payload: SectionSaveRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    code = re.sub(r"\s+", "_", payload.code.strip().upper())
    if db.scalar(select(Section).where(Section.code == code)):
        raise HTTPException(status_code=409, detail=f"Kode seksi {code} sudah digunakan.")
    sec = Section(code=code, name=payload.name.strip(), section_type=payload.section_type, is_active=payload.is_active)
    db.add(sec)
    db.flush()
    record_audit(db, user, "SECTION_CREATE", "SECTION", str(sec.id), f'Tambah seksi baru "{sec.name}"', get_client_ip(request))
    _commit_or_409(db, f"Kode seksi {code} sudah digunakan.")
    return serialize_section(sec)


@router.patch("/admin/sections/{section_id}")
def update_section(
    section_id: int,
    payload: SectionSaveRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    sec = db.get(Section, section_id)
    if not sec:
        raise HTTPException(status_code=404, detail="Seksi tidak ditemukan.")
    new_code = re.sub(r"\s+", "_", payload.code.strip().upper())
    dup_sec = db.scalar(select(Section).where(Section.code == new_code, Section.id != section_id))
    if dup_sec:
        raise HTTPException(status_code=409, detail=f"Kode seksi {new_code} sudah digunakan oleh seksi lain.")
    sec.code = new_code
    sec.name = payload.name.strip()
    sec.section_type = payload.section_type
    sec.is_active = payload.is_active
    record_audit(db, user, "SECTION_UPDATE", "SECTION", str(sec.id), f'Perbarui seksi "{sec.name}"', get_client_ip(request))
    _commit_or_409(db, f"Kode seksi {new_code} sudah digunakan.")
    return serialize_section(sec)


# ==================== ADMIN USERS ====================
@router.get("/admin/users")
def list_users(_user: User = Depends(require_roles("PKD")), db: Session = Depends(get_db)):
    users = list(db.scalars(select(User).options(joinedload(User.section)).order_by(User.id.asc())).all())
    return [serialize_user(u) for u in users]


def _validate_user_section(db: Session, role: str, section_id: int | None) -> None:
    if role == "PENGAWASAN" and not section_id:
        raise HTTPException(status_code=400, detail="Pegawai berperan PENGAWASAN wajib ditempatkan pada Seksi Pengawasan.")
    if section_id is None:
        return
    sec = db.get(Section, section_id)
    if not sec:
        raise HTTPException(status_code=400, detail="Seksi yang dipilih tidak ditemukan.")
    if role == "PENGAWASAN" and sec.section_type != "PENGAWASAN":
        raise HTTPException(status_code=400, detail="Pegawai berperan PENGAWASAN harus ditempatkan pada seksi bertipe PENGAWASAN.")


@router.post("/admin/users")
def create_user(
    payload: UserSaveRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    uname = payload.username.strip().lower()
    clean_nip = payload.nip.strip() or None
    if db.scalar(select(User).where(User.username == uname)):
        raise HTTPException(status_code=409, detail=f'Username "{uname}" sudah terdaftar.')
    if clean_nip and db.scalar(select(User).where(User.nip == clean_nip)):
        raise HTTPException(status_code=409, detail=f'NIP "{clean_nip}" sudah digunakan akun pegawai lain.')
    _validate_user_section(db, payload.role, payload.section_id)
    if not payload.password or len(payload.password.strip()) < 6:
        raise HTTPException(status_code=400, detail="Kata sandi akun baru minimal 6 karakter.")

    new_user = User(
        username=uname,
        full_name=payload.full_name.strip(),
        nip=clean_nip,
        password_hash=hash_password(payload.password.strip()),
        role=payload.role,
        section_id=payload.section_id,
        is_active=payload.is_active,
    )
    db.add(new_user)
    db.flush()
    record_audit(db, user, "USER_CREATE", "USER", str(new_user.id), f'Buat akun pegawai "{uname}" ({new_user.role})', get_client_ip(request))
    _commit_or_409(db, f'Username "{uname}" atau NIP sudah terdaftar pada akun lain.')
    loaded = db.scalar(select(User).options(joinedload(User.section)).where(User.id == new_user.id))
    assert loaded is not None
    return serialize_user(loaded)


def _active_pkd_count(db: Session) -> int:
    return int(
        db.scalar(
            select(func.count(User.id)).where(User.role == "PKD", User.is_active.is_(True))
        )
        or 0
    )


def _user_has_history(db: Session, user_id: int) -> bool:
    checks = [
        select(func.count(ReportBatch.id)).where(ReportBatch.uploaded_by == user_id),
        select(func.count(AuditLog.id)).where(AuditLog.user_id == user_id),
        select(func.count(PPATAssignmentHistory.id)).where(PPATAssignmentHistory.assigned_by == user_id),
        select(func.count(PPATMaster.id)).where(PPATMaster.created_by == user_id),
        select(func.count(MappingTemplate.id)).where(MappingTemplate.updated_by == user_id),
    ]
    return any((db.scalar(q) or 0) > 0 for q in checks)


@router.patch("/admin/users/{target_user_id}")
def update_user(
    target_user_id: int,
    payload: UserSaveRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    target = db.get(User, target_user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Akun pegawai tidak ditemukan.")
    _validate_user_section(db, payload.role, payload.section_id)
    if target.role == "PKD" and target.is_active and (payload.role != "PKD" or not payload.is_active):
        if _active_pkd_count(db) <= 1:
            raise HTTPException(
                status_code=400,
                detail="Tidak dapat menurunkan role atau menonaktifkan satu-satunya administrator PKD aktif.",
            )

    prev_role = target.role
    pw_changed = False
    if payload.password and payload.password.strip():
        if len(payload.password.strip()) < 6:
            raise HTTPException(status_code=400, detail="Kata sandi baru minimal 6 karakter.")
        target.password_hash = hash_password(payload.password.strip())
        pw_changed = True

    clean_nip = payload.nip.strip() or None
    if clean_nip and db.scalar(select(User).where(User.nip == clean_nip, User.id != target.id)):
        raise HTTPException(status_code=409, detail=f'NIP "{clean_nip}" sudah digunakan akun pegawai lain.')
    target.full_name = payload.full_name.strip()
    target.nip = clean_nip
    target.role = payload.role
    target.section_id = payload.section_id
    target.is_active = payload.is_active

    ip = get_client_ip(request)
    if prev_role != payload.role:
        record_audit(
            db,
            user,
            "USER_ROLE_CHANGE",
            "USER",
            str(target.id),
            f'Ubah role "{target.username}" dari {prev_role} ke {payload.role}',
            ip,
        )
    elif pw_changed:
        record_audit(
            db,
            user,
            "USER_PASSWORD_RESET",
            "USER",
            str(target.id),
            f'Reset kata sandi akun pegawai "{target.username}"',
            ip,
        )
    else:
        record_audit(
            db,
            user,
            "USER_UPDATE",
            "USER",
            str(target.id),
            f'Perbarui akun pegawai "{target.username}" ({target.role})',
            ip,
        )
    _commit_or_409(db, f'NIP "{clean_nip}" sudah digunakan akun pegawai lain.')
    loaded = db.scalar(select(User).options(joinedload(User.section)).where(User.id == target.id))
    assert loaded is not None
    return serialize_user(loaded)


@router.delete("/admin/users/{target_user_id}")
def delete_user(
    target_user_id: int,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    target = db.get(User, target_user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Akun pegawai tidak ditemukan.")
    if target.id == user.id:
        raise HTTPException(status_code=400, detail="Tidak dapat menghapus akun yang sedang digunakan login.")
    if target.role == "PKD" and target.is_active and _active_pkd_count(db) <= 1:
        raise HTTPException(status_code=400, detail="Tidak dapat menghapus satu-satunya administrator PKD aktif.")
    if _user_has_history(db, target.id):
        raise HTTPException(
            status_code=409,
            detail=(
                f'Akun "{target.username}" sudah memiliki riwayat aktivitas/audit atau unggahan sehingga '
                "tidak dapat dihapus permanen. Gunakan Nonaktifkan akun untuk memblokir akses masuk."
            ),
        )

    uname = target.username
    role = target.role
    db.delete(target)
    record_audit(
        db,
        user,
        "USER_DELETE",
        "USER",
        str(target_user_id),
        f'Hapus permanen akun pegawai "{uname}" ({role})',
        get_client_ip(request),
    )
    db.commit()
    return {"ok": True}


# ==================== AUDIT LOGS & MAPPING TEMPLATES ====================
@router.get("/admin/audit-logs")
def list_audit_logs(
    limit: int = Query(200, ge=1, le=1000),
    _user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    logs = list(
        db.scalars(
            select(AuditLog).options(joinedload(AuditLog.user)).order_by(desc(AuditLog.created_at)).limit(limit)
        ).all()
    )
    return [serialize_audit_log(a) for a in logs]


@router.get("/admin/mapping-templates")
def get_mapping_template(
    _user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    tpl = db.scalar(select(MappingTemplate).options(joinedload(MappingTemplate.updater)).where(MappingTemplate.is_default.is_(True)))
    if not tpl:
        raise HTTPException(status_code=404, detail="Template pemetaan tidak ditemukan.")
    return serialize_template(tpl)


@router.put("/admin/mapping-templates")
def update_mapping_template(
    payload: MappingTemplateUpdateRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    tpl = db.scalar(select(MappingTemplate).where(MappingTemplate.is_default.is_(True)))
    if not tpl:
        raise HTTPException(status_code=404, detail="Template pemetaan tidak ditemukan.")
    if payload.sheet_name is not None:
        tpl.sheet_name = payload.sheet_name.strip() or "Format"
    if payload.data_start_row is not None:
        tpl.data_start_row = payload.data_start_row
    if payload.pph_rate_pct is not None:
        tpl.pph_rate_pct = payload.pph_rate_pct
    if payload.pph_tolerance_pct is not None:
        tpl.pph_tolerance_pct = payload.pph_tolerance_pct
    if payload.ntpn_exempt_codes is not None:
        tpl.ntpn_exempt_codes_json = payload.ntpn_exempt_codes
    if payload.aliases is not None:
        tpl.column_map_json = payload.aliases
    tpl.updated_by = user.id
    record_audit(
        db,
        user,
        "TEMPLATE_UPDATE",
        "MAPPING_TEMPLATE",
        str(tpl.id),
        f"Perbarui konfigurasi pemetaan Excel & parameter anomali PPh ({tpl.pph_rate_pct}% ± {tpl.pph_tolerance_pct}%)",
        get_client_ip(request),
    )
    db.commit()
    loaded = db.scalar(select(MappingTemplate).options(joinedload(MappingTemplate.updater)).where(MappingTemplate.id == tpl.id))
    assert loaded is not None
    return serialize_template(loaded)
