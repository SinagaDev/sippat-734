from datetime import timedelta
import json
from pathlib import Path
import re
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from openpyxl.utils import get_column_letter
from urllib.parse import quote
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from ..config import settings
from ..database import get_db
from ..excel_engine import (
    JENIS_TRANSAKSI_LABELS,
    clean_tax_id,
    compute_sha256,
    extract_rows_with_mapping,
    load_resolved_grid,
    month_label,
    parse_workbook_bytes,
    resolve_template_config,
)
from ..models import MappingTemplate, PPATMaster, PPATTransaction, ReportBatch, User, WPMaster, utcnow
from ..schemas import BatchUpdateRequest, UploadRemapRequest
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
            (ReportBatch.stored_path == stored_path) | (ReportBatch.letter_pdf_stored_path == stored_path),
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
    cancelled_pdfs = list(
        db.scalars(
            select(ReportBatch.letter_pdf_stored_path)
            .where(ReportBatch.status == "CANCELLED", ReportBatch.letter_pdf_stored_path.is_not(None))
            .distinct()
        ).all()
    )
    for sp in [*cancelled_paths, *cancelled_pdfs]:
        _remove_raw_file_if_unreferenced(db, sp)


@router.get("/uploads/lookup-nik")
def lookup_nik(
    nik: str,
    _user: User = Depends(require_roles("PELAYANAN", "PKD")),
    db: Session = Depends(get_db),
):
    """Lightweight single-NIK lookup checking PPATMaster first, then WPMaster (npwp_nik / npwp16 / nik)."""
    cleaned = clean_tax_id(nik, pad16=False) or ""
    if not cleaned:
        return {"found": False, "source": None, "nama": None, "section_name": None}

    ppat = db.scalar(
        select(PPATMaster)
        .options(joinedload(PPATMaster.assigned_section))
        .where(PPATMaster.nik_notaris == cleaned)
    )
    if ppat:
        return {
            "found": True,
            "source": "PPAT",
            "nama": ppat.nama_notaris,
            "section_name": ppat.assigned_section.name if ppat.assigned_section else None,
        }

    wp = db.scalar(
        select(WPMaster)
        .options(joinedload(WPMaster.assigned_section))
        .where(
            (WPMaster.nik == cleaned)
            | (WPMaster.npwp16 == cleaned)
            | (WPMaster.npwp_nik == cleaned)
        )
    )
    if wp:
        return {
            "found": True,
            "source": "WP",
            "nama": wp.nama_wp,
            "section_name": wp.assigned_section.name if wp.assigned_section else None,
        }

    return {"found": False, "source": None, "nama": None, "section_name": None}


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
    tpl_fields, tpl_aliases = resolve_template_config(tpl.column_map_json)
    try:
        parsed = parse_workbook_bytes(
            data=data,
            preferred_sheet=tpl.sheet_name,
            aliases=tpl_aliases,
            pph_rate_pct=float(tpl.pph_rate_pct),
            pph_tolerance_pct=float(tpl.pph_tolerance_pct),
            ntpn_exempt_codes=list(tpl.ntpn_exempt_codes_json or ["APHT", "WARIS"]),
            default_data_start_row=int(tpl.data_start_row or 8),
            fields=tpl_fields,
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
        old_pdf_paths = [
            b.letter_pdf_stored_path
            for b in prior_batches
            if b.letter_pdf_stored_path and b.letter_pdf_stored_path != batch.letter_pdf_stored_path
        ]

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
                        "jenis_nomor_hak": row.get("jenis_nomor_hak"),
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
    for old_name in [*old_raw_paths, *old_pdf_paths]:
        _remove_raw_file_if_unreferenced(db, old_name)

    full_batch = _get_batch_full(db, batch.id)
    assert full_batch is not None
    return serialize_batch(full_batch)


@router.post("/uploads/{batch_id}/letter-pdf")
async def upload_letter_pdf(
    batch_id: int,
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(require_roles("PELAYANAN", "PKD")),
    db: Session = Depends(get_db),
):
    batch = _get_batch_full(db, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch laporan tidak ditemukan.")
    if user.role == "PELAYANAN" and batch.uploaded_by != user.id:
        raise HTTPException(status_code=403, detail="Tidak berwenang mengunggah PDF untuk laporan pegawai lain.")

    orig_name = Path(file.filename or "surat_pengantar.pdf").name
    if Path(orig_name).suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Lampiran scan surat wajib berformat PDF (.pdf).")

    pdf_bytes = await _read_upload_limited(file, 20 * 1024 * 1024)
    if not pdf_bytes.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Berkas bukan dokumen PDF yang valid.")

    old_pdf = batch.letter_pdf_stored_path
    stored_name = f"letter_{uuid.uuid4().hex}.pdf"
    (settings.raw_upload_path / stored_name).write_bytes(pdf_bytes)
    sha = compute_sha256(pdf_bytes)

    batch.letter_pdf_filename = orig_name
    batch.letter_pdf_stored_path = stored_name
    batch.letter_pdf_size_bytes = len(pdf_bytes)
    batch.letter_pdf_sha256 = sha
    record_audit(
        db,
        user,
        "LETTER_PDF_UPLOAD",
        "REPORT_BATCH",
        str(batch.id),
        f'Unggah scan surat PDF "{orig_name}" ({len(pdf_bytes)} bytes) pada batch #{batch.id}',
        get_client_ip(request),
    )
    db.commit()
    if old_pdf and old_pdf != stored_name:
        (settings.raw_upload_path / old_pdf).unlink(missing_ok=True)
    full_batch = _get_batch_full(db, batch.id)
    assert full_batch is not None
    return serialize_batch(full_batch)


@router.post("/uploads/pdf-only")
async def upload_pdf_only(
    request: Request,
    file: UploadFile = File(...),
    nama_notaris: str = Form(...),
    period_year: int = Form(...),
    period_month: int = Form(...),
    nik_notaris: str = Form(""),
    manual_jenis_counts: str = Form("{}"),
    user: User = Depends(require_roles("PELAYANAN", "PKD")),
    db: Session = Depends(get_db),
):
    """Create a COMMITTED report batch from a scan surat PDF alone (no Excel rows yet)."""
    nama_clean = nama_notaris.strip()
    if not nama_clean:
        raise HTTPException(status_code=400, detail="Nama PPAT / Notaris wajib diisi.")
    if period_month < 1 or period_month > 12:
        raise HTTPException(status_code=400, detail="Bulan laporan tidak valid (1–12).")
    if period_year < 2000 or period_year > 2100:
        raise HTTPException(status_code=400, detail="Tahun laporan tidak valid.")

    orig_name = Path(file.filename or "surat_pengantar.pdf").name
    if Path(orig_name).suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Lampiran scan surat wajib berformat PDF (.pdf).")

    pdf_bytes = await _read_upload_limited(file, 20 * 1024 * 1024)
    if not pdf_bytes.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Berkas bukan dokumen PDF yang valid.")

    try:
        raw_counts = json.loads(manual_jenis_counts or "{}")
    except json.JSONDecodeError:
        raw_counts = {}
    clean_counts: dict[str, int] = {}
    if isinstance(raw_counts, dict):
        for k, v in raw_counts.items():
            if k not in JENIS_TRANSAKSI_LABELS:
                continue
            try:
                cnt = int(v)
            except (TypeError, ValueError):
                continue
            if cnt > 0:
                clean_counts[k] = cnt
    total_manual = sum(clean_counts.values())

    clean_nik = ""
    if nik_notaris and nik_notaris.strip():
        clean_nik = clean_tax_id(nik_notaris, pad16=True) or ""
        if not re.fullmatch(r"\d{16}", clean_nik):
            raise HTTPException(status_code=400, detail="NIK PPAT bila diisi wajib 16 digit angka.")

    ppat: PPATMaster | None = None
    is_new_ppat = False
    if clean_nik:
        ppat = db.scalar(select(PPATMaster).where(PPATMaster.nik_notaris == clean_nik))
        if not ppat:
            is_new_ppat = True
            ppat = PPATMaster(
                nik_notaris=clean_nik,
                nama_notaris=nama_clean,
                wilayah_kerja="Belum ditentukan (otomatis dari unggahan PDF)",
                assigned_section_id=None,
                status="UNASSIGNED",
                auto_created=True,
                created_by=user.id,
            )
            db.add(ppat)
            db.flush()
    else:
        ppat = db.scalar(
            select(PPATMaster).where(func.lower(PPATMaster.nama_notaris) == nama_clean.lower())
        )
        if ppat:
            clean_nik = ppat.nik_notaris

    old_raw_paths: list[str] = []
    old_pdf_paths: list[str] = []
    if ppat:
        prior_batches = list(
            db.scalars(
                select(ReportBatch).where(
                    ReportBatch.ppat_id == ppat.id,
                    ReportBatch.period_year == period_year,
                    ReportBatch.period_month == period_month,
                    ReportBatch.status == "COMMITTED",
                )
            ).all()
        )
        if prior_batches:
            prior_ids = [b.id for b in prior_batches]
            old_raw_paths = [b.stored_path for b in prior_batches if b.stored_path]
            old_pdf_paths = [b.letter_pdf_stored_path for b in prior_batches if b.letter_pdf_stored_path]
            db.execute(
                update(ReportBatch)
                .where(ReportBatch.replaces_batch_id.in_(prior_ids))
                .values(replaces_batch_id=None)
            )
            db.execute(delete(PPATTransaction).where(PPATTransaction.batch_id.in_(prior_ids)))
            db.execute(delete(ReportBatch).where(ReportBatch.id.in_(prior_ids)))
            db.flush()

    stored_pdf = f"letter_{uuid.uuid4().hex}.pdf"
    (settings.raw_upload_path / stored_pdf).write_bytes(pdf_bytes)
    pdf_sha = compute_sha256(pdf_bytes)

    batch = ReportBatch(
        ppat_id=ppat.id if ppat else None,
        period_year=period_year,
        period_month=period_month,
        version_no=1,
        is_active_version=True,
        original_filename="",
        stored_path="",
        file_size_bytes=0,
        file_sha256="",
        mime_type="",
        letter_pdf_filename=orig_name,
        letter_pdf_stored_path=stored_pdf,
        letter_pdf_size_bytes=len(pdf_bytes),
        letter_pdf_sha256=pdf_sha,
        manual_jenis_counts_json=clean_counts or None,
        status="COMMITTED",
        mapping_mode="PDF_ONLY",
        sheet_name="",
        data_start_row=0,
        mapping_snapshot_json=[],
        available_columns_json=[],
        issues_json=[],
        raw_nama_notaris=ppat.nama_notaris if ppat else nama_clean,
        raw_nik_notaris=clean_nik,
        is_new_ppat=is_new_ppat,
        total_rows=total_manual,
        valid_rows=total_manual,
        uploaded_by=user.id,
        committed_at=utcnow(),
    )
    db.add(batch)
    db.flush()
    record_audit(
        db,
        user,
        "UPLOAD_PDF_ONLY",
        "REPORT_BATCH",
        str(batch.id),
        f'Unggah PDF saja "{orig_name}" — {batch.raw_nama_notaris} ({month_label(period_month)} {period_year}, {total_manual} akta manual)',
        get_client_ip(request),
    )
    db.commit()

    for old_name in [*old_raw_paths, *old_pdf_paths]:
        _remove_raw_file_if_unreferenced(db, old_name)

    full_batch = _get_batch_full(db, batch.id)
    assert full_batch is not None
    return serialize_batch(full_batch)


@router.post("/uploads/{batch_id}/excel")
async def attach_excel_to_batch(
    batch_id: int,
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    """Attach or replace an Excel report on an existing batch and immediately regenerate transactions."""
    batch = _get_batch_full(db, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch laporan tidak ditemukan.")

    orig_name = Path(file.filename or "laporan.xlsx").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Format berkas ditolak. Hanya mendukung file Excel .xlsx atau .xlsm.",
        )

    data = await _read_upload_limited(file, settings.max_upload_bytes)
    tpl = _get_default_template(db)
    tpl_fields, tpl_aliases = resolve_template_config(tpl.column_map_json)
    try:
        parsed = parse_workbook_bytes(
            data=data,
            preferred_sheet=tpl.sheet_name,
            aliases=tpl_aliases,
            pph_rate_pct=float(tpl.pph_rate_pct),
            pph_tolerance_pct=float(tpl.pph_tolerance_pct),
            ntpn_exempt_codes=list(tpl.ntpn_exempt_codes_json or ["APHT", "WARIS"]),
            default_data_start_row=int(tpl.data_start_row or 8),
            fields=tpl_fields,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    sha256 = compute_sha256(data)
    stored_filename = f"{uuid.uuid4().hex}{ext}"
    (settings.raw_upload_path / stored_filename).write_bytes(data)

    # Resolve or auto-create PPAT if batch didn't have ppat_id yet
    ppat = batch.ppat
    if ppat is None:
        raw_nik = parsed["raw_nik_notaris"] or batch.raw_nik_notaris
        clean_nik = clean_tax_id(raw_nik, pad16=True) if raw_nik else ""
        if clean_nik and re.fullmatch(r"\d{16}", clean_nik):
            ppat = db.scalar(select(PPATMaster).where(PPATMaster.nik_notaris == clean_nik))
            if not ppat:
                ppat = PPATMaster(
                    nik_notaris=clean_nik,
                    nama_notaris=parsed["raw_nama_notaris"] or batch.raw_nama_notaris or f"PPAT {clean_nik}",
                    wilayah_kerja="Belum ditentukan (otomatis dari unggahan Excel)",
                    assigned_section_id=None,
                    status="UNASSIGNED",
                    auto_created=True,
                    created_by=user.id,
                )
                db.add(ppat)
                db.flush()
            conflict = db.scalar(
                select(ReportBatch).where(
                    ReportBatch.id != batch.id,
                    ReportBatch.ppat_id == ppat.id,
                    ReportBatch.period_year == batch.period_year,
                    ReportBatch.period_month == batch.period_month,
                    ReportBatch.status == "COMMITTED",
                    ReportBatch.version_no == batch.version_no,
                )
            )
            if conflict:
                (settings.raw_upload_path / stored_filename).unlink(missing_ok=True)
                raise HTTPException(
                    status_code=409,
                    detail=f"Sudah ada laporan aktif untuk {ppat.nama_notaris} pada {month_label(batch.period_month)} {batch.period_year}.",
                )
            batch.ppat_id = ppat.id
            batch.raw_nik_notaris = ppat.nik_notaris
            batch.raw_nama_notaris = ppat.nama_notaris
        else:
            (settings.raw_upload_path / stored_filename).unlink(missing_ok=True)
            raise HTTPException(
                status_code=400,
                detail="PPAT belum terhubung pada arsip ini dan berkas Excel tidak memuat NIK Notaris 16 digit.",
            )

    # Recompute period flags against batch's period_year / period_month
    txs = parsed["transactions"]
    for row in txs:
        oop = False
        tgl = row.get("tgl_akta")
        if tgl and len(tgl) >= 7:
            try:
                oop = (int(tgl[:4]) != batch.period_year) or (int(tgl[5:7]) != batch.period_month)
            except ValueError:
                pass
        row["flag_out_of_period"] = oop
        row["has_anomaly"] = bool(
            row["flag_below_njop"] or row["flag_missing_ntpn"] or row["flag_tax_rate_mismatch"] or oop
        )

    old_raw = batch.stored_path
    batch.original_filename = orig_name
    batch.stored_path = stored_filename
    batch.file_size_bytes = len(data)
    batch.file_sha256 = sha256
    batch.mime_type = file.content_type or "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    batch.mapping_mode = parsed["mapping_mode"]
    batch.sheet_name = parsed["sheet_name"]
    batch.data_start_row = parsed["data_start_row"]
    batch.mapping_snapshot_json = parsed["column_mappings"]
    batch.available_columns_json = parsed["available_columns"]
    batch.issues_json = parsed["issues"]
    batch.manual_jenis_counts_json = None
    batch.status = "COMMITTED"
    batch.is_active_version = True
    batch.committed_at = batch.committed_at or utcnow()

    stats = _summarize_batch_stats(txs, parsed["issues"])
    for k, v in stats.items():
        setattr(batch, k, v)

    # Replace child transactions
    db.execute(delete(PPATTransaction).where(PPATTransaction.batch_id == batch.id))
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
                    "jenis_nomor_hak": row.get("jenis_nomor_hak"),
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

    record_audit(
        db,
        user,
        "BATCH_EXCEL_UPLOAD",
        "REPORT_BATCH",
        str(batch.id),
        f'Lengkapi/ganti Excel "{orig_name}" pada batch #{batch.id} ({batch.total_rows} akta dihasilkan)',
        get_client_ip(request),
    )
    db.commit()

    if old_raw and old_raw != stored_filename:
        _remove_raw_file_if_unreferenced(db, old_raw)

    full_batch = _get_batch_full(db, batch.id)
    assert full_batch is not None
    return serialize_batch(full_batch)


@router.get("/batches/{batch_id}/letter-pdf")
def download_letter_pdf(
    batch_id: int,
    user: User = Depends(require_roles("PELAYANAN", "PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    batch = _get_batch_full(db, batch_id)
    if not batch or not batch.letter_pdf_stored_path:
        raise HTTPException(status_code=404, detail="Lampiran PDF scan surat tidak tersedia.")
    if user.role == "PELAYANAN" and batch.uploaded_by != user.id:
        raise HTTPException(status_code=403, detail="Tidak berwenang mengunduh lampiran milik pegawai lain.")
    if user.role == "PENGAWASAN" and (not batch.ppat or batch.ppat.assigned_section_id != user.section_id):
        raise HTTPException(status_code=403, detail="Lampiran berada di luar lingkup Seksi Pengawasan Anda.")
    pdf_path = (settings.raw_upload_path / batch.letter_pdf_stored_path).resolve()
    if not pdf_path.is_relative_to(settings.raw_upload_path.resolve()) or not pdf_path.is_file():
        raise HTTPException(status_code=404, detail="Berkas PDF tidak ditemukan di server.")
    dl_name = batch.letter_pdf_filename or f"Surat_Pengantar_{batch.id}.pdf"
    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(dl_name)}"},
    )


@router.delete("/uploads/{batch_id}/letter-pdf")
def delete_letter_pdf(
    batch_id: int,
    request: Request,
    user: User = Depends(require_roles("PELAYANAN", "PKD")),
    db: Session = Depends(get_db),
):
    batch = _get_batch_full(db, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch laporan tidak ditemukan.")
    if user.role == "PELAYANAN" and batch.uploaded_by != user.id:
        raise HTTPException(status_code=403, detail="Tidak berwenang menghapus lampiran milik pegawai lain.")
    old_pdf = batch.letter_pdf_stored_path
    old_name = batch.letter_pdf_filename or ""
    batch.letter_pdf_filename = None
    batch.letter_pdf_stored_path = None
    batch.letter_pdf_size_bytes = None
    batch.letter_pdf_sha256 = None
    record_audit(
        db,
        user,
        "LETTER_PDF_DELETE",
        "REPORT_BATCH",
        str(batch.id),
        f'Hapus lampiran PDF "{old_name}" dari batch #{batch.id}',
        get_client_ip(request),
    )
    db.commit()
    if old_pdf:
        (settings.raw_upload_path / old_pdf).unlink(missing_ok=True)
    full_batch = _get_batch_full(db, batch.id)
    assert full_batch is not None
    return serialize_batch(full_batch)


@router.patch("/batches/{batch_id}")
def update_batch_admin(
    batch_id: int,
    payload: BatchUpdateRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    batch = _get_batch_full(db, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch laporan tidak ditemukan.")
    new_ppat_id = payload.ppat_id if payload.ppat_id is not None else batch.ppat_id
    new_year = payload.period_year if payload.period_year is not None else batch.period_year
    new_month = payload.period_month if payload.period_month is not None else batch.period_month

    if new_ppat_id is not None:
        ppat = db.get(PPATMaster, new_ppat_id)
        if not ppat:
            raise HTTPException(status_code=404, detail="PPAT tujuan tidak ditemukan.")
        conflict = db.scalar(
            select(ReportBatch).where(
                ReportBatch.id != batch.id,
                ReportBatch.ppat_id == new_ppat_id,
                ReportBatch.period_year == new_year,
                ReportBatch.period_month == new_month,
                ReportBatch.status == "COMMITTED",
                ReportBatch.version_no == batch.version_no,
            )
        )
        if conflict and batch.status == "COMMITTED":
            raise HTTPException(
                status_code=409,
                detail=f"Sudah ada laporan aktif untuk {ppat.nama_notaris} pada {month_label(new_month)} {new_year}.",
            )
        batch.ppat_id = new_ppat_id
        batch.raw_nama_notaris = ppat.nama_notaris
        batch.raw_nik_notaris = ppat.nik_notaris

    if payload.nama_notaris is not None and payload.nama_notaris.strip():
        batch.raw_nama_notaris = payload.nama_notaris.strip()
    if payload.nik_notaris is not None and payload.nik_notaris.strip():
        clean_nik = clean_tax_id(payload.nik_notaris, pad16=True) or ""
        if not re.fullmatch(r"\d{16}", clean_nik):
            raise HTTPException(status_code=400, detail="NIK Notaris wajib tepat 16 digit angka.")
        batch.raw_nik_notaris = clean_nik

    batch.period_year = new_year
    batch.period_month = new_month

    if payload.manual_jenis_counts is not None and not batch.stored_path:
        clean_counts: dict[str, int] = {}
        for k, v in payload.manual_jenis_counts.items():
            if k not in JENIS_TRANSAKSI_LABELS:
                continue
            try:
                cnt = int(v)
            except (TypeError, ValueError):
                continue
            if cnt > 0:
                clean_counts[k] = cnt
        batch.manual_jenis_counts_json = clean_counts or None
        total_manual = sum(clean_counts.values())
        batch.total_rows = total_manual
        batch.valid_rows = total_manual

    tx_updates: dict = {"period_year": new_year, "period_month": new_month}
    if batch.ppat_id is not None:
        tx_updates["ppat_id"] = batch.ppat_id
    db.execute(update(PPATTransaction).where(PPATTransaction.batch_id == batch.id).values(**tx_updates))
    db.flush()

    # Recompute out-of-period flags after period change
    b_rows = list(db.scalars(select(PPATTransaction).where(PPATTransaction.batch_id == batch.id)).all())
    for r in b_rows:
        oop = False
        if r.tgl_akta and len(r.tgl_akta) >= 7:
            try:
                oop = (int(r.tgl_akta[:4]) != new_year) or (int(r.tgl_akta[5:7]) != new_month)
            except ValueError:
                pass
        r.flag_out_of_period = oop
        r.has_anomaly = bool(r.flag_below_njop or r.flag_missing_ntpn or r.flag_tax_rate_mismatch or oop)
    batch.anomaly_out_of_period = sum(1 for r in b_rows if r.flag_out_of_period)
    batch.warning_count = (
        batch.anomaly_below_njop + batch.anomaly_missing_ntpn + batch.anomaly_tax_mismatch + batch.anomaly_out_of_period
    )

    record_audit(
        db,
        user,
        "BATCH_EDIT",
        "REPORT_BATCH",
        str(batch.id),
        f"Edit metadata batch #{batch.id}: {batch.raw_nama_notaris} ({month_label(batch.period_month)} {batch.period_year})",
        get_client_ip(request),
    )
    db.commit()
    full_batch = _get_batch_full(db, batch.id)
    assert full_batch is not None
    return serialize_batch(full_batch)


@router.delete("/batches/{batch_id}")
def delete_batch_admin(
    batch_id: int,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    batch = db.get(ReportBatch, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch laporan tidak ditemukan.")
    raw_name = batch.stored_path
    pdf_name = batch.letter_pdf_stored_path
    summary_text = f'Hapus permanen batch #{batch.id} "{batch.original_filename}" ({month_label(batch.period_month)} {batch.period_year}, {batch.total_rows} akta)'
    db.execute(
        update(ReportBatch)
        .where(ReportBatch.replaces_batch_id == batch.id)
        .values(replaces_batch_id=None)
    )
    db.execute(delete(PPATTransaction).where(PPATTransaction.batch_id == batch.id))
    db.delete(batch)
    record_audit(db, user, "BATCH_DELETE", "REPORT_BATCH", str(batch_id), summary_text, get_client_ip(request))
    db.commit()
    _remove_raw_file_if_unreferenced(db, raw_name)
    _remove_raw_file_if_unreferenced(db, pdf_name)
    return {"ok": True}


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
    pdf_path = batch.letter_pdf_stored_path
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
    _remove_raw_file_if_unreferenced(db, pdf_path)
    return {"ok": True}
