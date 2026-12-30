"""ORM -> Pydantic-compatible dict serializers."""

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .excel_engine import resolve_template_config
from .models import (
    ARMaster,
    AuditLog,
    MappingTemplate,
    PPATAssignmentHistory,
    PPATMaster,
    PPATTransaction,
    ReportBatch,
    Section,
    User,
    WPMaster,
)


WITA = timezone(timedelta(hours=8))


def _iso(dt: datetime | None) -> str | None:
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(WITA).isoformat()


def serialize_section(sec: Section) -> dict[str, Any]:
    return {
        "id": sec.id,
        "code": sec.code,
        "name": sec.name,
        "section_type": sec.section_type,
        "is_active": sec.is_active,
        "updated_at": _iso(sec.updated_at) or "",
    }


def serialize_user(u: User) -> dict[str, Any]:
    return {
        "id": u.id,
        "username": u.username,
        "full_name": u.full_name,
        "nip": u.nip,
        "role": u.role,
        "section_id": u.section_id,
        "section_name": u.section.name if u.section else None,
        "is_active": u.is_active,
        "last_login_at": _iso(u.last_login_at),
    }


def serialize_template(tpl: MappingTemplate) -> dict[str, Any]:
    fields, aliases = resolve_template_config(tpl.column_map_json)
    return {
        "id": tpl.id,
        "name": tpl.name,
        "sheet_name": tpl.sheet_name,
        "header_row_index": tpl.header_row_index,
        "data_start_row": tpl.data_start_row,
        "pph_rate_pct": float(tpl.pph_rate_pct),
        "pph_tolerance_pct": float(tpl.pph_tolerance_pct),
        "ntpn_exempt_codes": list(tpl.ntpn_exempt_codes_json or []),
        "aliases": aliases,
        "fields": fields,
        "updated_by_name": tpl.updater.full_name if tpl.updater else "System",
        "updated_at": _iso(tpl.updated_at) or "",
    }


def serialize_ar(ar: ARMaster) -> dict[str, Any]:
    return {
        "id": ar.id,
        "nip": ar.nip,
        "nama": ar.nama,
        "section_id": ar.section_id,
        "section_name": ar.section.name if ar.section else None,
        "user_id": ar.user_id,
        "user_username": ar.user.username if ar.user else None,
        "user_full_name": ar.user.full_name if ar.user else None,
        "is_active": ar.is_active,
        "updated_at": _iso(ar.updated_at) or "",
    }


def serialize_wp(wp: WPMaster) -> dict[str, Any]:
    return {
        "id": wp.id,
        "npwp_nik": wp.npwp_nik,
        "npwp16": wp.npwp16,
        "nik": wp.nik,
        "nama_wp": wp.nama_wp,
        "alamat": wp.alamat,
        "kelurahan": wp.kelurahan,
        "kecamatan": wp.kecamatan,
        "kabupaten": wp.kabupaten,
        "status_wp": wp.status_wp,
        "jenis_wp": wp.jenis_wp,
        "nip_ar_raw": wp.nip_ar_raw,
        "nama_ar_raw": wp.nama_ar_raw,
        "assigned_section_id": wp.assigned_section_id,
        "assigned_section_name": wp.assigned_section.name if wp.assigned_section else None,
        "assigned_ar_id": wp.assigned_ar_id,
        "assigned_ar_name": wp.assigned_ar.nama if wp.assigned_ar else wp.nama_ar_raw,
        "updated_at": _iso(wp.updated_at) or "",
    }


def serialize_ppats_with_metrics(db: Session, ppats: list[PPATMaster]) -> list[dict[str, Any]]:
    if not ppats:
        return []
    ids = [p.id for p in ppats]

    batch_stats_rows = db.execute(
        select(
            ReportBatch.ppat_id,
            func.count(ReportBatch.id),
            func.max(ReportBatch.period_year * 100 + ReportBatch.period_month),
        )
        .where(
            ReportBatch.ppat_id.in_(ids),
            ReportBatch.status == "COMMITTED",
            ReportBatch.is_active_version.is_(True),
        )
        .group_by(ReportBatch.ppat_id)
    ).all()
    batch_stats = {row[0]: (int(row[1]), row[2]) for row in batch_stats_rows}

    tx_stats_rows = db.execute(
        select(
            PPATTransaction.ppat_id,
            func.count(PPATTransaction.id),
            func.coalesce(func.sum(PPATTransaction.nilai_pengalihan), 0),
        )
        .where(
            PPATTransaction.ppat_id.in_(ids),
            PPATTransaction.is_active_version.is_(True),
        )
        .group_by(PPATTransaction.ppat_id)
    ).all()
    tx_stats = {row[0]: (int(row[1]), float(row[2])) for row in tx_stats_rows}

    out: list[dict[str, Any]] = []
    for p in ppats:
        b_count, max_ym = batch_stats.get(p.id, (0, None))
        tx_count, tx_nilai = tx_stats.get(p.id, (0, 0.0))
        last_period = f"{max_ym // 100:04d}-{max_ym % 100:02d}" if max_ym else None
        out.append(
            {
                "id": p.id,
                "nik_notaris": p.nik_notaris,
                "nama_notaris": p.nama_notaris,
                "wilayah_kerja": p.wilayah_kerja,
                "kabupaten": p.kabupaten,
                "assigned_section_id": p.assigned_section_id,
                "assigned_section_name": p.assigned_section.name if p.assigned_section else None,
                "assigned_ar_id": p.assigned_ar_id,
                "assigned_ar_name": p.assigned_ar.nama if p.assigned_ar else None,
                "status": p.status,
                "auto_created": p.auto_created,
                "active_batches_count": b_count,
                "total_akta_ytd": tx_count,
                "total_nilai_ytd": tx_nilai,
                "last_reported_period": last_period,
                "updated_at": _iso(p.updated_at) or "",
            }
        )
    return out


def serialize_assignment_history(h: PPATAssignmentHistory) -> dict[str, Any]:
    return {
        "id": h.id,
        "ppat_id": h.ppat_id,
        "from_section_id": h.from_section_id,
        "from_section_name": h.from_section.name if h.from_section else None,
        "to_section_id": h.to_section_id,
        "to_section_name": h.to_section.name if h.to_section else None,
        "assigned_by_name": h.assigner.full_name if h.assigner else "Admin PKD",
        "reason": h.reason,
        "assigned_at": _iso(h.assigned_at) or "",
    }


def serialize_batch(b: ReportBatch, compact: bool = False) -> dict[str, Any]:
    ppat = b.ppat
    omit_staging_blobs = compact and b.status == "COMMITTED"
    return {
        "id": b.id,
        "ppat_id": b.ppat_id,
        "nik_notaris": ppat.nik_notaris if ppat else b.raw_nik_notaris,
        "nama_notaris": ppat.nama_notaris if ppat else (b.raw_nama_notaris or "PPAT Baru"),
        "is_new_ppat": b.is_new_ppat,
        "assigned_section_id": ppat.assigned_section_id if ppat else None,
        "assigned_section_name": (
            ppat.assigned_section.name if (ppat and ppat.assigned_section) else None
        ),
        "period_year": b.period_year,
        "period_month": b.period_month,
        "version_no": b.version_no,
        "is_active_version": b.is_active_version,
        "replaces_batch_id": b.replaces_batch_id,
        "duplicate_sha256_batch_id": b.duplicate_sha256_batch_id,
        "original_filename": b.original_filename,
        "has_excel": bool(b.stored_path and b.original_filename),
        "file_size_bytes": b.file_size_bytes,
        "file_sha256": b.file_sha256,
        "letter_pdf_filename": b.letter_pdf_filename,
        "letter_pdf_size_bytes": b.letter_pdf_size_bytes,
        "letter_pdf_sha256": b.letter_pdf_sha256,
        "manual_jenis_counts": dict(b.manual_jenis_counts_json or {}),
        "status": b.status,
        "mapping_mode": b.mapping_mode,
        "sheet_name": b.sheet_name,
        "data_start_row": b.data_start_row,
        "column_mappings": [] if omit_staging_blobs else list(b.mapping_snapshot_json or []),
        "available_columns": [] if omit_staging_blobs else list(b.available_columns_json or []),
        "issues": [] if omit_staging_blobs else list(b.issues_json or []),
        "total_rows": b.total_rows,
        "valid_rows": b.valid_rows,
        "warning_count": b.warning_count,
        "error_count": b.error_count,
        "anomaly_below_njop": b.anomaly_below_njop,
        "anomaly_missing_ntpn": b.anomaly_missing_ntpn,
        "anomaly_tax_mismatch": b.anomaly_tax_mismatch,
        "anomaly_out_of_period": b.anomaly_out_of_period,
        "total_nilai_pengalihan": float(b.total_nilai_pengalihan),
        "total_njop": float(b.total_njop),
        "total_setoran": float(b.total_setoran),
        "uploaded_by": b.uploaded_by,
        "uploaded_by_name": b.uploader.full_name if b.uploader else "Pegawai",
        "uploaded_at": _iso(b.uploaded_at) or "",
        "committed_at": _iso(b.committed_at),
    }


def serialize_transaction(t: PPATTransaction) -> dict[str, Any]:
    ppat = t.ppat
    return {
        "id": t.id,
        "batch_id": t.batch_id,
        "ppat_id": t.ppat_id,
        "ppat_nama": ppat.nama_notaris if ppat else "",
        "ppat_nik": ppat.nik_notaris if ppat else "",
        "section_id": ppat.assigned_section_id if ppat else None,
        "section_name": ppat.assigned_section.name if (ppat and ppat.assigned_section) else None,
        "period_year": t.period_year,
        "period_month": t.period_month,
        "version_no": t.version_no,
        "is_active_version": t.is_active_version,
        "row_no": t.row_no,
        "no_akta": t.no_akta,
        "tgl_akta": t.tgl_akta,
        "jenis_transaksi": t.jenis_transaksi,
        "jenis_transaksi_code": t.jenis_transaksi_code,
        "penjual_nama": t.penjual_nama,
        "penjual_npwp_nik": t.penjual_npwp_nik,
        "penjual_alamat": t.penjual_alamat,
        "penjual_desa_kel": t.penjual_desa_kel,
        "penjual_kec": t.penjual_kec,
        "pembeli_nama": t.pembeli_nama,
        "pembeli_npwp_nik": t.pembeli_npwp_nik,
        "pembeli_alamat": t.pembeli_alamat,
        "pembeli_desa_kel": t.pembeli_desa_kel,
        "pembeli_kec": t.pembeli_kec,
        "objek_alamat": t.objek_alamat,
        "jenis_nomor_hak": t.jenis_nomor_hak,
        "objek_desa_kel": t.objek_desa_kel,
        "objek_kec": t.objek_kec,
        "luas_tanah_m2": float(t.luas_tanah_m2),
        "luas_bangunan_m2": float(t.luas_bangunan_m2),
        "nop": t.nop,
        "njop_tanah": float(t.njop_tanah),
        "njop_bangunan": float(t.njop_bangunan),
        "total_njop": float(t.total_njop),
        "nilai_pengalihan": float(t.nilai_pengalihan),
        "ntpn": t.ntpn,
        "tgl_penyetoran": t.tgl_penyetoran,
        "jumlah_setoran": float(t.jumlah_setoran),
        "keterangan": t.keterangan,
        "tax_ratio_pct": float(t.tax_ratio_pct) if t.tax_ratio_pct is not None else None,
        "flag_below_njop": t.flag_below_njop,
        "flag_missing_ntpn": t.flag_missing_ntpn,
        "flag_tax_rate_mismatch": t.flag_tax_rate_mismatch,
        "flag_out_of_period": t.flag_out_of_period,
        "has_anomaly": t.has_anomaly,
    }


def serialize_audit_log(a: AuditLog) -> dict[str, Any]:
    return {
        "id": a.id,
        "user_id": a.user_id,
        "user_name": a.user.full_name if a.user else "System",
        "user_role": a.user_role,
        "action": a.action,
        "target_type": a.target_type,
        "target_id": a.target_id,
        "summary": a.summary,
        "ip_address": a.ip_address,
        "created_at": _iso(a.created_at) or "",
    }
