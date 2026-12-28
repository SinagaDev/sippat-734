import csv
import io
from urllib.parse import quote

import openpyxl
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import asc, desc, or_, select
from sqlalchemy.orm import Session, joinedload

from ..config import settings
from ..database import get_db
from ..excel_engine import JENIS_TRANSAKSI_LABELS, MONTH_SHORT_ID, build_raw_excel_bytes, month_label
from ..models import PPATMaster, PPATTransaction, ReportBatch, Section, User
from ..security import get_client_ip, record_audit, require_roles
from ..serializers import serialize_batch, serialize_transaction

router = APIRouter(tags=["analytics"])


def _resolve_section_scope(user: User, requested_section: str | None) -> set[int | None]:
    tokens = requested_section.split(",") if requested_section else []
    if user.role == "PENGAWASAN":
        if not user.section_id or any(token != str(user.section_id) for token in tokens):
            raise HTTPException(status_code=403, detail="Akses terbatas pada Seksi Pengawasan Anda.")
        return {user.section_id}
    scope = set()
    for token in tokens:
        if token == "UNASSIGNED":
            scope.add(None)
        elif token.isascii() and token.isdigit() and len(token) <= 10 and int(token) > 0:
            scope.add(int(token))
        else:
            raise HTTPException(status_code=400, detail="Parameter section_id tidak valid.")
    return scope


def _filter_sections(stmt, scope: set[int | None]):
    if not scope:
        return stmt
    column = PPATMaster.assigned_section_id
    condition = column.in_(scope - {None})
    if None in scope:
        condition = or_(condition, column.is_(None))
    return stmt.where(condition)


def _query_active_txs(
    db: Session,
    user: User,
    year: int,
    month: int | None,
    section_param: str | None,
    ppat_id: int | None = None,
    jenis_code: str | None = None,
    objek_kec: str | None = None,
    anomaly_type: str | None = None,
    search: str | None = None,
    sort_by: str = "tgl_akta",
    sort_dir: str = "desc",
) -> list[PPATTransaction]:
    eff_scope = _resolve_section_scope(user, section_param)
    stmt = (
        select(PPATTransaction)
        .join(PPATMaster, PPATTransaction.ppat_id == PPATMaster.id)
        .options(joinedload(PPATTransaction.ppat).joinedload(PPATMaster.assigned_section))
        .where(
            PPATTransaction.is_active_version.is_(True),
            PPATTransaction.period_year == year,
        )
    )
    if month is not None:
        stmt = stmt.where(PPATTransaction.period_month == month)
    stmt = _filter_sections(stmt, eff_scope)
    if ppat_id is not None:
        if user.role == "PENGAWASAN":
            p = db.get(PPATMaster, ppat_id)
            if not p or p.assigned_section_id != user.section_id:
                raise HTTPException(status_code=403, detail="PPAT di luar naungan Seksi Pengawasan Anda.")
        stmt = stmt.where(PPATTransaction.ppat_id == ppat_id)
    if jenis_code:
        stmt = stmt.where(PPATTransaction.jenis_transaksi_code == jenis_code)
    if objek_kec:
        stmt = stmt.where(PPATTransaction.objek_kec == objek_kec)
    if anomaly_type == "ALL_ANOMALY":
        stmt = stmt.where(PPATTransaction.has_anomaly.is_(True))
    elif anomaly_type == "BELOW_NJOP":
        stmt = stmt.where(PPATTransaction.flag_below_njop.is_(True))
    elif anomaly_type == "MISSING_NTPN":
        stmt = stmt.where(PPATTransaction.flag_missing_ntpn.is_(True))
    elif anomaly_type == "TAX_MISMATCH":
        stmt = stmt.where(PPATTransaction.flag_tax_rate_mismatch.is_(True))
    elif anomaly_type == "OUT_OF_PERIOD":
        stmt = stmt.where(PPATTransaction.flag_out_of_period.is_(True))
    elif anomaly_type == "CLEAN":
        stmt = stmt.where(PPATTransaction.has_anomaly.is_(False))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                PPATTransaction.no_akta.ilike(pat),
                PPATTransaction.penjual_nama.ilike(pat),
                PPATTransaction.pembeli_nama.ilike(pat),
                PPATTransaction.nop.ilike(pat),
                PPATTransaction.ntpn.ilike(pat),
                PPATTransaction.objek_kec.ilike(pat),
                PPATMaster.nama_notaris.ilike(pat),
                PPATMaster.nik_notaris.ilike(pat),
            )
        )

    sort_col = {
        "nilai_pengalihan": PPATTransaction.nilai_pengalihan,
        "total_njop": PPATTransaction.total_njop,
        "jumlah_setoran": PPATTransaction.jumlah_setoran,
        "no_akta": PPATTransaction.no_akta,
    }.get(sort_by, PPATTransaction.tgl_akta)
    stmt = stmt.order_by(asc(sort_col) if sort_dir == "asc" else desc(sort_col), desc(PPATTransaction.id))
    return list(db.scalars(stmt).all())


@router.get("/dashboard/summary")
def dashboard_summary(
    year: int = Query(2026),
    month: int | None = Query(None),
    section_id: str | None = Query(None),
    ppat_id: int | None = Query(None),
    jenis_transaksi_code: str | None = Query(None),
    objek_kec: str | None = Query(None),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    eff_scope = _resolve_section_scope(user, section_id)
    rows = _query_active_txs(db, user, year, month, section_id, ppat_id, jenis_transaksi_code, objek_kec)

    ppat_stmt = select(PPATMaster).where(PPATMaster.status != "INACTIVE")
    ppat_stmt = _filter_sections(ppat_stmt, eff_scope)
    if ppat_id is not None:
        ppat_stmt = ppat_stmt.where(PPATMaster.id == ppat_id)
    scoped_ppats = list(db.scalars(ppat_stmt).all())
    scoped_ids = {p.id for p in scoped_ppats}

    reported_stmt = select(ReportBatch.ppat_id).where(
        ReportBatch.status == "COMMITTED",
        ReportBatch.is_active_version.is_(True),
        ReportBatch.period_year == year,
    )
    if month is not None:
        reported_stmt = reported_stmt.where(ReportBatch.period_month == month)
    if scoped_ids:
        reported_stmt = reported_stmt.where(ReportBatch.ppat_id.in_(scoped_ids))
        reported_count = len(set(db.scalars(reported_stmt).all()))
    else:
        reported_count = 0

    unassigned_count = sum(1 for p in db.scalars(select(PPATMaster).where(PPATMaster.status == "UNASSIGNED")).all())

    prior_akta, prior_nilai = None, None
    if month and month > 1:
        p_rows = _query_active_txs(db, user, year, month - 1, section_id, ppat_id, jenis_transaksi_code, objek_kec)
        prior_akta = len(p_rows)
        prior_nilai = sum(float(r.nilai_pengalihan) for r in p_rows)

    scope_label = "Seluruh Seksi KPP Pratama Batulicin"
    if eff_scope:
        labels = list(db.scalars(select(Section.name).where(Section.id.in_(eff_scope - {None})).order_by(Section.id)))
        if None in eff_scope:
            labels.append("PPAT tanpa seksi")
        scope_label = ", ".join(labels) or "Seksi Pengawasan"

    period_lbl = f"{month_label(month)} {year}" if month else f"Tahun {year}"
    below_njop = sum(1 for r in rows if r.flag_below_njop)
    missing_ntpn = sum(1 for r in rows if r.flag_missing_ntpn)
    tax_mismatch = sum(1 for r in rows if r.flag_tax_rate_mismatch)
    out_of_period = sum(1 for r in rows if r.flag_out_of_period)
    total_anomalies = sum(1 for r in rows if r.has_anomaly)
    missing_ppat = max(0, len(scoped_ppats) - reported_count)

    if not scoped_ppats:
        finding = "Belum ada PPAT aktif pada seksi yang dipilih."
    elif missing_ppat > 0:
        finding = f"{missing_ppat} dari {len(scoped_ppats)} PPAT belum menyampaikan laporan {period_lbl}; {total_anomalies} akta perlu peninjauan pajak."
    elif total_anomalies == 0:
        finding = f"Seluruh {len(scoped_ppats)} PPAT telah melapor dan tidak ditemukan indikasi anomali pada periode terpilih."
    else:
        finding = f"{total_anomalies} akta memiliki indikasi anomali ({below_njop} di bawah NJOP, {missing_ntpn} tanpa NTPN)."

    latest_batch = db.scalar(
        select(ReportBatch).where(ReportBatch.status == "COMMITTED").order_by(desc(ReportBatch.committed_at))
    )

    return {
        "scope_label": scope_label,
        "period_label": period_lbl,
        "total_akta": len(rows),
        "total_nilai_pengalihan": sum(float(r.nilai_pengalihan) for r in rows),
        "total_njop": sum(float(r.total_njop) for r in rows),
        "total_setoran": sum(float(r.jumlah_setoran) for r in rows),
        "ppat_total_scoped": len(scoped_ppats),
        "ppat_reported_scoped": reported_count,
        "ppat_unassigned_count": unassigned_count,
        "total_anomalies": total_anomalies,
        "anomaly_below_njop": below_njop,
        "anomaly_missing_ntpn": missing_ntpn,
        "anomaly_tax_mismatch": tax_mismatch,
        "anomaly_out_of_period": out_of_period,
        "prior_period_akta": prior_akta,
        "prior_period_nilai": prior_nilai,
        "finding_headline": finding,
        "last_updated_at": latest_batch.committed_at.isoformat() if (latest_batch and latest_batch.committed_at) else "",
    }


@router.get("/dashboard/trends")
def dashboard_trends(
    year: int = Query(2026),
    section_id: str | None = Query(None),
    ppat_id: int | None = Query(None),
    jenis_transaksi_code: str | None = Query(None),
    objek_kec: str | None = Query(None),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    rows = _query_active_txs(db, user, year, None, section_id, ppat_id, jenis_transaksi_code, objek_kec)
    out = []
    for idx, short in enumerate(MONTH_SHORT_ID):
        m = idx + 1
        m_rows = [r for r in rows if r.period_month == m]
        out.append(
            {
                "month": m,
                "month_short": short,
                "akta_count": len(m_rows),
                "nilai_pengalihan": sum(float(r.nilai_pengalihan) for r in m_rows),
                "total_njop": sum(float(r.total_njop) for r in m_rows),
                "total_setoran": sum(float(r.jumlah_setoran) for r in m_rows),
                "anomaly_count": sum(1 for r in m_rows if r.has_anomaly),
            }
        )
    return out


@router.get("/dashboard/breakdown")
def dashboard_breakdown(
    year: int = Query(2026),
    month: int | None = Query(None),
    section_id: str | None = Query(None),
    ppat_id: int | None = Query(None),
    jenis_transaksi_code: str | None = Query(None),
    objek_kec: str | None = Query(None),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    rows = _query_active_txs(db, user, year, month, section_id, ppat_id, jenis_transaksi_code, objek_kec)
    total_nilai = sum(float(r.nilai_pengalihan) for r in rows) or 1.0

    def _agg(key_fn, label_fn):
        buckets: dict[str, dict] = {}
        for r in rows:
            k = key_fn(r)
            b = buckets.setdefault(
                k,
                {
                    "key": k,
                    "label": label_fn(r),
                    "akta_count": 0,
                    "nilai_pengalihan": 0.0,
                    "total_njop": 0.0,
                    "total_setoran": 0.0,
                    "anomaly_count": 0,
                    "share_pct": 0.0,
                },
            )
            b["akta_count"] += 1
            b["nilai_pengalihan"] += float(r.nilai_pengalihan)
            b["total_njop"] += float(r.total_njop)
            b["total_setoran"] += float(r.jumlah_setoran)
            if r.has_anomaly:
                b["anomaly_count"] += 1
        items = sorted(buckets.values(), key=lambda x: x["nilai_pengalihan"], reverse=True)
        for item in items:
            item["share_pct"] = round((item["nilai_pengalihan"] / total_nilai) * 100.0, 1)
        return items

    return {
        "byJenis": _agg(lambda r: r.jenis_transaksi_code, lambda r: JENIS_TRANSAKSI_LABELS.get(r.jenis_transaksi_code, r.jenis_transaksi)),
        "byKecamatan": _agg(lambda r: r.objek_kec or "Tidak disebutkan", lambda r: r.objek_kec or "Tidak disebutkan"),
        "byPpat": _agg(lambda r: str(r.ppat_id), lambda r: r.ppat.nama_notaris),
        "bySection": _agg(
            lambda r: str(r.ppat.assigned_section_id or "UNASSIGNED"),
            lambda r: r.ppat.assigned_section.name if r.ppat.assigned_section else "Belum Di-assign",
        ),
    }


@router.get("/dashboard/compliance")
def dashboard_compliance(
    year: int = Query(2026),
    section_id: str | None = Query(None),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    eff_scope = _resolve_section_scope(user, section_id)
    stmt = select(PPATMaster).options(joinedload(PPATMaster.assigned_section)).where(PPATMaster.status != "INACTIVE")
    stmt = _filter_sections(stmt, eff_scope)
    ppats = list(db.scalars(stmt.order_by(PPATMaster.id.asc())).all())
    ppat_ids = [p.id for p in ppats]
    batches = (
        list(
            db.scalars(
                select(ReportBatch).where(
                    ReportBatch.status == "COMMITTED",
                    ReportBatch.is_active_version.is_(True),
                    ReportBatch.period_year == year,
                    ReportBatch.ppat_id.in_(ppat_ids),
                )
            ).all()
        )
        if ppat_ids
        else []
    )
    by_key = {(b.ppat_id, b.period_month): b for b in batches}

    out = []
    for p in ppats:
        reported = 0
        months = []
        for m in range(1, 13):
            b = by_key.get((p.id, m))
            if not b:
                months.append({"month": m, "status": "MISSING", "batch_id": None, "version_no": None, "akta_count": 0, "anomaly_count": 0})
            else:
                reported += 1
                anom = b.anomaly_below_njop + b.anomaly_missing_ntpn + b.anomaly_tax_mismatch + b.anomaly_out_of_period
                months.append({
                    "month": m,
                    "status": "REPORTED",
                    "batch_id": b.id,
                    "version_no": 1,
                    "akta_count": b.total_rows,
                    "anomaly_count": anom,
                })
        out.append({
            "ppat_id": p.id,
            "nik_notaris": p.nik_notaris,
            "nama_notaris": p.nama_notaris,
            "section_name": p.assigned_section.name if p.assigned_section else None,
            "reported_months": reported,
            "months": months,
        })
    return out


@router.get("/transactions")
def list_transactions(
    year: int = Query(2026),
    month: int | None = Query(None),
    section_id: str | None = Query(None),
    ppat_id: int | None = Query(None),
    jenis_transaksi_code: str | None = Query(None),
    objek_kec: str | None = Query(None),
    anomaly_type: str | None = Query(None),
    search: str | None = Query(None),
    sort_by: str = Query("tgl_akta"),
    sort_dir: str = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    rows = _query_active_txs(db, user, year, month, section_id, ppat_id, jenis_transaksi_code, objek_kec, anomaly_type, search, sort_by, sort_dir)
    start = (page - 1) * page_size
    page_items = rows[start : start + page_size]
    return {
        "items": [serialize_transaction(r) for r in page_items],
        "total": len(rows),
        "page": page,
        "page_size": page_size,
        "sum_nilai_pengalihan": sum(float(r.nilai_pengalihan) for r in rows),
        "sum_total_njop": sum(float(r.total_njop) for r in rows),
        "sum_setoran": sum(float(r.jumlah_setoran) for r in rows),
    }


@router.get("/transactions/export")
def export_transactions(
    request: Request,
    format: str = Query("xlsx", pattern="^(xlsx|csv)$"),
    year: int = Query(2026),
    month: int | None = Query(None),
    section_id: str | None = Query(None),
    ppat_id: int | None = Query(None),
    jenis_transaksi_code: str | None = Query(None),
    objek_kec: str | None = Query(None),
    anomaly_type: str | None = Query(None),
    search: str | None = Query(None),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    rows = _query_active_txs(db, user, year, month, section_id, ppat_id, jenis_transaksi_code, objek_kec, anomaly_type, search)
    scope_slug = (user.section.name if (user.role == "PENGAWASAN" and user.section) else "KPP734_Global").replace(" ", "_")
    period_slug = f"{year}_{month:02d}" if month else str(year)
    filename = f"Transaksi_PPAT_{scope_slug}_{period_slug}.{format}"

    record_audit(db, user, "DATA_EXPORT", "TRANSACTIONS", scope_slug, f"Ekspor {len(rows)} baris transaksi olahan ke {filename}", get_client_ip(request))
    db.commit()

    dict_rows = [
        {
            "row_no": idx,
            "no_akta": r.no_akta,
            "tgl_akta": r.tgl_akta,
            "jenis_transaksi": r.jenis_transaksi,
            "penjual_nama": r.penjual_nama,
            "penjual_npwp_nik": r.penjual_npwp_nik or "",
            "penjual_alamat": r.penjual_alamat or "",
            "penjual_desa_kel": r.penjual_desa_kel or "",
            "penjual_kec": r.penjual_kec or "",
            "pembeli_nama": r.pembeli_nama,
            "pembeli_npwp_nik": r.pembeli_npwp_nik or "",
            "pembeli_alamat": r.pembeli_alamat or "",
            "pembeli_desa_kel": r.pembeli_desa_kel or "",
            "pembeli_kec": r.pembeli_kec or "",
            "objek_alamat": r.objek_alamat or "",
            "objek_desa_kel": r.objek_desa_kel or "",
            "objek_kec": r.objek_kec or "",
            "luas_tanah_m2": float(r.luas_tanah_m2),
            "luas_bangunan_m2": float(r.luas_bangunan_m2),
            "nop": r.nop or "",
            "njop_tanah": float(r.njop_tanah),
            "njop_bangunan": float(r.njop_bangunan),
            "nilai_pengalihan": float(r.nilai_pengalihan),
            "ntpn": r.ntpn or "",
            "tgl_penyetoran": r.tgl_penyetoran or "",
            "jumlah_setoran": float(r.jumlah_setoran),
            "keterangan": r.keterangan or "",
        }
        for idx, r in enumerate(rows, start=1)
    ]

    if format == "csv":
        csv_headers = [
            "NO.", "NO. AKTA", "TGL AKTA", "JENIS TRANSAKSI",
            "PENJUAL NAMA", "PENJUAL NPWP/NIK", "PENJUAL ALAMAT", "PENJUAL DESA/KEL", "PENJUAL KEC",
            "PEMBELI NAMA", "PEMBELI NPWP/NIK", "PEMBELI ALAMAT", "PEMBELI DESA/KEL", "PEMBELI KEC",
            "ALAMAT TANAH/BANGUNAN", "DESA/KEL TANAH BANGUNAN", "KEC TANAH BANGUNAN",
            "LUAS TANAH", "LUAS BANGUNAN", "NOP", "NJOP TANAH", "NJOP BANGUNAN",
            "NILAI PENGALIHAN", "NTPN", "TGL PENYETORAN", "JUMLAH", "KET",
        ]
        buf = io.StringIO()
        buf.write("\ufeff")
        writer = csv.writer(buf)
        writer.writerow(csv_headers)
        for d in dict_rows:
            writer.writerow([
                d["row_no"], d["no_akta"], d["tgl_akta"], d["jenis_transaksi"],
                d["penjual_nama"], f"'{d['penjual_npwp_nik']}" if d["penjual_npwp_nik"] else "",
                d["penjual_alamat"], d["penjual_desa_kel"], d["penjual_kec"],
                d["pembeli_nama"], f"'{d['pembeli_npwp_nik']}" if d["pembeli_npwp_nik"] else "",
                d["pembeli_alamat"], d["pembeli_desa_kel"], d["pembeli_kec"],
                d["objek_alamat"], d["objek_desa_kel"], d["objek_kec"],
                d["luas_tanah_m2"], d["luas_bangunan_m2"], f"'{d['nop']}" if d["nop"] else "",
                d["njop_tanah"], d["njop_bangunan"], d["nilai_pengalihan"],
                f"'{d['ntpn']}" if d["ntpn"] else "", d["tgl_penyetoran"], d["jumlah_setoran"], d["keterangan"],
            ])
        return StreamingResponse(
            iter([buf.getvalue().encode("utf-8")]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
        )

    unique_ppats = {r.ppat_id: r.ppat for r in rows}
    if len(unique_ppats) == 1:
        only_ppat = next(iter(unique_ppats.values()))
        meta_nama = only_ppat.nama_notaris
        meta_nik = only_ppat.nik_notaris
    elif len(unique_ppats) > 1:
        meta_nama = f"Gabungan ({len(unique_ppats)} PPAT)"
        meta_nik = "Semua NIK"
    elif ppat_id is not None:
        picked = db.get(PPATMaster, ppat_id)
        meta_nama = picked.nama_notaris if picked else "-"
        meta_nik = picked.nik_notaris if picked else "-"
    else:
        meta_nama = "-"
        meta_nik = "-"

    xlsx_bytes = build_raw_excel_bytes(
        nama_notaris=meta_nama,
        nik_notaris=meta_nik,
        period_month=month,
        period_year=year,
        rows=dict_rows,
    )
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@router.get("/batches/{batch_id}/raw-download")
def download_raw_soft_copy(
    batch_id: int,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    batch = db.get(ReportBatch, batch_id)
    if not batch or batch.status != "COMMITTED":
        raise HTTPException(status_code=404, detail="Arsip batch tidak ditemukan.")

    raw_dir = settings.raw_upload_path.resolve()
    file_path = (raw_dir / batch.stored_path).resolve()
    if not str(file_path).startswith(str(raw_dir)) or not file_path.exists():
        raise HTTPException(status_code=404, detail="Berkas Excel mentah tidak ditemukan pada penyimpanan server.")

    record_audit(
        db,
        user,
        "RAW_DOWNLOAD",
        "REPORT_BATCH",
        str(batch.id),
        f'Unduh raw soft copy Excel "{batch.original_filename}" (SHA-256 {batch.file_sha256[:10]})',
        get_client_ip(request),
    )
    db.commit()

    return FileResponse(
        path=str(file_path),
        media_type=batch.mime_type,
        filename=batch.original_filename,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(batch.original_filename)}"},
    )


@router.get("/batches/{batch_id}/versions")
def batch_versions(
    batch_id: int,
    _user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    target = db.get(ReportBatch, batch_id)
    if not target:
        raise HTTPException(status_code=404, detail="Batch tidak ditemukan.")
    versions = list(
        db.scalars(
            select(ReportBatch)
            .options(
                joinedload(ReportBatch.ppat).joinedload(PPATMaster.assigned_section),
                joinedload(ReportBatch.uploader),
            )
            .where(
                ReportBatch.status == "COMMITTED",
                ReportBatch.ppat_id == target.ppat_id,
                ReportBatch.period_year == target.period_year,
                ReportBatch.period_month == target.period_month,
            )
            .order_by(ReportBatch.version_no.desc())
        ).all()
    )
    return [serialize_batch(v) for v in versions]
