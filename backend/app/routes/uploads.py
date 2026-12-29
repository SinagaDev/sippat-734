from datetime import timedelta
from pathlib import Path
import re
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from openpyxl.utils import get_column_letter
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from ..config import settings
from ..database import get_db
from ..excel_engine import (
    clean_tax_id,
    compute_sha256,
    extract_rows_with_mapping,
    load_resolved_grid,
    month_label,
    parse_workbook_bytes,
)
from ..models import MappingTemplate, PPATMaster, PPATTransaction, ReportBatch, User, utcnow
from ..schemas import UploadRemapRequest
from ..security import get_client_ip, record_audit, require_roles
from ..seed import ensure_default_template
from ..serializers import serialize_batch

router = APIRouter(tags=["uploads"])

ALLOWED_EXTS = {".xlsx", ".xlsm"}


def _serialize_staging(batch: ReportBatch, existing_ppat: PPATMaster | None) -> dict:
    payload = serialize_batch(batch)
    if existing_ppat:
        payload["ppat_id"] = existing_ppat.id
        payload["nama_notaris"] = existing_ppat.nama_notaris
        payload["assigned_section_id"] = existing_ppat.assigned_section_id
        payload["assigned_section_name"] = existing_ppat.assigned_section.name if existing_ppat.assigned_section else None
    return payload


def _get_default_template(db: Session) -> MappingTemplate:
    return ensure_default_template(db)


def _get_batch_full(db: Session, batch_id: int) -> ReportBatch | None:
    return db.scalar(
        select(ReportBatch)
        .options(
            joinedload(ReportBatch.ppat).joinedload(PPATMaster.assigned_section),
            joinedload(ReportBatch.uploader),
        )
        .where(ReportBatch.id == batch_id)
    )


def _summarize_batch_stats(txs: list[dict], issues: list[dict]) -> dict:
    errors = sum(1 for i in issues if i["severity"] == "ERROR")
    warnings = sum(1 for i in issues if i["severity"] == "WARNING")
    return {
        "total_rows": len(txs),
        "valid_rows": len(txs) if errors == 0 else max(0, len(txs) - errors),
        "warning_count": warnings,
        "error_count": errors,
        "anomaly_below_njop": sum(1 for t in txs if t["flag_below_njop"]),
        "anomaly_missing_ntpn": sum(1 for t in txs if t["flag_missing_ntpn"]),
        "anomaly_tax_mismatch": sum(1 for t in txs if t["flag_tax_rate_mismatch"]),
        "anomaly_out_of_period": sum(1 for t in txs if t["flag_out_of_period"]),
        "total_nilai_pengalihan": sum(t["nilai_pengalihan"] for t in txs),
        "total_njop": sum(t["total_njop"] for t in txs),
        "total_setoran": sum(t["jumlah_setoran"] for t in txs),
    }


def _remove_raw_file_if_unreferenced(db: Session, stored_path: str | None) -> None:
    if not stored_path:
        return
    active_refs = db.scalar(
        select(func.count(ReportBatch.id)).where(
            ReportBatch.stored_path == stored_path,
            ReportBatch.status.in_(("STAGING", "COMMITTED")),
        )
    )
    if (active_refs or 0) > 0:
        return
    raw_dir = settings.raw_upload_path.resolve()
    candidate = (raw_dir / stored_path).resolve()
    if candidate.is_relative_to(raw_dir) and candidate.is_file():
        candidate.unlink(missing_ok=True)


def cleanup_stale_uploads(db: Session, max_staging_hours: int = 24) -> None:
    cutoff = utcnow() - timedelta(hours=max_staging_hours)
    stale_staging = list(
        db.scalars(
            select(ReportBatch).where(
                ReportBatch.status == "STAGING",
                ReportBatch.uploaded_at < cutoff,
            )
        ).all()
    )
    for b in stale_staging:
        b.status = "CANCELLED"
    if stale_staging:
        db.commit()

    cancelled_paths = list(
        db.scalars(
            select(ReportBatch.stored_path)
            .where(ReportBatch.status == "CANCELLED")
            .distinct()
        ).all()
    )
    for sp in cancelled_paths:
        _remove_raw_file_if_unreferenced(db, sp)


@router.get("/uploads")
def list_uploads(
    user: User = Depends(require_roles("PELAYANAN", "PKD")),
    db: Session = Depends(get_db),
):
    stmt = (
        select(ReportBatch)
        .options(
            joinedload(ReportBatch.ppat).joinedload(PPATMaster.assigned_section),
            joinedload(ReportBatch.uploader),
        )
        .where(ReportBatch.status != "CANCELLED")
        .order_by(ReportBatch.uploaded_at.desc())
    )
    if user.role == "PELAYANAN":
        stmt = stmt.where(ReportBatch.uploaded_by == user.id)
    batches = list(db.scalars(stmt).all())
    return [serialize_batch(b) for b in batches]


async def _read_upload_limited(file: UploadFile, max_bytes: int, chunk_size: int = 1024 * 1024) -> bytes:
    buf = bytearray()
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Ukuran berkas melebihi batas maksimum {settings.MAX_UPLOAD_MB} MB.",
            )
    return bytes(buf)


@router.post("/uploads/preview")
async def preview_upload(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(require_roles("PELAYANAN", "PKD")),
    db: Session = Depends(get_db),
):
    orig_name = Path(file.filename or "laporan.xlsx").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Format berkas ditolak. Hanya mendukung file Excel .xlsx atau .xlsm.",
        )

    data = await _read_upload_limited(file, settings.max_upload_bytes)

    tpl = _get_default_template(db)
    try:
        parsed = parse_workbook_bytes(
            data=data,
            preferred_sheet=tpl.sheet_name,
            aliases=dict(tpl.column_map_json or {}),
            pph_rate_pct=float(tpl.pph_rate_pct),
            pph_tolerance_pct=float(tpl.pph_tolerance_pct),
            ntpn_exempt_codes=list(tpl.ntpn_exempt_codes_json or ["APHT", "WARIS"]),
            default_data_start_row=int(tpl.data_start_row or 8),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    sha256 = compute_sha256(data)
    stored_filename = f"{uuid.uuid4().hex}{ext}"
    stored_path = settings.raw_upload_path / stored_filename
    stored_path.write_bytes(data)

    nik = parsed["raw_nik_notaris"]
    nama = parsed["raw_nama_notaris"]
    existing_ppat = db.scalar(select(PPATMaster).where(PPATMaster.nik_notaris == nik)) if nik else None

    prior_active_id: int | None = None
    dup_hash_id: int | None = None

    if existing_ppat:
        active_prior = db.scalar(
            select(ReportBatch).where(
                ReportBatch.status == "COMMITTED",
                ReportBatch.ppat_id == existing_ppat.id,
                ReportBatch.period_year == parsed["period_year"],
                ReportBatch.period_month == parsed["period_month"],
            )
        )
        prior_active_id = active_prior.id if active_prior else None

    dup_match = db.scalar(
        select(ReportBatch).where(ReportBatch.status == "COMMITTED", ReportBatch.file_sha256 == sha256)
    )
    if dup_match:
        dup_hash_id = dup_match.id

    stats = _summarize_batch_stats(parsed["transactions"], parsed["issues"])
    batch = ReportBatch(
        # Keep ppat_id NULL while STAGING so uq_batch_ppat_period_ver never blocks re-uploads before commit
        ppat_id=None,
        period_year=parsed["period_year"],
        period_month=parsed["period_month"],
        version_no=1,
        is_active_version=False,
        replaces_batch_id=prior_active_id,
        duplicate_sha256_batch_id=dup_hash_id,
        original_filename=orig_name,
        stored_path=stored_filename,
        file_size_bytes=len(data),
        file_sha256=sha256,
        mime_type=file.content_type or "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        status="STAGING",
        mapping_mode=parsed["mapping_mode"],
        sheet_name=parsed["sheet_name"],
        data_start_row=parsed["data_start_row"],
        mapping_snapshot_json=parsed["column_mappings"],
        available_columns_json=parsed["available_columns"],
        issues_json=parsed["issues"],
        raw_nama_notaris=nama,
        raw_nik_notaris=nik,
        is_new_ppat=existing_ppat is None,
        uploaded_by=user.id,
        **stats,
    )
    db.add(batch)
    db.flush()
    record_audit(
        db,
        user,
        "UPLOAD_PREVIEW",
        "REPORT_BATCH",
        str(batch.id),
        f'Unggah & validasi staging "{orig_name}" ({batch.total_rows} baris, SHA-256 {sha256[:10]})',
        get_client_ip(request),
    )
    db.commit()

    full_batch = _get_batch_full(db, batch.id)
    assert full_batch is not None
    return {
        "batch": _serialize_staging(full_batch, existing_ppat),
        "previewRows": parsed["transactions"],
    }


@router.post("/uploads/{batch_id}/remap")
def remap_upload(
    batch_id: int,
    payload: UploadRemapRequest,
    user: User = Depends(require_roles("PELAYANAN", "PKD")),
    db: Session = Depends(get_db),
):
    batch = _get_batch_full(db, batch_id)
    if not batch or batch.status != "STAGING":
        raise HTTPException(status_code=404, detail="Data staging tidak ditemukan atau sudah dipublikasikan.")
    if user.role == "PELAYANAN" and batch.uploaded_by != user.id:
        raise HTTPException(status_code=403, detail="Tidak berwenang mengubah staging milik pegawai lain.")

    stored_file = settings.raw_upload_path / batch.stored_path
    if not stored_file.exists():
        raise HTTPException(status_code=404, detail="Berkas Excel staging tidak ditemukan di server.")

    if payload.nik_notaris is not None:
        batch.raw_nik_notaris = clean_tax_id(payload.nik_notaris, pad16=True) or ""
    if payload.nama_notaris is not None:
        batch.raw_nama_notaris = payload.nama_notaris.strip()
    if payload.period_month is not None:
        batch.period_month = payload.period_month
    if payload.period_year is not None:
        batch.period_year = payload.period_year
    if payload.data_start_row is not None:
        batch.data_start_row = payload.data_start_row

    mappings = list(batch.mapping_snapshot_json or [])
    avail_cols = list(batch.available_columns_json or [])
    if payload.column_overrides:
        batch.mapping_mode = "MANUAL_REMAP"
        updated_mappings = []
        for entry in mappings:
            key = entry["canonical_key"]
            if key in payload.column_overrides:
                col_idx = payload.column_overrides[key]
                if col_idx is None:
                    entry = {
                        **entry,
                        "excel_col_index": None,
                        "excel_col_letter": None,
                        "excel_header_raw": None,
                        "confidence": 0,
                        "match_mode": "UNMAPPED",
                    }
                else:
                    avail = next((a for a in avail_cols if a["col_index"] == col_idx), None)
                    letter = get_column_letter(col_idx + 1)
                    entry = {
                        **entry,
                        "excel_col_index": col_idx,
                        "excel_col_letter": letter,
                        "excel_header_raw": avail["header_text"] if avail else f"Kolom {letter}",
                        "confidence": 100,
                        "match_mode": "MANUAL",
                    }
            updated_mappings.append(entry)
        mappings = updated_mappings
        batch.mapping_snapshot_json = mappings

    tpl = _get_default_template(db)
    _, grid = load_resolved_grid(stored_file.read_bytes(), batch.sheet_name)
    txs, issues = extract_rows_with_mapping(
        grid=grid,
        data_start_row=batch.data_start_row,
        column_mappings=mappings,
        nama_notaris=batch.raw_nama_notaris,
        nik_notaris=batch.raw_nik_notaris,
        period_month=batch.period_month,
        period_year=batch.period_year,
        pph_rate_pct=float(tpl.pph_rate_pct),
        pph_tolerance_pct=float(tpl.pph_tolerance_pct),
        ntpn_exempt_codes=list(tpl.ntpn_exempt_codes_json or ["APHT", "WARIS"]),
    )

    existing_ppat = db.scalar(select(PPATMaster).where(PPATMaster.nik_notaris == batch.raw_nik_notaris)) if batch.raw_nik_notaris else None
    batch.ppat_id = None
    batch.is_new_ppat = existing_ppat is None

    prior_active_id: int | None = None
    if existing_ppat:
        act = db.scalar(
            select(ReportBatch).where(
                ReportBatch.status == "COMMITTED",
                ReportBatch.ppat_id == existing_ppat.id,
                ReportBatch.period_year == batch.period_year,
                ReportBatch.period_month == batch.period_month,
            )
        )
        prior_active_id = act.id if act else None

    batch.version_no = 1
    batch.replaces_batch_id = prior_active_id
    batch.issues_json = issues
    stats = _summarize_batch_stats(txs, issues)
    for k, v in stats.items():
        setattr(batch, k, v)

    db.commit()
    full_batch = _get_batch_full(db, batch.id)
    assert full_batch is not None
    return {
        "batch": _serialize_staging(full_batch, existing_ppat),
        "previewRows": txs,
    }


@router.post("/uploads/{batch_id}/commit")
def commit_upload(
    batch_id: int,
    request: Request,
    user: User = Depends(require_roles("PELAYANAN", "PKD")),
    db: Session = Depends(get_db),
):
    batch = _get_batch_full(db, batch_id)
    if not batch or batch.status != "STAGING":
        raise HTTPException(status_code=404, detail="Batch staging tidak ditemukan.")
    if user.role == "PELAYANAN" and batch.uploaded_by != user.id:
        raise HTTPException(status_code=403, detail="Tidak berwenang mempublikasikan staging milik pegawai lain.")
    if batch.error_count > 0:
        raise HTTPException(
            status_code=400,
            detail="Masih terdapat blocking error. Perbaiki pemetaan atau file Excel sebelum menyimpan.",
        )

    stored_file = settings.raw_upload_path / batch.stored_path
    if not stored_file.exists():
        raise HTTPException(status_code=404, detail="Berkas Excel staging tidak ditemukan di server.")

    tpl = _get_default_template(db)
    _, grid = load_resolved_grid(stored_file.read_bytes(), batch.sheet_name)
    txs, issues = extract_rows_with_mapping(
        grid=grid,
        data_start_row=batch.data_start_row,
        column_mappings=list(batch.mapping_snapshot_json or []),
        nama_notaris=batch.raw_nama_notaris,
        nik_notaris=batch.raw_nik_notaris,
        period_month=batch.period_month,
        period_year=batch.period_year,
        pph_rate_pct=float(tpl.pph_rate_pct),
        pph_tolerance_pct=float(tpl.pph_tolerance_pct),
        ntpn_exempt_codes=list(tpl.ntpn_exempt_codes_json or ["APHT", "WARIS"]),
    )
    if any(i["severity"] == "ERROR" for i in issues):
        raise HTTPException(status_code=400, detail="Validasi ulang menemukan error penghalang pada berkas.")

    clean_nik = clean_tax_id(batch.raw_nik_notaris, pad16=True) or ""
    if not re.fullmatch(r"\d{16}", clean_nik):
        raise HTTPException(
            status_code=400,
            detail="NIK Notaris wajib tepat 16 digit angka sebelum laporan dapat disimpan.",
        )
    batch.raw_nik_notaris = clean_nik

    # 1. Auto-create PPATMaster as UNASSIGNED when NIK Notaris is new (row-lock on MySQL to avoid commit races)
    try:
        ppat = db.scalar(
            select(PPATMaster).where(PPATMaster.nik_notaris == clean_nik).with_for_update()
        )
        is_new_ppat = False
        if not ppat:
            is_new_ppat = True
            ppat = PPATMaster(
                nik_notaris=clean_nik,
                nama_notaris=batch.raw_nama_notaris or f"PPAT {clean_nik}",
                wilayah_kerja="Belum ditentukan (otomatis dari unggahan)",
                assigned_section_id=None,
                status="UNASSIGNED",
                auto_created=True,
                created_by=user.id,
            )
            db.add(ppat)
            db.flush()

        # 2. Replace existing report for the same (ppat_id, year, month) — no multi-version history
        prior_batches = list(
            db.scalars(
                select(ReportBatch).where(
                    ReportBatch.id != batch.id,
                    ReportBatch.ppat_id == ppat.id,
                    ReportBatch.period_year == batch.period_year,
                    ReportBatch.period_month == batch.period_month,
                    ReportBatch.status == "COMMITTED",
                )
            ).all()
        )
        replaced = len(prior_batches) > 0
        old_raw_paths = [b.stored_path for b in prior_batches if b.stored_path and b.stored_path != batch.stored_path]

        if prior_batches:
            prior_ids = [b.id for b in prior_batches]
            batch.replaces_batch_id = None
            db.execute(
                update(ReportBatch)
                .where(ReportBatch.replaces_batch_id.in_(prior_ids))
                .values(replaces_batch_id=None)
            )
            db.execute(delete(PPATTransaction).where(PPATTransaction.batch_id.in_(prior_ids)))
            db.execute(delete(ReportBatch).where(ReportBatch.id.in_(prior_ids)))
            db.flush()

        # 3. Commit final batch & insert transactions atomically
        batch.ppat_id = ppat.id
        batch.is_new_ppat = is_new_ppat
        batch.version_no = 1
        batch.replaces_batch_id = None
        batch.is_active_version = True
        batch.status = "COMMITTED"
        batch.committed_at = utcnow()
        batch.issues_json = issues
        stats = _summarize_batch_stats(txs, issues)
        for k, v in stats.items():
            setattr(batch, k, v)

        if txs:
            db.execute(
                insert(PPATTransaction),
                [
                    {
                        "batch_id": batch.id,
                        "ppat_id": ppat.id,
                        "period_year": batch.period_year,
                        "period_month": batch.period_month,
                        "version_no": 1,
                        "is_active_version": True,
                        "row_no": row["row_no"],
                        "no_akta": row["no_akta"],
                        "tgl_akta": row["tgl_akta"],
                        "jenis_transaksi": row["jenis_transaksi"],
                        "jenis_transaksi_code": row["jenis_transaksi_code"],
                        "penjual_nama": row["penjual_nama"],
                        "penjual_npwp_nik": row["penjual_npwp_nik"],
                        "penjual_alamat": row["penjual_alamat"],
                        "penjual_desa_kel": row["penjual_desa_kel"],
                        "penjual_kec": row["penjual_kec"],
                        "pembeli_nama": row["pembeli_nama"],
                        "pembeli_npwp_nik": row["pembeli_npwp_nik"],
                        "pembeli_alamat": row["pembeli_alamat"],
                        "pembeli_desa_kel": row["pembeli_desa_kel"],
                        "pembeli_kec": row["pembeli_kec"],
                        "objek_alamat": row["objek_alamat"],
                        "objek_desa_kel": row["objek_desa_kel"],
                        "objek_kec": row["objek_kec"],
                        "luas_tanah_m2": row["luas_tanah_m2"],
                        "luas_bangunan_m2": row["luas_bangunan_m2"],
                        "nop": row["nop"],
                        "njop_tanah": row["njop_tanah"],
                        "njop_bangunan": row["njop_bangunan"],
                        "total_njop": row["total_njop"],
                        "nilai_pengalihan": row["nilai_pengalihan"],
                        "ntpn": row["ntpn"],
                        "tgl_penyetoran": row["tgl_penyetoran"],
                        "jumlah_setoran": row["jumlah_setoran"],
                        "keterangan": row["keterangan"],
                        "tax_ratio_pct": row["tax_ratio_pct"],
                        "flag_below_njop": row["flag_below_njop"],
                        "flag_missing_ntpn": row["flag_missing_ntpn"],
                        "flag_tax_rate_mismatch": row["flag_tax_rate_mismatch"],
                        "flag_out_of_period": row["flag_out_of_period"],
                        "has_anomaly": row["has_anomaly"],
                    }
                    for row in txs
                ],
            )

        notes = []
        if replaced:
            notes.append("menggantikan laporan sebelumnya")
        if is_new_ppat:
            notes.append("PPAT Baru -> Belum Di-assign")
        suffix = f" [{'; '.join(notes)}]" if notes else ""
        record_audit(
            db,
            user,
            "UPLOAD_COMMIT",
            "REPORT_BATCH",
            str(batch.id),
            f"Publikasi laporan {month_label(batch.period_month)} {batch.period_year} — {ppat.nama_notaris} ({batch.total_rows} akta){suffix}",
            get_client_ip(request),
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Terjadi konflik penyimpanan karena laporan PPAT untuk periode ini sedang diproses bersamaan. Silakan muat ulang dan coba kembali.",
        )

    # Clean up replaced raw files from disk after successful commit
    raw_dir = settings.raw_upload_path
    for old_name in old_raw_paths:
        old_file = raw_dir / old_name
        if old_file.exists():
            old_file.unlink(missing_ok=True)

    full_batch = _get_batch_full(db, batch.id)
    assert full_batch is not None
    return serialize_batch(full_batch)


@router.delete("/uploads/{batch_id}/cancel")
def cancel_upload(
    batch_id: int,
    request: Request,
    user: User = Depends(require_roles("PELAYANAN", "PKD")),
    db: Session = Depends(get_db),
):
    batch = db.get(ReportBatch, batch_id)
    if not batch or batch.status != "STAGING":
        return {"ok": True}
    if user.role == "PELAYANAN" and batch.uploaded_by != user.id:
        raise HTTPException(status_code=403, detail="Tidak berwenang membatalkan staging milik pegawai lain.")
    batch.status = "CANCELLED"
    stored_path = batch.stored_path
    record_audit(
        db,
        user,
        "UPLOAD_CANCEL",
        "REPORT_BATCH",
        str(batch.id),
        f'Membatalkan staging unggahan "{batch.original_filename}"',
        get_client_ip(request),
    )
    db.commit()
    _remove_raw_file_if_unreferenced(db, stored_path)
    return {"ok": True}
