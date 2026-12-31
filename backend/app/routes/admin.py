import csv
import io
import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import StreamingResponse
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from ..config import settings
from ..database import get_db
from ..excel_engine import CANONICAL_FIELDS, TEMPLATES_FIELDS_KEY, clean_tax_id, resolve_template_config
from ..models import (
    ARMaster,
    AuditLog,
    MappingTemplate,
    PPATAssignmentHistory,
    PPATMaster,
    ReportBatch,
    Section,
    User,
    WPMaster,
)
from ..schemas import (
    ARSaveRequest,
    MappingTemplateUpdateRequest,
    PPATAssignRequest,
    PPATCreateRequest,
    PPATUpdateRequest,
    SectionSaveRequest,
    UserSaveRequest,
    WPBulkAssignRequest,
    WPSaveRequest,
    WPUpdateRequest,
)
from ..security import get_client_ip, hash_password, record_audit, require_roles
from ..serializers import (
    serialize_ar,
    serialize_assignment_history,
    serialize_audit_log,
    serialize_ppats_with_metrics,
    serialize_wp,
    serialize_section,
    serialize_template,
    serialize_user,
)

router = APIRouter(tags=["admin"])


# ==================== MASTER PPAT & ASSIGNMENT ====================
def _normalize_kabupaten(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    low = raw.strip().lower()
    if "kotabaru" in low or "kota baru" in low:
        return "Kab. Kotabaru"
    if "tanah bumbu" in low or "tanbu" in low or "batulicin" in low:
        return "Kab. Tanah Bumbu"
    if "lainnya" in low or low in ("lain", "lain-lain", "other"):
        return "Lainnya"
    return raw.strip()[:60]


@router.get("/ppat")
def list_ppat(
    status_filter: str | None = Query(None, alias="status"),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    stmt = select(PPATMaster).options(
        joinedload(PPATMaster.assigned_section),
        joinedload(PPATMaster.assigned_ar),
    )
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
    ar = None
    if payload.assigned_ar_id is not None:
        ar = db.get(ARMaster, payload.assigned_ar_id)
        if not ar:
            raise HTTPException(status_code=400, detail="Account Representative (AR) tidak ditemukan.")
    eff_sec_id = payload.assigned_section_id if payload.assigned_section_id is not None else (ar.section_id if ar else None)
    if eff_sec_id is not None:
        sec = db.scalar(
            select(Section).where(Section.id == eff_sec_id, Section.section_type == "PENGAWASAN")
        )
        if not sec:
            raise HTTPException(status_code=400, detail="Seksi Pengawasan tujuan tidak valid.")

    kab = _normalize_kabupaten(payload.kabupaten)
    ppat = PPATMaster(
        nik_notaris=clean_nik,
        nama_notaris=payload.nama_notaris.strip(),
        wilayah_kerja=payload.wilayah_kerja.strip() or kab or "Kab. Tanah Bumbu / Kotabaru",
        kabupaten=kab,
        assigned_section_id=sec.id if sec else None,
        assigned_ar_id=ar.id if ar else None,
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
    loaded = db.scalar(
        select(PPATMaster)
        .options(joinedload(PPATMaster.assigned_section), joinedload(PPATMaster.assigned_ar))
        .where(PPATMaster.id == ppat.id)
    )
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
    ppat = db.scalar(
        select(PPATMaster)
        .options(joinedload(PPATMaster.assigned_section), joinedload(PPATMaster.assigned_ar))
        .where(PPATMaster.id == ppat_id)
    )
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
    if payload.kabupaten is not None:
        ppat.kabupaten = _normalize_kabupaten(payload.kabupaten)
    if "assigned_ar_id" in payload.model_fields_set:
        if payload.assigned_ar_id is not None:
            ar = db.get(ARMaster, payload.assigned_ar_id)
            if not ar:
                raise HTTPException(status_code=400, detail="AR tidak ditemukan.")
            ppat.assigned_ar_id = ar.id
            if ar.section_id and ppat.assigned_section_id is None:
                ppat.assigned_section_id = ar.section_id
                if ppat.status != "INACTIVE":
                    ppat.status = "ASSIGNED"
        else:
            ppat.assigned_ar_id = None
    if payload.status is not None:
        if payload.status == "UNASSIGNED" and ppat.assigned_section_id is not None:
            prev_id = ppat.assigned_section_id
            ppat.assigned_section_id = None
            ppat.assigned_ar_id = None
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
    loaded = db.scalar(
        select(PPATMaster)
        .options(joinedload(PPATMaster.assigned_section), joinedload(PPATMaster.assigned_ar))
        .where(PPATMaster.id == ppat.id)
    )
    assert loaded is not None
    return serialize_ppats_with_metrics(db, [loaded])[0]


def _apply_assignment(
    db: Session,
    user: User,
    ppat_ids: list[int],
    section_id: int | None,
    reason: str,
    ip: str,
    assigned_ar_id: int | None = None,
    update_ar: bool = False,
    kabupaten: str | None = None,
) -> None:
    target_ar = None
    if update_ar and assigned_ar_id is not None:
        target_ar = db.get(ARMaster, assigned_ar_id)
        if not target_ar:
            raise HTTPException(status_code=400, detail="Account Representative (AR) tujuan tidak valid.")
        if section_id is None and target_ar.section_id is not None:
            section_id = target_ar.section_id

    target_sec = None
    if section_id is not None:
        target_sec = db.scalar(select(Section).where(Section.id == section_id, Section.section_type == "PENGAWASAN"))
        if not target_sec:
            raise HTTPException(status_code=400, detail="Seksi Pengawasan tujuan tidak valid.")

    if target_ar and target_sec and target_ar.section_id and target_ar.section_id != target_sec.id:
        raise HTTPException(status_code=400, detail="AR yang dipilih berada pada Seksi Pengawasan yang berbeda.")

    norm_kab = _normalize_kabupaten(kabupaten) if kabupaten is not None else None

    ppats_by_id = {
        p.id: p
        for p in db.scalars(
            select(PPATMaster)
            .options(joinedload(PPATMaster.assigned_section), joinedload(PPATMaster.assigned_ar))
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
        changed = prev_id != new_id or (ppat.status != "INACTIVE" and ppat.status != expected_status)
        if update_ar:
            if ppat.assigned_ar_id != (target_ar.id if target_ar else None):
                changed = True
            ppat.assigned_ar_id = target_ar.id if target_ar else None
        elif prev_id != new_id and ppat.assigned_ar and ppat.assigned_ar.section_id != new_id:
            ppat.assigned_ar_id = None
            changed = True
        if kabupaten is not None:
            if ppat.kabupaten != norm_kab:
                changed = True
            ppat.kabupaten = norm_kab
            if norm_kab:
                ppat.wilayah_kerja = norm_kab
        if not changed:
            continue
        ppat.assigned_section_id = new_id
        if ppat.status != "INACTIVE":
            ppat.status = expected_status
        ar_note = f" (AR: {target_ar.nama})" if target_ar else ""
        kab_note = f" [{norm_kab}]" if norm_kab else ""
        db.add(
            PPATAssignmentHistory(
                ppat_id=ppat.id,
                from_section_id=prev_id,
                to_section_id=new_id,
                assigned_by=user.id,
                reason=(reason.strip() or "Penugasan wilayah pengawasan oleh Seksi PKD") + ar_note + kab_note,
            )
        )
        new_name = target_sec.name if target_sec else "Belum Di-assign"
        record_audit(db, user, "PPAT_ASSIGN", "PPAT_MASTER", str(ppat.id), f'Penugasan "{ppat.nama_notaris}" dari {prev_name} ke {new_name}{ar_note}{kab_note}', ip)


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
    _apply_assignment(
        db,
        user,
        ids,
        payload.section_id,
        payload.reason,
        get_client_ip(request),
        assigned_ar_id=payload.assigned_ar_id,
        update_ar="assigned_ar_id" in payload.model_fields_set,
        kabupaten=payload.kabupaten if "kabupaten" in payload.model_fields_set else None,
    )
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
    _apply_assignment(
        db,
        user,
        [ppat_id],
        payload.section_id,
        payload.reason,
        get_client_ip(request),
        assigned_ar_id=payload.assigned_ar_id,
        update_ar="assigned_ar_id" in payload.model_fields_set,
        kabupaten=payload.kabupaten if "kabupaten" in payload.model_fields_set else None,
    )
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
    if payload.fields is not None:
        if not payload.fields:
            raise HTTPException(status_code=400, detail="Minimal harus ada 1 kolom dalam pemetaan.")
        canonical_keys = {f["key"] for f in CANONICAL_FIELDS}
        clean_fields: list[dict] = []
        clean_aliases: dict[str, list[str]] = {}
        seen_keys: set[str] = set()
        for idx, item in enumerate(payload.fields):
            raw_key = re.sub(r"[^a-z0-9_]+", "_", item.key.strip().lower()).strip("_")
            if not raw_key:
                raw_key = re.sub(r"[^a-z0-9_]+", "_", item.label.strip().lower()).strip("_") or f"kolom_{idx + 1}"
            key = raw_key
            seq = 2
            while key in seen_keys:
                key = f"{raw_key}_{seq}"
                seq += 1
            seen_keys.add(key)
            label = item.label.strip() or key
            petunjuk = item.petunjuk_no.strip() or f"({idx + 5})"
            aliases_list = [a.strip() for a in item.aliases if a.strip()]
            clean_aliases[key] = aliases_list
            clean_fields.append(
                {
                    "key": key,
                    "petunjuk_no": petunjuk,
                    "default_col": idx,
                    "label": label,
                    "required": bool(item.required),
                    "aliases": aliases_list,
                    "is_custom": bool(item.is_custom or key not in canonical_keys),
                }
            )
        new_map = dict(clean_aliases)
        new_map[TEMPLATES_FIELDS_KEY] = clean_fields
        tpl.column_map_json = new_map
    elif payload.aliases is not None:
        existing_fields, existing_aliases = resolve_template_config(tpl.column_map_json)
        merged_aliases = {**existing_aliases, **payload.aliases}
        new_map = dict(merged_aliases)
        if TEMPLATES_FIELDS_KEY in (tpl.column_map_json or {}):
            for f in existing_fields:
                if f["key"] in payload.aliases:
                    f["aliases"] = [a.strip() for a in payload.aliases[f["key"]] if a.strip()]
            new_map[TEMPLATES_FIELDS_KEY] = existing_fields
        tpl.column_map_json = new_map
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


# ==================== MASTER DATA AR ====================
@router.get("/admin/ar")
def list_ar(
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    stmt = select(ARMaster).options(joinedload(ARMaster.section), joinedload(ARMaster.user))
    if user.role == "PENGAWASAN":
        if not user.section_id:
            return []
        stmt = stmt.where(ARMaster.section_id == user.section_id)
    rows = list(db.scalars(stmt.order_by(ARMaster.id.asc())).all())
    return [serialize_ar(r) for r in rows]


@router.post("/admin/ar", status_code=status.HTTP_201_CREATED)
def create_ar(
    payload: ARSaveRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    nip = re.sub(r"\s+", "", payload.nip.strip()) if (payload.nip and payload.nip.strip()) else None
    if nip and db.scalar(select(ARMaster).where(ARMaster.nip == nip)):
        raise HTTPException(status_code=409, detail=f"NIP AR {nip} sudah terdaftar.")
    if payload.section_id is not None:
        sec = db.scalar(select(Section).where(Section.id == payload.section_id, Section.section_type == "PENGAWASAN"))
        if not sec:
            raise HTTPException(status_code=400, detail="Seksi Pengawasan tidak valid.")
    if payload.user_id is not None:
        if not db.get(User, payload.user_id):
            raise HTTPException(status_code=400, detail="Akun user tujuan tidak ditemukan.")
        if db.scalar(select(ARMaster).where(ARMaster.user_id == payload.user_id)):
            raise HTTPException(status_code=409, detail="Akun user tersebut sudah tertaut ke AR lain.")
    ar = ARMaster(
        nip=nip,
        nama=payload.nama.strip(),
        section_id=payload.section_id,
        user_id=payload.user_id,
        is_active=payload.is_active,
    )
    db.add(ar)
    db.flush()
    record_audit(db, user, "AR_CREATE", "AR_MASTER", str(ar.id), f'Tambah Master AR "{ar.nama}"', get_client_ip(request))
    _commit_or_409(db, "NIP AR sudah terdaftar.")
    loaded = db.scalar(
        select(ARMaster)
        .options(joinedload(ARMaster.section), joinedload(ARMaster.user))
        .where(ARMaster.id == ar.id)
    )
    assert loaded is not None
    return serialize_ar(loaded)


@router.patch("/admin/ar/{ar_id}")
def update_ar(
    ar_id: int,
    payload: ARSaveRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    ar = db.get(ARMaster, ar_id)
    if not ar:
        raise HTTPException(status_code=404, detail="Data AR tidak ditemukan.")
    nip = re.sub(r"\s+", "", payload.nip.strip()) if (payload.nip and payload.nip.strip()) else None
    if nip and nip != ar.nip and db.scalar(select(ARMaster).where(ARMaster.nip == nip)):
        raise HTTPException(status_code=409, detail=f"NIP AR {nip} sudah digunakan AR lain.")
    if payload.section_id is not None:
        sec = db.scalar(select(Section).where(Section.id == payload.section_id, Section.section_type == "PENGAWASAN"))
        if not sec:
            raise HTTPException(status_code=400, detail="Seksi Pengawasan tidak valid.")
    if payload.user_id is not None:
        if not db.get(User, payload.user_id):
            raise HTTPException(status_code=400, detail="Akun user tujuan tidak ditemukan.")
        if db.scalar(select(ARMaster).where(ARMaster.user_id == payload.user_id, ARMaster.id != ar_id)):
            raise HTTPException(status_code=409, detail="Akun user tersebut sudah tertaut ke AR lain.")
    ar.nip = nip
    ar.nama = payload.nama.strip()
    ar.section_id = payload.section_id
    ar.user_id = payload.user_id
    ar.is_active = payload.is_active
    record_audit(db, user, "AR_UPDATE", "AR_MASTER", str(ar.id), f'Perbarui Master AR "{ar.nama}"', get_client_ip(request))
    _commit_or_409(db, "NIP AR sudah digunakan.")
    loaded = db.scalar(
        select(ARMaster)
        .options(joinedload(ARMaster.section), joinedload(ARMaster.user))
        .where(ARMaster.id == ar.id)
    )
    assert loaded is not None
    return serialize_ar(loaded)


def _build_template_xlsx(sheet_title: str, headers: list[str], rows: list[list[str]], text_cols: set[int]) -> bytes:
    """Build a styled Excel (.xlsx) import template preserving text format on ID/NIP/NPWP columns."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_title
    header_fill = PatternFill(start_color="061F49", end_color="061F49", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for r_idx, row in enumerate(rows, start=2):
        for c_idx, val in enumerate(row, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=str(val))
            if c_idx in text_cols:
                cell.number_format = "@"
    for col_idx, header in enumerate(headers, start=1):
        max_len = max([len(str(header))] + [len(str(r[col_idx - 1])) for r in rows if col_idx - 1 < len(r)])
        ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = min(max(max_len + 4, 14), 38)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@router.get("/admin/ar/template")
def download_ar_template(
    _user: User = Depends(require_roles("PKD")),
):
    headers = ["nip", "nama", "section_code", "username", "is_active"]
    rows = [
        ["199104122015021001", "Budi Hartono, S.E.", "PENGAWASAN_1", "pengawasan1", "true"],
        ["199308192016122003", "Sari Puspita, A.Md.Pjk.", "PENGAWASAN_2", "", "true"],
    ]
    data = _build_template_xlsx("Master AR", headers, rows, text_cols={1})
    fname = "Contoh_Import_Master_AR.xlsx"
    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"},
    )


async def _read_admin_upload_limited(file: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Ukuran berkas melebihi batas maksimal {max_bytes // (1024 * 1024)} MB.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("/admin/ar/export")
def export_ar_excel(
    _user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    rows_orm = list(
        db.scalars(
            select(ARMaster)
            .options(joinedload(ARMaster.section), joinedload(ARMaster.user))
            .order_by(ARMaster.id.asc())
        ).all()
    )
    headers = ["nip", "nama", "section_code", "section_name", "username", "is_active"]
    rows = [
        [
            ar.nip or "",
            ar.nama,
            ar.section.code if ar.section else "",
            ar.section.name if ar.section else "",
            ar.user.username if ar.user else "",
            "true" if ar.is_active else "false",
        ]
        for ar in rows_orm
    ]
    data = _build_template_xlsx("Master AR", headers, rows, text_cols={1})
    fname = "Master_File_AR.xlsx"
    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"},
    )


@router.post("/admin/ar/import")
async def import_ar_file(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    """Import Master File AR from CSV or Excel (.xlsx). Headers: nip, nama, section_code/seksi, username (optional)."""
    raw = await _read_admin_upload_limited(file, settings.max_upload_bytes)
    fname = (file.filename or "").lower()
    rows_dicts: list[dict[str, str]] = []
    if fname.endswith(".csv"):
        text = raw.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        for r in reader:
            rows_dicts.append({(k or "").strip().lower(): str(v or "").strip() for k, v in r.items()})
    elif fname.endswith((".xlsx", ".xlsm")):
        wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True, read_only=True)
        ws = wb.active
        it = ws.iter_rows(values_only=True)
        headers = [str(c or "").strip().lower() for c in next(it, ())]
        for r in it:
            if not any(v is not None and str(v).strip() for v in r):
                continue
            rows_dicts.append({headers[i]: str(r[i] or "").strip() for i in range(min(len(headers), len(r))) if headers[i]})
        wb.close()
    else:
        raise HTTPException(status_code=400, detail="Format file harus .csv atau .xlsx.")

    sec_by_code = {s.code.upper(): s.id for s in db.scalars(select(Section).where(Section.section_type == "PENGAWASAN")).all()}
    sec_by_name = {s.name.strip().lower(): s.id for s in db.scalars(select(Section).where(Section.section_type == "PENGAWASAN")).all()}
    user_by_uname = {u.username.strip().lower(): u.id for u in db.scalars(select(User)).all()}
    used_user_ids = {
        a.user_id: a.id for a in db.scalars(select(ARMaster).where(ARMaster.user_id.is_not(None))).all()
    }

    created = 0
    updated = 0
    skipped = 0
    for r in rows_dicts:
        nama = r.get("nama") or r.get("nama_ar") or r.get("name") or ""
        if not nama:
            skipped += 1
            continue
        raw_nip = r.get("nip") or ""
        nip = re.sub(r"\s+", "", raw_nip) if raw_nip else None
        sec_key = r.get("section_code") or r.get("seksi") or r.get("section") or ""
        sec_id = sec_by_code.get(sec_key.upper()) or sec_by_name.get(sec_key.lower())
        uname = (r.get("username") or r.get("akun_user") or r.get("akun") or "").strip().lower()
        target_uid = user_by_uname.get(uname) if uname else None
        status_raw = (r.get("is_active") or r.get("status") or "").strip().lower()
        is_active = False if status_raw in ("0", "false", "tidak", "nonaktif", "inactive") else True

        existing = None
        if nip:
            existing = db.scalar(select(ARMaster).where(ARMaster.nip == nip))
        if not existing:
            existing = db.scalar(select(ARMaster).where(func.lower(ARMaster.nama) == nama.lower()))

        if target_uid is not None:
            owner_ar_id = used_user_ids.get(target_uid)
            if owner_ar_id is not None and (not existing or owner_ar_id != existing.id):
                target_uid = None

        if existing:
            existing.nama = nama
            if nip:
                existing.nip = nip
            if sec_id is not None:
                existing.section_id = sec_id
            if target_uid is not None:
                if existing.user_id and existing.user_id in used_user_ids:
                    used_user_ids.pop(existing.user_id, None)
                existing.user_id = target_uid
                used_user_ids[target_uid] = existing.id
            if status_raw:
                existing.is_active = is_active
            updated += 1
        else:
            new_ar = ARMaster(
                nip=nip,
                nama=nama,
                section_id=sec_id,
                user_id=target_uid,
                is_active=is_active,
            )
            db.add(new_ar)
            db.flush()
            if target_uid is not None:
                used_user_ids[target_uid] = new_ar.id
            created += 1

    record_audit(db, user, "AR_IMPORT", "AR_MASTER", f"{created}+{updated}", f"Impor Master File AR: {created} baru, {updated} diperbarui ({skipped} dilewati)", get_client_ip(request))
    db.commit()
    return {"ok": True, "created": created, "updated": updated, "skipped": skipped}


@router.delete("/admin/ar/{ar_id}")
def delete_ar(
    ar_id: int,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    ar = db.get(ARMaster, ar_id)
    if not ar:
        raise HTTPException(status_code=404, detail="Data AR tidak ditemukan.")
    for p in db.scalars(select(PPATMaster).where(PPATMaster.assigned_ar_id == ar_id)).all():
        p.assigned_ar_id = None
    for w in db.scalars(select(WPMaster).where(WPMaster.assigned_ar_id == ar_id)).all():
        w.assigned_ar_id = None
    nama = ar.nama
    db.delete(ar)
    record_audit(db, user, "AR_DELETE", "AR_MASTER", str(ar_id), f'Hapus Master AR "{nama}"', get_client_ip(request))
    db.commit()
    return {"ok": True}


# ==================== MASTER DATA FILE WP ====================
@router.get("/admin/wp")
def list_wp(
    search: str | None = Query(None),
    section_id: str | None = Query(None),
    ar_id: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    stmt = select(WPMaster).options(
        joinedload(WPMaster.assigned_section),
        joinedload(WPMaster.assigned_ar),
    )
    count_stmt = select(func.count(WPMaster.id))
    if user.role == "PENGAWASAN":
        if not user.section_id:
            return {"items": [], "total": 0, "page": page, "page_size": page_size}
        stmt = stmt.where(WPMaster.assigned_section_id == user.section_id)
        count_stmt = count_stmt.where(WPMaster.assigned_section_id == user.section_id)
    elif section_id:
        sec_tokens = [t.strip() for t in section_id.split(",") if t.strip()]
        sec_ids = [int(t) for t in sec_tokens if t.isdigit()]
        inc_null = "UNASSIGNED" in sec_tokens
        conds = []
        if sec_ids:
            conds.append(WPMaster.assigned_section_id.in_(sec_ids))
        if inc_null:
            conds.append(WPMaster.assigned_section_id.is_(None))
        if conds:
            sec_cond = or_(*conds) if len(conds) > 1 else conds[0]
            stmt = stmt.where(sec_cond)
            count_stmt = count_stmt.where(sec_cond)

    if ar_id:
        ar_tokens = [t.strip() for t in ar_id.split(",") if t.strip()]
        ar_ids = [int(t) for t in ar_tokens if t.isdigit()]
        ar_inc_null = "UNASSIGNED" in ar_tokens
        ar_conds = []
        if ar_ids:
            ar_conds.append(WPMaster.assigned_ar_id.in_(ar_ids))
        if ar_inc_null:
            ar_conds.append(WPMaster.assigned_ar_id.is_(None))
        if ar_conds:
            ar_cond = or_(*ar_conds) if len(ar_conds) > 1 else ar_conds[0]
            stmt = stmt.where(ar_cond)
            count_stmt = count_stmt.where(ar_cond)

    if search and search.strip():
        q = f"%{search.strip()}%"
        cond = or_(
            WPMaster.npwp_nik.ilike(q),
            WPMaster.npwp16.ilike(q),
            WPMaster.nik.ilike(q),
            WPMaster.nama_wp.ilike(q),
            WPMaster.kabupaten.ilike(q),
            WPMaster.nama_ar_raw.ilike(q),
            WPMaster.nip_ar_raw.ilike(q),
            WPMaster.kecamatan.ilike(q),
            WPMaster.kelurahan.ilike(q),
        )
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(WPMaster.nama_wp.asc()).offset((page - 1) * page_size).limit(page_size)
        ).all()
    )
    return {"items": [serialize_wp(r) for r in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/admin/wp", status_code=status.HTTP_201_CREATED)
def create_wp(
    payload: WPSaveRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    npwp = clean_tax_id(payload.npwp_nik) or ""
    if not npwp:
        raise HTTPException(status_code=400, detail="NPWP/NIK Wajib Pajak tidak valid.")
    if db.scalar(select(WPMaster).where(WPMaster.npwp_nik == npwp)):
        raise HTTPException(status_code=409, detail=f"NPWP/NIK {npwp} sudah terdaftar di Master File WP.")
    eff_sec_id = payload.assigned_section_id
    if payload.assigned_ar_id is not None:
        ar = db.get(ARMaster, payload.assigned_ar_id)
        if not ar:
            raise HTTPException(status_code=400, detail="AR tidak ditemukan.")
        if eff_sec_id is None:
            eff_sec_id = ar.section_id
    wp = WPMaster(
        npwp_nik=npwp,
        npwp16=clean_tax_id(payload.npwp16, pad16=True) if payload.npwp16 else None,
        nik=clean_tax_id(payload.nik) if payload.nik else None,
        nama_wp=payload.nama_wp.strip(),
        alamat=payload.alamat.strip() if payload.alamat else None,
        kelurahan=payload.kelurahan.strip() if payload.kelurahan else None,
        kecamatan=payload.kecamatan.strip() if payload.kecamatan else None,
        kabupaten=_normalize_kabupaten(payload.kabupaten),
        status_wp=payload.status_wp.strip() if payload.status_wp else None,
        jenis_wp=payload.jenis_wp.strip() if payload.jenis_wp else None,
        assigned_section_id=eff_sec_id,
        assigned_ar_id=payload.assigned_ar_id,
    )
    db.add(wp)
    db.flush()
    record_audit(db, user, "WP_CREATE", "WP_MASTER", str(wp.id), f'Tambah Master WP "{wp.nama_wp}" ({npwp})', get_client_ip(request))
    _commit_or_409(db, f"NPWP/NIK {npwp} sudah terdaftar.")
    loaded = db.scalar(
        select(WPMaster).options(joinedload(WPMaster.assigned_section), joinedload(WPMaster.assigned_ar)).where(WPMaster.id == wp.id)
    )
    assert loaded is not None
    return serialize_wp(loaded)


@router.patch("/admin/wp/{wp_id}")
def update_wp(
    wp_id: int,
    payload: WPUpdateRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    wp = db.get(WPMaster, wp_id)
    if not wp:
        raise HTTPException(status_code=404, detail="Data WP tidak ditemukan.")
    if payload.nama_wp is not None and payload.nama_wp.strip():
        wp.nama_wp = payload.nama_wp.strip()
    if "npwp16" in payload.model_fields_set:
        wp.npwp16 = clean_tax_id(payload.npwp16, pad16=True) if payload.npwp16 else None
    if "nik" in payload.model_fields_set:
        wp.nik = clean_tax_id(payload.nik) if payload.nik else None
    if "alamat" in payload.model_fields_set:
        wp.alamat = payload.alamat.strip() if payload.alamat else None
    if "kelurahan" in payload.model_fields_set:
        wp.kelurahan = payload.kelurahan.strip() if payload.kelurahan else None
    if "kecamatan" in payload.model_fields_set:
        wp.kecamatan = payload.kecamatan.strip() if payload.kecamatan else None
    if "status_wp" in payload.model_fields_set:
        wp.status_wp = payload.status_wp.strip() if payload.status_wp else None
    if "jenis_wp" in payload.model_fields_set:
        wp.jenis_wp = payload.jenis_wp.strip() if payload.jenis_wp else None
    if "kabupaten" in payload.model_fields_set:
        wp.kabupaten = _normalize_kabupaten(payload.kabupaten)
    if "assigned_ar_id" in payload.model_fields_set:
        if payload.assigned_ar_id is not None:
            ar = db.get(ARMaster, payload.assigned_ar_id)
            if not ar:
                raise HTTPException(status_code=400, detail="AR tidak ditemukan.")
            wp.assigned_ar_id = ar.id
            if "assigned_section_id" not in payload.model_fields_set and ar.section_id:
                wp.assigned_section_id = ar.section_id
        else:
            wp.assigned_ar_id = None
    if "assigned_section_id" in payload.model_fields_set:
        wp.assigned_section_id = payload.assigned_section_id
    record_audit(db, user, "WP_UPDATE", "WP_MASTER", str(wp.id), f'Perbarui/assign Master WP "{wp.nama_wp}" ({wp.npwp_nik})', get_client_ip(request))
    db.commit()
    loaded = db.scalar(
        select(WPMaster).options(joinedload(WPMaster.assigned_section), joinedload(WPMaster.assigned_ar)).where(WPMaster.id == wp.id)
    )
    assert loaded is not None
    return serialize_wp(loaded)


@router.post("/admin/wp/bulk-assign")
def bulk_assign_wp(
    payload: WPBulkAssignRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    if not payload.wp_ids:
        raise HTTPException(status_code=400, detail="Pilih minimal satu Wajib Pajak.")
    sec_id = payload.assigned_section_id
    ar_id = payload.assigned_ar_id
    if ar_id is not None:
        ar = db.get(ARMaster, ar_id)
        if not ar:
            raise HTTPException(status_code=400, detail="AR tidak ditemukan.")
        if sec_id is None:
            sec_id = ar.section_id
    rows = list(db.scalars(select(WPMaster).where(WPMaster.id.in_(set(payload.wp_ids)))).all())
    for wp in rows:
        if "assigned_section_id" in payload.model_fields_set or sec_id is not None:
            wp.assigned_section_id = sec_id
        if "assigned_ar_id" in payload.model_fields_set:
            wp.assigned_ar_id = ar_id
    record_audit(db, user, "WP_BULK_ASSIGN", "WP_MASTER", str(len(rows)), f"Bulk assign {len(rows)} Wajib Pajak", get_client_ip(request))
    db.commit()
    return {"ok": True, "count": len(rows)}


@router.get("/admin/wp/template")
def download_wp_template(
    _user: User = Depends(require_roles("PKD")),
):
    headers = [
        "NPWP",
        "NPWP16",
        "NOMOR_IDENTITAS_AKTA",
        "NAMA_WP",
        "ALAMAT",
        "KELURAHAN",
        "KECAMATAN",
        "KOTA",
        "STATUS_WP",
        "JENIS_WP",
        "NIP_AR",
        "NAMA_AR",
    ]
    rows = [
        [
            "6310010000934442",
            "0063100100009344",
            "6310011204780001",
            "Aditya Pratama",
            "Jl. Raya Batulicin No. 12",
            "Batulicin",
            "Batulicin",
            "Kab. Tanah Bumbu",
            "NORMAL",
            "OP",
            "199104122015021001",
            "Budi Hartono, S.E.",
        ],
        [
            "0123456789734000",
            "0012345678973400",
            "",
            "PT Batulicin Mandiri Sejahtera",
            "Jl. Transmigrasi Km. 4",
            "Bersujud",
            "Simpang Empat",
            "Kab. Tanah Bumbu",
            "NORMAL",
            "BADAN",
            "199308192016122003",
            "Sari Puspita, A.Md.Pjk.",
        ],
    ]
    data = _build_template_xlsx("Master WP", headers, rows, text_cols={1, 2, 3, 11})
    fname = "Contoh_Import_Master_WP.xlsx"
    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"},
    )


@router.get("/admin/wp/export")
def export_wp_excel(
    search: str | None = Query(None),
    section_id: str | None = Query(None),
    ar_id: str | None = Query(None),
    _user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    stmt = select(WPMaster).options(
        joinedload(WPMaster.assigned_section),
        joinedload(WPMaster.assigned_ar),
    )
    if section_id:
        sec_tokens = [t.strip() for t in section_id.split(",") if t.strip()]
        sec_ids = [int(t) for t in sec_tokens if t.isdigit()]
        conds = []
        if sec_ids:
            conds.append(WPMaster.assigned_section_id.in_(sec_ids))
        if "UNASSIGNED" in sec_tokens:
            conds.append(WPMaster.assigned_section_id.is_(None))
        if conds:
            stmt = stmt.where(or_(*conds) if len(conds) > 1 else conds[0])
    if ar_id:
        ar_tokens = [t.strip() for t in ar_id.split(",") if t.strip()]
        ar_ids_list = [int(t) for t in ar_tokens if t.isdigit()]
        conds = []
        if ar_ids_list:
            conds.append(WPMaster.assigned_ar_id.in_(ar_ids_list))
        if "UNASSIGNED" in ar_tokens:
            conds.append(WPMaster.assigned_ar_id.is_(None))
        if conds:
            stmt = stmt.where(or_(*conds) if len(conds) > 1 else conds[0])
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                WPMaster.npwp_nik.ilike(q),
                WPMaster.npwp16.ilike(q),
                WPMaster.nik.ilike(q),
                WPMaster.nama_wp.ilike(q),
                WPMaster.kabupaten.ilike(q),
                WPMaster.kecamatan.ilike(q),
                WPMaster.kelurahan.ilike(q),
            )
        )
    rows_orm = list(db.scalars(stmt.order_by(WPMaster.id.asc())).all())
    headers = [
        "NPWP", "NPWP16", "NOMOR_IDENTITAS_AKTA", "NAMA_WP", "ALAMAT",
        "KELURAHAN", "KECAMATAN", "KOTA", "STATUS_WP", "JENIS_WP",
        "SEKSI", "NIP_AR", "NAMA_AR",
    ]
    rows = [
        [
            wp.npwp_nik or "",
            wp.npwp16 or "",
            wp.nik or "",
            wp.nama_wp,
            wp.alamat or "",
            wp.kelurahan or "",
            wp.kecamatan or "",
            wp.kabupaten or "",
            wp.status_wp or "",
            wp.jenis_wp or "",
            wp.assigned_section.name if wp.assigned_section else "",
            (wp.assigned_ar.nip if wp.assigned_ar else wp.nip_ar_raw) or "",
            (wp.assigned_ar.nama if wp.assigned_ar else wp.nama_ar_raw) or "",
        ]
        for wp in rows_orm
    ]
    data = _build_template_xlsx("Master WP", headers, rows, text_cols={1, 2, 3, 12})
    fname = "Master_File_WP.xlsx"
    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"},
    )


@router.post("/admin/wp/import")
async def import_wp_file(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    """Import DJP Master File WP (57-col .xlsx/.csv) or simple CSV.
    Recognized DJP headers: NPWP, NPWP16, NOMOR_IDENTITAS_AKTA, NAMA_WP, ALAMAT,
    KELURAHAN, KECAMATAN, KOTA, STATUS_WP, JENIS_WP, NIP_AR, NAMA_AR.
    """
    raw = await _read_admin_upload_limited(file, settings.max_upload_bytes)
    fname = (file.filename or "").lower()
    rows_dicts: list[dict[str, str]] = []
    if fname.endswith(".csv"):
        text = raw.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        for r in reader:
            rows_dicts.append({(k or "").strip().lower(): str(v or "").strip() for k, v in r.items()})
    elif fname.endswith((".xlsx", ".xlsm")):
        wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True, read_only=True)
        ws = wb.active
        it = ws.iter_rows(values_only=True)
        headers = [str(c or "").strip().lower() for c in next(it, ())]
        for r in it:
            if not any(v is not None and str(v).strip() for v in r):
                continue
            rows_dicts.append(
                {
                    headers[i]: ("" if r[i] is None else str(r[i]).strip())
                    for i in range(min(len(headers), len(r)))
                    if headers[i]
                }
            )
        wb.close()
    else:
        raise HTTPException(status_code=400, detail="Format file harus .csv atau .xlsx.")

    sec_by_code = {s.code.upper(): s.id for s in db.scalars(select(Section)).all()}
    sec_by_name = {s.name.strip().lower(): s.id for s in db.scalars(select(Section)).all()}
    ar_by_nip = {a.nip: a for a in db.scalars(select(ARMaster)).all() if a.nip}
    ar_by_name = {a.nama.strip().lower(): a for a in db.scalars(select(ARMaster)).all()}

    created = 0
    updated = 0
    ars_created = 0
    for r in rows_dicts:
        raw_npwp = r.get("npwp") or r.get("npwp_nik") or r.get("npwp16") or r.get("nomor_identitas_akta") or r.get("nik") or ""
        npwp = clean_tax_id(raw_npwp) or ""
        nama = r.get("nama_wp") or r.get("nama") or ""
        if not npwp or not nama:
            continue

        npwp16 = clean_tax_id(r.get("npwp16"), pad16=True) if r.get("npwp16") else None
        nik = clean_tax_id(r.get("nomor_identitas_akta") or r.get("nik")) if (r.get("nomor_identitas_akta") or r.get("nik")) else None
        kelurahan = r.get("kelurahan") or None
        kecamatan = r.get("kecamatan") or None
        kab = _normalize_kabupaten(r.get("kota") or r.get("kabupaten") or r.get("wilayah"))
        status_wp = r.get("status_wp") or None
        jenis_wp = r.get("jenis_wp") or None
        nip_ar_raw = re.sub(r"\s+", "", r.get("nip_ar") or r.get("ar_nip") or "") or None
        nama_ar_raw = (r.get("nama_ar") or r.get("ar") or "").strip() or None

        sec_key = r.get("section_code") or r.get("seksi") or ""
        sec_id = sec_by_code.get(sec_key.upper()) or sec_by_name.get(sec_key.lower())

        ar_obj = None
        if nip_ar_raw and nip_ar_raw in ar_by_nip:
            ar_obj = ar_by_nip[nip_ar_raw]
        elif nama_ar_raw and nama_ar_raw.lower() in ar_by_name:
            ar_obj = ar_by_name[nama_ar_raw.lower()]
        elif nip_ar_raw or nama_ar_raw:
            # Auto-register newly discovered AR from DJP Master File WP so PKD can assign Seksi / link user later
            ar_obj = ARMaster(
                nip=nip_ar_raw,
                nama=nama_ar_raw or f"AR {nip_ar_raw}",
                section_id=sec_id,
                is_active=True,
            )
            db.add(ar_obj)
            db.flush()
            if nip_ar_raw:
                ar_by_nip[nip_ar_raw] = ar_obj
            ar_by_name[ar_obj.nama.strip().lower()] = ar_obj
            ars_created += 1

        if ar_obj and not sec_id and ar_obj.section_id:
            sec_id = ar_obj.section_id

        existing = db.scalar(select(WPMaster).where(WPMaster.npwp_nik == npwp))
        if existing:
            existing.nama_wp = nama
            if npwp16:
                existing.npwp16 = npwp16
            if nik:
                existing.nik = nik
            if r.get("alamat"):
                existing.alamat = r["alamat"]
            if kelurahan:
                existing.kelurahan = kelurahan
            if kecamatan:
                existing.kecamatan = kecamatan
            if kab:
                existing.kabupaten = kab
            if status_wp:
                existing.status_wp = status_wp
            if jenis_wp:
                existing.jenis_wp = jenis_wp
            if nip_ar_raw:
                existing.nip_ar_raw = nip_ar_raw
            if nama_ar_raw:
                existing.nama_ar_raw = nama_ar_raw
            if sec_id:
                existing.assigned_section_id = sec_id
            if ar_obj:
                existing.assigned_ar_id = ar_obj.id
            updated += 1
        else:
            db.add(
                WPMaster(
                    npwp_nik=npwp,
                    npwp16=npwp16,
                    nik=nik,
                    nama_wp=nama,
                    alamat=r.get("alamat") or None,
                    kelurahan=kelurahan,
                    kecamatan=kecamatan,
                    kabupaten=kab,
                    status_wp=status_wp,
                    jenis_wp=jenis_wp,
                    nip_ar_raw=nip_ar_raw,
                    nama_ar_raw=nama_ar_raw,
                    assigned_section_id=sec_id,
                    assigned_ar_id=ar_obj.id if ar_obj else None,
                )
            )
            created += 1

    record_audit(
        db,
        user,
        "WP_IMPORT",
        "WP_MASTER",
        f"{created}+{updated}",
        f"Impor Master File WP: {created} baru, {updated} diperbarui, {ars_created} AR baru terdaftar otomatis",
        get_client_ip(request),
    )
    db.commit()
    return {"ok": True, "created": created, "updated": updated, "ars_created": ars_created}


@router.delete("/admin/wp/{wp_id}")
def delete_wp(
    wp_id: int,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    wp = db.get(WPMaster, wp_id)
    if not wp:
        raise HTTPException(status_code=404, detail="Data WP tidak ditemukan.")
    label = f"{wp.nama_wp} ({wp.npwp_nik})"
    db.delete(wp)
    record_audit(db, user, "WP_DELETE", "WP_MASTER", str(wp_id), f'Hapus Master WP "{label}"', get_client_ip(request))
    db.commit()
    return {"ok": True}
