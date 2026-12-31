import csv
import io
import re
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import asc, case, desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from ..config import settings
from ..database import get_db
from ..excel_engine import (
    JENIS_TRANSAKSI_LABELS,
    MONTH_SHORT_ID,
    build_ppat_sheets_excel_bytes,
    clean_tax_id,
    month_label,
    sanitize_spreadsheet_text,
)
from ..models import ARMaster, MappingTemplate, PPATMaster, PPATTransaction, ReportBatch, Section, User, WPMaster
from ..schemas import TransactionUpdateRequest
from ..security import get_client_ip, record_audit, require_roles
from ..serializers import _iso, serialize_transaction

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


def _parse_int_csv(raw: str | None, field: str) -> list[int]:
    if not raw or not raw.strip():
        return []
    out: list[int] = []
    for tok in raw.split(","):
        tok = tok.strip()
        if not tok:
            continue
        if not (tok.isascii() and tok.isdigit() and len(tok) <= 10 and int(tok) > 0):
            raise HTTPException(status_code=400, detail=f"Parameter {field} tidak valid.")
        out.append(int(tok))
    return out


def _parse_str_csv(raw: str | None) -> list[str]:
    if not raw or not raw.strip():
        return []
    return [tok.strip() for tok in raw.split(",") if tok.strip()]


def _anomaly_clause(anomaly_type: str):
    if anomaly_type == "ALL_ANOMALY":
        return PPATTransaction.has_anomaly.is_(True)
    if anomaly_type == "BELOW_NJOP":
        return PPATTransaction.flag_below_njop.is_(True)
    if anomaly_type == "MISSING_NTPN":
        return PPATTransaction.flag_missing_ntpn.is_(True)
    if anomaly_type == "TAX_MISMATCH":
        return PPATTransaction.flag_tax_rate_mismatch.is_(True)
    if anomaly_type == "OUT_OF_PERIOD":
        return PPATTransaction.flag_out_of_period.is_(True)
    if anomaly_type == "CLEAN":
        return PPATTransaction.has_anomaly.is_(False)
    return None


def _normalize_wp_rows(rows) -> set[str]:
    out: set[str] = set()
    for npwp, npwp16, nik in rows:
        for val in (npwp, npwp16, nik):
            if val and str(val).strip():
                s = str(val).strip()
                out.add(s)
                digits = re.sub(r"\D+", "", s)
                if digits:
                    out.add(digits)
                    if len(digits) == 15:
                        out.add(digits.zfill(16))
    return out


def _get_pengawasan_wp_set(db: Session, user: User) -> set[str] | None:
    """Return allowed WP NPWP / NPWP16 / NIK set for PENGAWASAN users (None means unrestricted for PKD)."""
    if user.role != "PENGAWASAN":
        return None
    linked_ar = db.scalar(
        select(ARMaster).where(ARMaster.user_id == user.id, ARMaster.is_active.is_(True))
    )
    if linked_ar is not None:
        rows = db.execute(
            select(WPMaster.npwp_nik, WPMaster.npwp16, WPMaster.nik).where(
                WPMaster.assigned_ar_id == linked_ar.id
            )
        ).all()
    else:
        if not user.section_id:
            return set()
        rows = db.execute(
            select(WPMaster.npwp_nik, WPMaster.npwp16, WPMaster.nik).where(
                WPMaster.assigned_section_id == user.section_id
            )
        ).all()
    return _normalize_wp_rows(rows)


def _get_wp_set_for_ar_ids(db: Session, ar_ids: list[int], user: User) -> set[str]:
    if not ar_ids:
        return set()
    q = select(WPMaster.npwp_nik, WPMaster.npwp16, WPMaster.nik).where(
        WPMaster.assigned_ar_id.in_(ar_ids)
    )
    if user.role == "PENGAWASAN":
        if not user.section_id:
            return set()
        q = q.where(WPMaster.assigned_section_id == user.section_id)
    return _normalize_wp_rows(db.execute(q).all())


def _build_active_tx_filter_stmt(
    stmt,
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
    months: str | None = None,
    ppat_ids: str | None = None,
    jenis_codes: str | None = None,
    objek_kecs: str | None = None,
    objek_desa_kel: str | None = None,
    objek_desa_kels: str | None = None,
    ar_ids: str | None = None,
    anomaly_types: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    min_nilai: float | None = None,
    max_nilai: float | None = None,
    tx_ids: str | None = None,
):
    eff_scope = _resolve_section_scope(user, section_param)
    stmt = stmt.where(
        PPATTransaction.is_active_version.is_(True),
        PPATTransaction.period_year == year,
    )

    eff_months = _parse_int_csv(months, "months")
    if not eff_months and month is not None:
        eff_months = [month]
    if eff_months:
        stmt = stmt.where(PPATTransaction.period_month.in_(eff_months))

    wp_set = _get_pengawasan_wp_set(db, user)
    if wp_set is not None:
        if not wp_set:
            stmt = stmt.where(PPATTransaction.id == -1)
        else:
            stmt = stmt.where(
                or_(
                    PPATTransaction.penjual_npwp_nik.in_(wp_set),
                    PPATTransaction.pembeli_npwp_nik.in_(wp_set),
                )
            )
    else:
        stmt = _filter_sections(stmt, eff_scope)

    eff_ar_ids = _parse_int_csv(ar_ids, "ar_ids")
    if eff_ar_ids:
        ar_wp_set = _get_wp_set_for_ar_ids(db, eff_ar_ids, user)
        if not ar_wp_set:
            stmt = stmt.where(PPATTransaction.id == -1)
        else:
            stmt = stmt.where(
                or_(
                    PPATTransaction.penjual_npwp_nik.in_(ar_wp_set),
                    PPATTransaction.pembeli_npwp_nik.in_(ar_wp_set),
                )
            )

    eff_ppat_ids = _parse_int_csv(ppat_ids, "ppat_ids")
    if not eff_ppat_ids and ppat_id is not None:
        eff_ppat_ids = [ppat_id]
    if eff_ppat_ids:
        stmt = stmt.where(PPATTransaction.ppat_id.in_(eff_ppat_ids))

    eff_jenis = _parse_str_csv(jenis_codes)
    if not eff_jenis and jenis_code:
        eff_jenis = [jenis_code]
    if eff_jenis:
        stmt = stmt.where(PPATTransaction.jenis_transaksi_code.in_(eff_jenis))

    eff_kecs = _parse_str_csv(objek_kecs)
    if not eff_kecs and objek_kec:
        eff_kecs = [objek_kec]
    if eff_kecs:
        stmt = stmt.where(PPATTransaction.objek_kec.in_(eff_kecs))

    eff_kels = _parse_str_csv(objek_desa_kels)
    if not eff_kels and objek_desa_kel:
        eff_kels = [objek_desa_kel]
    if eff_kels:
        stmt = stmt.where(PPATTransaction.objek_desa_kel.in_(eff_kels))

    eff_anoms = _parse_str_csv(anomaly_types)
    if not eff_anoms and anomaly_type:
        eff_anoms = [anomaly_type]
    if eff_anoms:
        clauses = [c for c in (_anomaly_clause(a) for a in eff_anoms) if c is not None]
        if clauses:
            stmt = stmt.where(or_(*clauses) if len(clauses) > 1 else clauses[0])

    if date_from and date_from.strip():
        stmt = stmt.where(PPATTransaction.tgl_akta >= date_from.strip())
    if date_to and date_to.strip():
        stmt = stmt.where(PPATTransaction.tgl_akta <= date_to.strip())
    if min_nilai is not None:
        stmt = stmt.where(PPATTransaction.nilai_pengalihan >= min_nilai)
    if max_nilai is not None:
        stmt = stmt.where(PPATTransaction.nilai_pengalihan <= max_nilai)

    eff_tx_ids = _parse_int_csv(tx_ids, "tx_ids")
    if eff_tx_ids:
        stmt = stmt.where(PPATTransaction.id.in_(eff_tx_ids))

    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                PPATTransaction.no_akta.ilike(pat),
                PPATTransaction.penjual_nama.ilike(pat),
                PPATTransaction.pembeli_nama.ilike(pat),
                PPATTransaction.nop.ilike(pat),
                PPATTransaction.ntpn.ilike(pat),
                PPATTransaction.jenis_nomor_hak.ilike(pat),
                PPATTransaction.objek_kec.ilike(pat),
                PPATTransaction.objek_desa_kel.ilike(pat),
                PPATMaster.nama_notaris.ilike(pat),
                PPATMaster.nik_notaris.ilike(pat),
            )
        )
    return stmt


def _apply_tx_sort(stmt, sort_by: str, sort_dir: str):
    sort_col = {
        "nilai_pengalihan": PPATTransaction.nilai_pengalihan,
        "total_njop": PPATTransaction.total_njop,
        "jumlah_setoran": PPATTransaction.jumlah_setoran,
        "no_akta": PPATTransaction.no_akta,
        "ppat_nama": PPATMaster.nama_notaris,
        "status": PPATTransaction.has_anomaly,
    }.get(sort_by, PPATTransaction.tgl_akta)
    return stmt.order_by(asc(sort_col) if sort_dir == "asc" else desc(sort_col), desc(PPATTransaction.id))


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
    months: str | None = None,
    ppat_ids: str | None = None,
    jenis_codes: str | None = None,
    objek_kecs: str | None = None,
    objek_desa_kel: str | None = None,
    objek_desa_kels: str | None = None,
    ar_ids: str | None = None,
    anomaly_types: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    min_nilai: float | None = None,
    max_nilai: float | None = None,
    tx_ids: str | None = None,
) -> list[PPATTransaction]:
    base = (
        select(PPATTransaction)
        .join(PPATMaster, PPATTransaction.ppat_id == PPATMaster.id)
        .options(joinedload(PPATTransaction.ppat).joinedload(PPATMaster.assigned_section))
    )
    stmt = _build_active_tx_filter_stmt(
        base, db, user, year, month, section_param, ppat_id, jenis_code, objek_kec, anomaly_type, search,
        months=months, ppat_ids=ppat_ids, jenis_codes=jenis_codes, objek_kecs=objek_kecs,
        objek_desa_kel=objek_desa_kel, objek_desa_kels=objek_desa_kels, ar_ids=ar_ids,
        anomaly_types=anomaly_types, date_from=date_from, date_to=date_to,
        min_nilai=min_nilai, max_nilai=max_nilai, tx_ids=tx_ids,
    )
    stmt = _apply_tx_sort(stmt, sort_by, sort_dir)
    return list(db.scalars(stmt).all())


def _tx_agg_columns():
    return (
        func.count(PPATTransaction.id),
        func.coalesce(func.sum(PPATTransaction.nilai_pengalihan), 0),
        func.coalesce(func.sum(PPATTransaction.total_njop), 0),
        func.coalesce(func.sum(PPATTransaction.jumlah_setoran), 0),
        func.coalesce(func.sum(case((PPATTransaction.has_anomaly.is_(True), 1), else_=0)), 0),
        func.coalesce(func.sum(case((PPATTransaction.flag_below_njop.is_(True), 1), else_=0)), 0),
        func.coalesce(func.sum(case((PPATTransaction.flag_missing_ntpn.is_(True), 1), else_=0)), 0),
        func.coalesce(func.sum(case((PPATTransaction.flag_tax_rate_mismatch.is_(True), 1), else_=0)), 0),
        func.coalesce(func.sum(case((PPATTransaction.flag_out_of_period.is_(True), 1), else_=0)), 0),
    )


@router.get("/dashboard/summary")
def dashboard_summary(
    year: int = Query(2026),
    month: int | None = Query(None),
    months: str | None = Query(None),
    section_id: str | None = Query(None),
    ppat_id: int | None = Query(None),
    ppat_ids: str | None = Query(None),
    jenis_transaksi_code: str | None = Query(None),
    objek_kec: str | None = Query(None),
    objek_kecs: str | None = Query(None),
    objek_desa_kel: str | None = Query(None),
    objek_desa_kels: str | None = Query(None),
    ar_ids: str | None = Query(None),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    eff_scope = _resolve_section_scope(user, section_id)
    eff_months = _parse_int_csv(months, "months")
    if not eff_months and month is not None:
        eff_months = [month]
    eff_ppat_ids = _parse_int_csv(ppat_ids, "ppat_ids")
    if not eff_ppat_ids and ppat_id is not None:
        eff_ppat_ids = [ppat_id]

    agg_stmt = _build_active_tx_filter_stmt(
        select(*_tx_agg_columns()).join(PPATMaster, PPATTransaction.ppat_id == PPATMaster.id),
        db,
        user,
        year,
        month,
        section_id,
        ppat_id,
        jenis_transaksi_code,
        objek_kec,
        months=months,
        ppat_ids=ppat_ids,
        objek_kecs=objek_kecs,
        objek_desa_kel=objek_desa_kel,
        objek_desa_kels=objek_desa_kels,
        ar_ids=ar_ids,
    )
    (
        total_akta,
        total_nilai,
        total_njop,
        total_setoran,
        total_anomalies,
        below_njop,
        missing_ntpn,
        tax_mismatch,
        out_of_period,
    ) = db.execute(agg_stmt).one()
    total_akta = int(total_akta or 0)
    total_anomalies = int(total_anomalies or 0)
    below_njop = int(below_njop or 0)
    missing_ntpn = int(missing_ntpn or 0)
    tax_mismatch = int(tax_mismatch or 0)
    out_of_period = int(out_of_period or 0)

    ppat_stmt = select(PPATMaster.id).where(PPATMaster.status != "INACTIVE")
    ppat_stmt = _filter_sections(ppat_stmt, eff_scope)
    if eff_ppat_ids:
        ppat_stmt = ppat_stmt.where(PPATMaster.id.in_(eff_ppat_ids))
    scoped_ids = list(db.scalars(ppat_stmt).all())

    reported_count = 0
    if scoped_ids:
        reported_stmt = select(func.count(func.distinct(ReportBatch.ppat_id))).where(
            ReportBatch.status == "COMMITTED",
            ReportBatch.is_active_version.is_(True),
            ReportBatch.period_year == year,
            ReportBatch.ppat_id.in_(scoped_ids),
        )
        if eff_months:
            reported_stmt = reported_stmt.where(ReportBatch.period_month.in_(eff_months))
        reported_count = int(db.scalar(reported_stmt) or 0)

    unassigned_count = int(
        db.scalar(select(func.count(PPATMaster.id)).where(PPATMaster.status == "UNASSIGNED")) or 0
    )

    prior_akta, prior_nilai, prior_setoran = None, None, None
    single_month = eff_months[0] if len(eff_months) == 1 else None
    if single_month:
        prev_year, prev_month = (year - 1, 12) if single_month == 1 else (year, single_month - 1)
        prior_stmt = _build_active_tx_filter_stmt(
            select(
                func.count(PPATTransaction.id),
                func.coalesce(func.sum(PPATTransaction.nilai_pengalihan), 0),
                func.coalesce(func.sum(PPATTransaction.jumlah_setoran), 0),
            ).join(PPATMaster, PPATTransaction.ppat_id == PPATMaster.id),
            db,
            user,
            prev_year,
            prev_month,
            section_id,
            ppat_id,
            jenis_transaksi_code,
            objek_kec,
            ppat_ids=ppat_ids,
        )
        pa, pn, ps = db.execute(prior_stmt).one()
        prior_akta, prior_nilai, prior_setoran = int(pa or 0), float(pn or 0), float(ps or 0)

    scope_label = "Seluruh Seksi KPP Pratama Batulicin"
    if eff_scope:
        labels = list(db.scalars(select(Section.name).where(Section.id.in_(eff_scope - {None})).order_by(Section.id)))
        if None in eff_scope:
            labels.append("PPAT tanpa seksi")
        scope_label = ", ".join(labels) or "Seksi Pengawasan"

    if not eff_months or len(eff_months) == 12:
        period_lbl = f"YTD {year}"
    elif len(eff_months) == 1:
        period_lbl = f"{month_label(eff_months[0])} {year}"
    else:
        sm = sorted(eff_months)
        period_lbl = f"{MONTH_SHORT_ID[sm[0] - 1]}–{MONTH_SHORT_ID[sm[-1] - 1]} {year}"

    missing_ppat = max(0, len(scoped_ids) - reported_count)

    if not scoped_ids:
        finding = "Belum ada PPAT aktif pada seksi yang dipilih."
    elif missing_ppat > 0:
        finding = f"{missing_ppat} dari {len(scoped_ids)} PPAT belum menyampaikan laporan {period_lbl}; {total_anomalies} akta perlu peninjauan pajak."
    elif total_anomalies == 0:
        finding = f"Seluruh {len(scoped_ids)} PPAT telah melapor dan tidak ditemukan indikasi anomali pada periode terpilih."
    else:
        finding = f"{total_anomalies} akta memiliki indikasi anomali ({below_njop} di bawah NJOP, {missing_ntpn} tanpa NTPN)."

    latest_batch = db.scalar(
        select(ReportBatch.committed_at)
        .where(ReportBatch.status == "COMMITTED")
        .order_by(desc(ReportBatch.committed_at))
        .limit(1)
    )

    return {
        "scope_label": scope_label,
        "period_label": period_lbl,
        "total_akta": total_akta,
        "total_nilai_pengalihan": float(total_nilai or 0),
        "total_njop": float(total_njop or 0),
        "total_setoran": float(total_setoran or 0),
        "ppat_total_scoped": len(scoped_ids),
        "ppat_reported_scoped": reported_count,
        "ppat_unassigned_count": unassigned_count,
        "total_anomalies": total_anomalies,
        "anomaly_below_njop": below_njop,
        "anomaly_missing_ntpn": missing_ntpn,
        "anomaly_tax_mismatch": tax_mismatch,
        "anomaly_out_of_period": out_of_period,
        "prior_period_akta": prior_akta,
        "prior_period_nilai": prior_nilai,
        "prior_period_setoran": prior_setoran,
        "finding_headline": finding,
        "last_updated_at": _iso(latest_batch) or "",
    }


@router.get("/dashboard/trends")
def dashboard_trends(
    year: int = Query(2026),
    section_id: str | None = Query(None),
    ppat_id: int | None = Query(None),
    ppat_ids: str | None = Query(None),
    jenis_transaksi_code: str | None = Query(None),
    objek_kec: str | None = Query(None),
    objek_kecs: str | None = Query(None),
    objek_desa_kel: str | None = Query(None),
    objek_desa_kels: str | None = Query(None),
    ar_ids: str | None = Query(None),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    stmt = _build_active_tx_filter_stmt(
        select(
            PPATTransaction.period_month,
            func.count(PPATTransaction.id),
            func.coalesce(func.sum(PPATTransaction.nilai_pengalihan), 0),
            func.coalesce(func.sum(PPATTransaction.total_njop), 0),
            func.coalesce(func.sum(PPATTransaction.jumlah_setoran), 0),
            func.coalesce(func.sum(case((PPATTransaction.has_anomaly.is_(True), 1), else_=0)), 0),
        ).join(PPATMaster, PPATTransaction.ppat_id == PPATMaster.id),
        db,
        user,
        year,
        None,
        section_id,
        ppat_id,
        jenis_transaksi_code,
        objek_kec,
        ppat_ids=ppat_ids,
        objek_kecs=objek_kecs,
        objek_desa_kel=objek_desa_kel,
        objek_desa_kels=objek_desa_kels,
        ar_ids=ar_ids,
    ).group_by(PPATTransaction.period_month)
    by_month = {int(row[0]): row for row in db.execute(stmt).all()}

    out = []
    for idx, short in enumerate(MONTH_SHORT_ID):
        m = idx + 1
        row = by_month.get(m)
        out.append(
            {
                "month": m,
                "month_short": short,
                "akta_count": int(row[1]) if row else 0,
                "nilai_pengalihan": float(row[2]) if row else 0.0,
                "total_njop": float(row[3]) if row else 0.0,
                "total_setoran": float(row[4]) if row else 0.0,
                "anomaly_count": int(row[5]) if row else 0,
            }
        )
    return out


@router.get("/dashboard/breakdown")
def dashboard_breakdown(
    year: int = Query(2026),
    month: int | None = Query(None),
    months: str | None = Query(None),
    section_id: str | None = Query(None),
    ppat_id: int | None = Query(None),
    ppat_ids: str | None = Query(None),
    jenis_transaksi_code: str | None = Query(None),
    objek_kec: str | None = Query(None),
    objek_kecs: str | None = Query(None),
    objek_desa_kel: str | None = Query(None),
    objek_desa_kels: str | None = Query(None),
    ar_ids: str | None = Query(None),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    base_metrics = (
        func.count(PPATTransaction.id),
        func.coalesce(func.sum(PPATTransaction.nilai_pengalihan), 0),
        func.coalesce(func.sum(PPATTransaction.total_njop), 0),
        func.coalesce(func.sum(PPATTransaction.jumlah_setoran), 0),
        func.coalesce(func.sum(case((PPATTransaction.has_anomaly.is_(True), 1), else_=0)), 0),
    )

    def _run_group(select_cols, group_cols, key_fn, label_fn):
        stmt = _build_active_tx_filter_stmt(
            select(*select_cols, *base_metrics)
            .join(PPATMaster, PPATTransaction.ppat_id == PPATMaster.id)
            .outerjoin(Section, PPATMaster.assigned_section_id == Section.id),
            db,
            user,
            year,
            month,
            section_id,
            ppat_id,
            jenis_transaksi_code,
            objek_kec,
            months=months,
            ppat_ids=ppat_ids,
            objek_kecs=objek_kecs,
            objek_desa_kel=objek_desa_kel,
            objek_desa_kels=objek_desa_kels,
            ar_ids=ar_ids,
        ).group_by(*group_cols)
        n = len(select_cols)
        items = []
        for row in db.execute(stmt).all():
            head = row[:n]
            cnt, nilai, njop, setoran, anom = row[n:]
            items.append(
                {
                    "key": key_fn(head),
                    "label": label_fn(head),
                    "akta_count": int(cnt or 0),
                    "nilai_pengalihan": float(nilai or 0),
                    "total_njop": float(njop or 0),
                    "total_setoran": float(setoran or 0),
                    "anomaly_count": int(anom or 0),
                    "share_pct": 0.0,
                }
            )
        items.sort(key=lambda x: x["nilai_pengalihan"], reverse=True)
        return items

    by_jenis = _run_group(
        (PPATTransaction.jenis_transaksi_code, func.max(PPATTransaction.jenis_transaksi)),
        (PPATTransaction.jenis_transaksi_code,),
        lambda h: h[0],
        lambda h: JENIS_TRANSAKSI_LABELS.get(h[0], h[1] or h[0]),
    )
    by_kec = _run_group(
        (PPATTransaction.objek_kec,),
        (PPATTransaction.objek_kec,),
        lambda h: h[0] or "Tidak disebutkan",
        lambda h: h[0] or "Tidak disebutkan",
    )
    by_ppat = _run_group(
        (PPATTransaction.ppat_id, PPATMaster.nama_notaris),
        (PPATTransaction.ppat_id, PPATMaster.nama_notaris),
        lambda h: str(h[0]),
        lambda h: h[1],
    )
    by_section = _run_group(
        (PPATMaster.assigned_section_id, Section.name),
        (PPATMaster.assigned_section_id, Section.name),
        lambda h: str(h[0] or "UNASSIGNED"),
        lambda h: h[1] if h[1] else "Belum Di-assign",
    )

    total_nilai = sum(x["nilai_pengalihan"] for x in by_jenis) or 1.0
    for group in (by_jenis, by_kec, by_ppat, by_section):
        for item in group:
            item["share_pct"] = round((item["nilai_pengalihan"] / total_nilai) * 100.0, 1)

    kec_stmt = _build_active_tx_filter_stmt(
        select(PPATTransaction.objek_kec)
        .join(PPATMaster, PPATTransaction.ppat_id == PPATMaster.id)
        .where(PPATTransaction.objek_kec.is_not(None))
        .distinct(),
        db,
        user,
        year,
        month,
        section_id,
        ppat_id,
        jenis_transaksi_code,
        None,
        months=months,
    )
    distinct_kec = sorted(k for k in db.scalars(kec_stmt).all() if k)

    kel_stmt = _build_active_tx_filter_stmt(
        select(PPATTransaction.objek_desa_kel)
        .join(PPATMaster, PPATTransaction.ppat_id == PPATMaster.id)
        .where(PPATTransaction.objek_desa_kel.is_not(None))
        .distinct(),
        db,
        user,
        year,
        month,
        section_id,
        ppat_id,
        jenis_transaksi_code,
        objek_kec,
        months=months,
        objek_kecs=objek_kecs,
    )
    distinct_kel = sorted(k for k in db.scalars(kel_stmt).all() if k)

    return {
        "byJenis": by_jenis,
        "byKecamatan": by_kec,
        "byPpat": by_ppat,
        "bySection": by_section,
        "distinctKecamatan": distinct_kec,
        "distinctKelurahan": distinct_kel,
    }


def _compute_compliance_rows(
    db: Session,
    user: User,
    year: int,
    section_id: str | None = None,
    ppat_ids: str | None = None,
) -> list[dict[str, Any]]:
    eff_scope = _resolve_section_scope(user, section_id)
    stmt = (
        select(PPATMaster)
        .options(joinedload(PPATMaster.assigned_section), joinedload(PPATMaster.assigned_ar))
        .where(PPATMaster.status != "INACTIVE")
    )
    stmt = _filter_sections(stmt, eff_scope)
    eff_ppat_ids = _parse_int_csv(ppat_ids, "ppat_ids")
    if eff_ppat_ids:
        stmt = stmt.where(PPATMaster.id.in_(eff_ppat_ids))
    ppats = list(db.scalars(stmt.order_by(PPATMaster.id.asc())).all())
    ppat_ids_list = [p.id for p in ppats]
    batches = (
        list(
            db.scalars(
                select(ReportBatch).where(
                    ReportBatch.status == "COMMITTED",
                    ReportBatch.is_active_version.is_(True),
                    ReportBatch.period_year == year,
                    ReportBatch.ppat_id.in_(ppat_ids_list),
                )
            ).all()
        )
        if ppat_ids_list
        else []
    )
    by_key = {(b.ppat_id, b.period_month): b for b in batches}

    jenis_by_ppat: dict[int, list[dict[str, Any]]] = {}
    if ppat_ids_list:
        j_stmt = (
            select(
                PPATTransaction.ppat_id,
                PPATTransaction.jenis_transaksi_code,
                func.count(PPATTransaction.id),
                func.coalesce(func.sum(PPATTransaction.nilai_pengalihan), 0),
                func.coalesce(func.sum(PPATTransaction.jumlah_setoran), 0),
            )
            .where(
                PPATTransaction.is_active_version.is_(True),
                PPATTransaction.period_year == year,
                PPATTransaction.ppat_id.in_(ppat_ids_list),
            )
            .group_by(PPATTransaction.ppat_id, PPATTransaction.jenis_transaksi_code)
        )
        for pid, code, cnt, sum_nilai, sum_setoran in db.execute(j_stmt).all():
            jenis_by_ppat.setdefault(int(pid), []).append(
                {
                    "code": code,
                    "label": JENIS_TRANSAKSI_LABELS.get(code, code),
                    "count": int(cnt),
                    "nilai_pengalihan": float(sum_nilai or 0),
                    "total_setoran": float(sum_setoran or 0),
                }
            )
        # Merge manual counts from PDF-only batches (no Excel transaction rows yet)
        tx_batch_ids = {
            int(bid)
            for (bid,) in db.execute(
                select(PPATTransaction.batch_id)
                .where(
                    PPATTransaction.is_active_version.is_(True),
                    PPATTransaction.period_year == year,
                    PPATTransaction.ppat_id.in_(ppat_ids_list),
                )
                .distinct()
            ).all()
        }
        for b in batches:
            if b.id in tx_batch_ids or not b.manual_jenis_counts_json or not b.ppat_id:
                continue
            bucket = {item["code"]: item for item in jenis_by_ppat.setdefault(int(b.ppat_id), [])}
            for code, cnt in (b.manual_jenis_counts_json or {}).items():
                try:
                    c_int = int(cnt)
                except (TypeError, ValueError):
                    continue
                if c_int <= 0:
                    continue
                if code in bucket:
                    bucket[code]["count"] += c_int
                else:
                    entry = {
                        "code": code,
                        "label": JENIS_TRANSAKSI_LABELS.get(code, code),
                        "count": c_int,
                        "nilai_pengalihan": 0.0,
                        "total_setoran": 0.0,
                    }
                    jenis_by_ppat[int(b.ppat_id)].append(entry)
                    bucket[code] = entry
        for items in jenis_by_ppat.values():
            items.sort(key=lambda x: x["count"], reverse=True)

    out = []
    for p in ppats:
        reported = 0
        total_akta_year = 0
        total_nilai_year = 0.0
        total_setoran_year = 0.0
        months = []
        for m in range(1, 13):
            b = by_key.get((p.id, m))
            if not b:
                months.append({
                    "month": m,
                    "status": "MISSING",
                    "batch_id": None,
                    "version_no": None,
                    "akta_count": 0,
                    "anomaly_count": 0,
                    "nilai_pengalihan": 0.0,
                    "total_setoran": 0.0,
                })
            else:
                reported += 1
                total_akta_year += int(b.total_rows or 0)
                b_nilai = float(b.total_nilai_pengalihan or 0)
                b_setoran = float(b.total_setoran or 0)
                total_nilai_year += b_nilai
                total_setoran_year += b_setoran
                anom = b.anomaly_below_njop + b.anomaly_missing_ntpn + b.anomaly_tax_mismatch + b.anomaly_out_of_period
                months.append({
                    "month": m,
                    "status": "REPORTED",
                    "batch_id": b.id,
                    "version_no": 1,
                    "akta_count": b.total_rows,
                    "anomaly_count": anom,
                    "nilai_pengalihan": b_nilai,
                    "total_setoran": b_setoran,
                })
        out.append({
            "ppat_id": p.id,
            "nik_notaris": p.nik_notaris,
            "nama_notaris": p.nama_notaris,
            "section_name": p.assigned_section.name if p.assigned_section else None,
            "ar_name": p.assigned_ar.nama if p.assigned_ar else None,
            "kabupaten": p.kabupaten,
            "reported_months": reported,
            "total_akta_year": total_akta_year,
            "total_nilai_pengalihan": total_nilai_year,
            "total_setoran": total_setoran_year,
            "jenis_breakdown": jenis_by_ppat.get(p.id, []),
            "months": months,
        })
    return out


@router.get("/dashboard/compliance")
def dashboard_compliance(
    year: int = Query(2026),
    section_id: str | None = Query(None),
    ppat_ids: str | None = Query(None),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    return _compute_compliance_rows(db, user, year, section_id, ppat_ids)


@router.get("/dashboard/compliance/export")
def export_compliance_excel(
    year: int = Query(2026),
    section_id: str | None = Query(None),
    ppat_ids: str | None = Query(None),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    rows = _compute_compliance_rows(db, user, year, section_id, ppat_ids)
    show_section = user.role == "PKD"

    # Collect jenis columns ordered by total count descending (fallback to core 4 if empty)
    jenis_totals: dict[str, int] = {}
    for r in rows:
        for j in r["jenis_breakdown"]:
            jenis_totals[j["code"]] = jenis_totals.get(j["code"], 0) + int(j["count"])
    jenis_codes = [k for k, _ in sorted(jenis_totals.items(), key=lambda kv: (-kv[1], kv[0]))]
    if not jenis_codes:
        jenis_codes = ["PENJUALAN", "APHT", "HIBAH", "WARIS"]

    # Style palette matching SIPPAT 734 theme
    navy_fill = PatternFill("solid", fgColor="061F49")
    blue_fill = PatternFill("solid", fgColor="1157B0")
    sub_fill = PatternFill("solid", fgColor="F1F5F9")
    zebra_fill = PatternFill("solid", fgColor="F8FAFC")
    white_fill = PatternFill("solid", fgColor="FFFFFF")
    pos_fill = PatternFill("solid", fgColor="DCFCE7")
    miss_fill = PatternFill("solid", fgColor="F1F5F9")
    total_fill = PatternFill("solid", fgColor="E0ECFF")

    thin = Side(style="thin", color="CBD5E1")
    med_navy = Side(style="medium", color="061F49")
    border_cell = Border(left=thin, right=thin, top=thin, bottom=thin)
    border_total = Border(left=thin, right=thin, top=med_navy, bottom=med_navy)

    font_title = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    font_sub = Font(name="Calibri", size=10, italic=True, color="334155")
    font_hdr = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    font_body = Font(name="Calibri", size=10, color="0F172A")
    font_bold = Font(name="Calibri", size=10, bold=True, color="0F172A")
    font_pos = Font(name="Calibri", size=10, bold=True, color="166534")
    font_miss = Font(name="Calibri", size=10, color="94A3B8")
    font_total = Font(name="Calibri", size=10, bold=True, color="061F49")

    align_c = Alignment(horizontal="center", vertical="center", wrap_text=True)
    align_l = Alignment(horizontal="left", vertical="center", wrap_text=True)
    align_r = Alignment(horizontal="right", vertical="center")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"Kepatuhan {year}"
    ws.views.sheetView[0].showGridLines = False

    # Dynamic column layout
    meta_cols = ["No", "NIK Notaris", "Nama PPAT / Notaris"]
    if show_section:
        meta_cols.append("Seksi Pengawasan")
    meta_cols.extend(["AR", "Kabupaten"])
    n_meta = len(meta_cols)
    month_start = n_meta + 1
    month_end = month_start + 11
    col_bulan_lapor = month_end + 1
    col_total_akta = month_end + 2
    col_nilai = month_end + 3
    col_setoran = month_end + 4
    jenis_start = col_setoran + 1
    jenis_end = jenis_start + len(jenis_codes) - 1
    last_col = jenis_end
    last_letter = get_column_letter(last_col)

    # Banner & subtitle
    scope_desc = (
        "Seluruh Seksi Pengawasan"
        if user.role == "PKD" and not section_id
        else (f"Seksi Filter: {section_id}" if user.role == "PKD" else (rows[0]["section_name"] if rows and rows[0]["section_name"] else "Seksi Pengawasan"))
    )
    ws.merge_cells(f"A1:{last_letter}1")
    c_t = ws["A1"]
    c_t.value = f"KEPATUHAN PELAPORAN PPAT TAHUN {year}"
    c_t.fill = navy_fill
    c_t.font = font_title
    c_t.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 30

    ws.merge_cells(f"A2:{last_letter}2")
    c_s = ws["A2"]
    c_s.value = f"KPP Pratama Batulicin  ·  Lingkup: {scope_desc}  ·  Jumlah PPAT Aktif: {len(rows)}"
    c_s.fill = sub_fill
    c_s.font = font_sub
    c_s.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 20
    ws.row_dimensions[3].height = 8

    # Grouped headers (rows 4 & 5)
    for i, label in enumerate(meta_cols, start=1):
        ws.merge_cells(start_row=4, start_column=i, end_row=5, end_column=i)
        cell = ws.cell(row=4, column=i, value=label)
        cell.fill = navy_fill
        cell.font = font_hdr
        cell.alignment = align_c
        ws.cell(row=4, column=i).border = border_cell
        ws.cell(row=5, column=i).border = border_cell

    ws.merge_cells(start_row=4, start_column=month_start, end_row=4, end_column=month_end)
    m_hdr = ws.cell(row=4, column=month_start, value=f"Bulan Pelaporan ({year})")
    m_hdr.fill = blue_fill
    m_hdr.font = font_hdr
    m_hdr.alignment = align_c
    for col in range(month_start, month_end + 1):
        ws.cell(row=4, column=col).border = border_cell
        sub_c = ws.cell(row=5, column=col, value=MONTH_SHORT_ID[col - month_start])
        sub_c.fill = navy_fill
        sub_c.font = font_hdr
        sub_c.alignment = align_c
        sub_c.border = border_cell

    for col, label in (
        (col_bulan_lapor, "Bulan\nLapor"),
        (col_total_akta, "Total\nAkta"),
        (col_nilai, "Nilai\nPengalihan (Rp)"),
        (col_setoran, "Setoran\nNTPN (Rp)"),
    ):
        ws.merge_cells(start_row=4, start_column=col, end_row=5, end_column=col)
        c = ws.cell(row=4, column=col, value=label)
        c.fill = navy_fill
        c.font = font_hdr
        c.alignment = align_c
        ws.cell(row=4, column=col).border = border_cell
        ws.cell(row=5, column=col).border = border_cell

    ws.merge_cells(start_row=4, start_column=jenis_start, end_row=4, end_column=jenis_end)
    j_hdr = ws.cell(row=4, column=jenis_start, value="Rincian Jenis Transaksi (Jumlah Akta)")
    j_hdr.fill = blue_fill
    j_hdr.font = font_hdr
    j_hdr.alignment = align_c
    for idx_j, code in enumerate(jenis_codes):
        col = jenis_start + idx_j
        ws.cell(row=4, column=col).border = border_cell
        sub_j = ws.cell(row=5, column=col, value=JENIS_TRANSAKSI_LABELS.get(code, code))
        sub_j.fill = navy_fill
        sub_j.font = font_hdr
        sub_j.alignment = align_c
        sub_j.border = border_cell

    ws.row_dimensions[4].height = 24
    ws.row_dimensions[5].height = 26

    # Data rows
    start_data_row = 6
    for idx, r in enumerate(rows):
        row_num = start_data_row + idx
        fill_row = zebra_fill if idx % 2 == 1 else white_fill
        meta_vals: list[Any] = [idx + 1, str(r["nik_notaris"]), r["nama_notaris"]]
        if show_section:
            meta_vals.append(r["section_name"] or "Belum ditugaskan")
        meta_vals.extend([r["ar_name"] or "—", r["kabupaten"] or "—"])

        for col, val in enumerate(meta_vals, start=1):
            c = ws.cell(row=row_num, column=col, value=val)
            c.fill = fill_row
            c.font = font_bold if col == 3 else font_body
            c.border = border_cell
            if col == 1:
                c.alignment = align_c
            elif col == 2:
                c.alignment = align_c
                c.number_format = "@"
            else:
                c.alignment = align_l

        by_month = {m["month"]: m for m in r["months"]}
        for m_no in range(1, 13):
            col = month_start + m_no - 1
            m_info = by_month.get(m_no)
            if m_info and m_info["status"] == "REPORTED":
                c = ws.cell(row=row_num, column=col, value=int(m_info["akta_count"] or 0))
                c.fill = pos_fill
                c.font = font_pos
                c.number_format = "#,##0"
            else:
                c = ws.cell(row=row_num, column=col, value="—")
                c.fill = miss_fill
                c.font = font_miss
            c.alignment = align_c
            c.border = border_cell

        cb = ws.cell(row=row_num, column=col_bulan_lapor, value=f"{r['reported_months']}/12")
        cb.fill = fill_row
        cb.font = font_bold
        cb.alignment = align_c
        cb.border = border_cell

        ct = ws.cell(row=row_num, column=col_total_akta, value=int(r["total_akta_year"] or 0))
        ct.fill = fill_row
        ct.font = font_bold
        ct.alignment = align_r
        ct.number_format = "#,##0"
        ct.border = border_cell

        cn = ws.cell(row=row_num, column=col_nilai, value=float(r.get("total_nilai_pengalihan") or 0))
        cn.fill = fill_row
        cn.font = font_bold
        cn.alignment = align_r
        cn.number_format = "#,##0"
        cn.border = border_cell

        cs = ws.cell(row=row_num, column=col_setoran, value=float(r.get("total_setoran") or 0))
        cs.fill = fill_row
        cs.font = font_bold
        cs.alignment = align_r
        cs.number_format = "#,##0"
        cs.border = border_cell

        j_map = {j["code"]: int(j["count"]) for j in r["jenis_breakdown"]}
        for idx_j, code in enumerate(jenis_codes):
            col = jenis_start + idx_j
            cnt = j_map.get(code, 0)
            cj = ws.cell(row=row_num, column=col, value=cnt if cnt > 0 else "—")
            cj.fill = fill_row
            cj.font = font_body if cnt > 0 else font_miss
            cj.alignment = align_c
            if cnt > 0:
                cj.number_format = "#,##0"
            cj.border = border_cell

        ws.row_dimensions[row_num].height = 22

    # Total row with SUM formulas
    tot_row = start_data_row + len(rows)
    ws.merge_cells(start_row=tot_row, start_column=1, end_row=tot_row, end_column=n_meta)
    lbl = ws.cell(row=tot_row, column=1, value="TOTAL KESELURUHAN")
    lbl.fill = total_fill
    lbl.font = font_total
    lbl.alignment = Alignment(horizontal="right", vertical="center")
    for col in range(1, n_meta + 1):
        ws.cell(row=tot_row, column=col).border = border_total
        ws.cell(row=tot_row, column=col).fill = total_fill

    if rows:
        end_data_row = tot_row - 1
        right_tot_cols = {col_total_akta, col_nilai, col_setoran}
        for col in [*range(month_start, month_end + 1), col_total_akta, col_nilai, col_setoran, *range(jenis_start, jenis_end + 1)]:
            ltr = get_column_letter(col)
            c = ws.cell(row=tot_row, column=col, value=f"=SUM({ltr}{start_data_row}:{ltr}{end_data_row})")
            c.fill = total_fill
            c.font = font_total
            c.alignment = align_r if col in right_tot_cols else align_c
            c.number_format = "#,##0"
            c.border = border_total
    cb_tot = ws.cell(row=tot_row, column=col_bulan_lapor, value=f"{sum(r['reported_months'] for r in rows)}/{len(rows) * 12}")
    cb_tot.fill = total_fill
    cb_tot.font = font_total
    cb_tot.alignment = align_c
    cb_tot.border = border_total
    ws.row_dimensions[tot_row].height = 24

    # Column widths
    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 19
    ws.column_dimensions["C"].width = 30
    cur_c = 4
    if show_section:
        ws.column_dimensions[get_column_letter(cur_c)].width = 20
        cur_c += 1
    ws.column_dimensions[get_column_letter(cur_c)].width = 22
    ws.column_dimensions[get_column_letter(cur_c + 1)].width = 18
    for col in range(month_start, month_end + 1):
        ws.column_dimensions[get_column_letter(col)].width = 6.5
    ws.column_dimensions[get_column_letter(col_bulan_lapor)].width = 10
    ws.column_dimensions[get_column_letter(col_total_akta)].width = 10
    ws.column_dimensions[get_column_letter(col_nilai)].width = 19
    ws.column_dimensions[get_column_letter(col_setoran)].width = 19
    for idx_j, code in enumerate(jenis_codes):
        col = jenis_start + idx_j
        lbl_len = len(JENIS_TRANSAKSI_LABELS.get(code, code))
        ws.column_dimensions[get_column_letter(col)].width = max(11, min(lbl_len + 3, 18))

    ws.freeze_panes = "D6"
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = "4:5"
    ws.page_margins.left = 0.25
    ws.page_margins.right = 0.25
    ws.page_margins.top = 0.4
    ws.page_margins.bottom = 0.4

    # Sheet 2: Rincian Jenis per PPAT
    ws2 = wb.create_sheet(title="Rincian Jenis")
    ws2.views.sheetView[0].showGridLines = False
    d_headers = ["No", "NIK Notaris", "Nama PPAT / Notaris"]
    if show_section:
        d_headers.append("Seksi Pengawasan")
    d_headers.extend(["AR", "Kabupaten", "Jenis Transaksi", "Jumlah Akta", "Porsi (%)", "Nilai Pengalihan (Rp)", "Setoran NTPN (Rp)"])
    d_last = get_column_letter(len(d_headers))

    ws2.merge_cells(f"A1:{d_last}1")
    t2 = ws2["A1"]
    t2.value = f"RINCIAN JENIS TRANSAKSI PER PPAT TAHUN {year}"
    t2.fill = navy_fill
    t2.font = font_title
    t2.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws2.row_dimensions[1].height = 28

    ws2.merge_cells(f"A2:{d_last}2")
    s2 = ws2["A2"]
    s2.value = f"KPP Pratama Batulicin  ·  Lingkup: {scope_desc}"
    s2.fill = sub_fill
    s2.font = font_sub
    s2.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws2.row_dimensions[2].height = 19
    ws2.row_dimensions[3].height = 8

    for i, h in enumerate(d_headers, start=1):
        ch = ws2.cell(row=4, column=i, value=h)
        ch.fill = navy_fill
        ch.font = font_hdr
        ch.alignment = align_c
        ch.border = border_cell
    ws2.row_dimensions[4].height = 24

    r2 = 5
    seq = 1
    for p_idx, r in enumerate(rows):
        total_p = int(r["total_akta_year"] or 0) or 1
        bg = zebra_fill if p_idx % 2 == 1 else white_fill
        items = r["jenis_breakdown"] or [{"label": "Belum ada transaksi", "count": 0, "nilai_pengalihan": 0.0, "total_setoran": 0.0}]
        for j in items:
            vals: list[Any] = [seq, str(r["nik_notaris"]), r["nama_notaris"]]
            if show_section:
                vals.append(r["section_name"] or "Belum ditugaskan")
            cnt = int(j["count"] or 0)
            nilai_j = float(j.get("nilai_pengalihan") or 0)
            setoran_j = float(j.get("total_setoran") or 0)
            vals.extend([
                r["ar_name"] or "—",
                r["kabupaten"] or "—",
                j["label"],
                cnt,
                cnt / total_p if cnt > 0 else 0.0,
                nilai_j,
                setoran_j,
            ])
            n_dcols = len(d_headers)
            for c_i, v in enumerate(vals, start=1):
                cell = ws2.cell(row=r2, column=c_i, value=v)
                cell.fill = bg
                cell.font = font_body if cnt > 0 else font_miss
                cell.border = border_cell
                if c_i in (1, 2):
                    cell.alignment = align_c
                    if c_i == 2:
                        cell.number_format = "@"
                elif c_i in (n_dcols - 3, n_dcols - 1, n_dcols):
                    cell.alignment = align_r
                    cell.number_format = "#,##0"
                elif c_i == n_dcols - 2:
                    cell.alignment = align_r
                    cell.number_format = "0.00%"
                else:
                    cell.alignment = align_l
            ws2.row_dimensions[r2].height = 20
            r2 += 1
            seq += 1

    d_widths = [5, 19, 30] + ([20] if show_section else []) + [22, 18, 22, 12, 12, 19, 19]
    for i, w in enumerate(d_widths, start=1):
        ws2.column_dimensions[get_column_letter(i)].width = w
    ws2.freeze_panes = "A5"
    ws2.page_setup.orientation = ws2.ORIENTATION_LANDSCAPE
    ws2.page_setup.paperSize = ws2.PAPERSIZE_A4
    ws2.sheet_properties.pageSetUpPr.fitToPage = True
    ws2.page_setup.fitToWidth = 1
    ws2.page_setup.fitToHeight = 0
    ws2.print_title_rows = "4:4"

    buf = io.BytesIO()
    wb.save(buf)
    filename = f"Kepatuhan_Pelaporan_PPAT_{year}.xlsx"
    return StreamingResponse(
        io.BytesIO(buf.getvalue()),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            "X-Export-Count": str(len(rows)),
            "Access-Control-Expose-Headers": "Content-Disposition, X-Export-Count",
        },
    )


@router.get("/transactions")
def list_transactions(
    year: int = Query(2026),
    month: int | None = Query(None),
    months: str | None = Query(None),
    section_id: str | None = Query(None),
    ppat_id: int | None = Query(None),
    ppat_ids: str | None = Query(None),
    jenis_transaksi_code: str | None = Query(None),
    jenis_codes: str | None = Query(None),
    objek_kec: str | None = Query(None),
    objek_kecs: str | None = Query(None),
    objek_desa_kel: str | None = Query(None),
    objek_desa_kels: str | None = Query(None),
    ar_ids: str | None = Query(None),
    anomaly_type: str | None = Query(None),
    anomaly_types: str | None = Query(None),
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    min_nilai: float | None = Query(None),
    max_nilai: float | None = Query(None),
    search: str | None = Query(None),
    sort_by: str = Query("tgl_akta"),
    sort_dir: str = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=5000),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    agg_stmt = _build_active_tx_filter_stmt(
        select(
            func.count(PPATTransaction.id),
            func.coalesce(func.sum(PPATTransaction.nilai_pengalihan), 0),
            func.coalesce(func.sum(PPATTransaction.total_njop), 0),
            func.coalesce(func.sum(PPATTransaction.jumlah_setoran), 0),
        ).join(PPATMaster, PPATTransaction.ppat_id == PPATMaster.id),
        db,
        user,
        year,
        month,
        section_id,
        ppat_id,
        jenis_transaksi_code,
        objek_kec,
        anomaly_type,
        search,
        months=months,
        ppat_ids=ppat_ids,
        jenis_codes=jenis_codes,
        objek_kecs=objek_kecs,
        objek_desa_kel=objek_desa_kel,
        objek_desa_kels=objek_desa_kels,
        ar_ids=ar_ids,
        anomaly_types=anomaly_types,
        date_from=date_from,
        date_to=date_to,
        min_nilai=min_nilai,
        max_nilai=max_nilai,
    )
    total_cnt, sum_nilai, sum_njop, sum_setoran = db.execute(agg_stmt).one()

    start = (page - 1) * page_size
    items_stmt = _build_active_tx_filter_stmt(
        select(PPATTransaction)
        .join(PPATMaster, PPATTransaction.ppat_id == PPATMaster.id)
        .options(joinedload(PPATTransaction.ppat).joinedload(PPATMaster.assigned_section)),
        db,
        user,
        year,
        month,
        section_id,
        ppat_id,
        jenis_transaksi_code,
        objek_kec,
        anomaly_type,
        search,
        months=months,
        ppat_ids=ppat_ids,
        jenis_codes=jenis_codes,
        objek_kecs=objek_kecs,
        objek_desa_kel=objek_desa_kel,
        objek_desa_kels=objek_desa_kels,
        ar_ids=ar_ids,
        anomaly_types=anomaly_types,
        date_from=date_from,
        date_to=date_to,
        min_nilai=min_nilai,
        max_nilai=max_nilai,
    )
    items_stmt = _apply_tx_sort(items_stmt, sort_by, sort_dir).offset(start).limit(page_size)
    page_items = list(db.scalars(items_stmt).all())
    return {
        "items": [serialize_transaction(r) for r in page_items],
        "total": int(total_cnt or 0),
        "page": page,
        "page_size": page_size,
        "sum_nilai_pengalihan": float(sum_nilai or 0),
        "sum_total_njop": float(sum_njop or 0),
        "sum_setoran": float(sum_setoran or 0),
    }


@router.patch("/transactions/{tx_id}")
def update_transaction(
    tx_id: int,
    payload: TransactionUpdateRequest,
    request: Request,
    user: User = Depends(require_roles("PKD")),
    db: Session = Depends(get_db),
):
    tx = db.scalar(
        select(PPATTransaction)
        .options(joinedload(PPATTransaction.ppat).joinedload(PPATMaster.assigned_section))
        .where(PPATTransaction.id == tx_id)
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaksi akta tidak ditemukan.")

    fields = payload.model_fields_set
    nullable_fields = {
        "penjual_npwp_nik", "pembeli_npwp_nik", "jenis_nomor_hak",
        "objek_alamat", "objek_desa_kel", "objek_kec", "nop",
        "ntpn", "tgl_penyetoran", "keterangan",
    }
    for attr in (
        "no_akta", "tgl_akta", "penjual_nama", "penjual_npwp_nik",
        "pembeli_nama", "pembeli_npwp_nik", "jenis_nomor_hak",
        "objek_alamat", "objek_desa_kel", "objek_kec",
        "luas_tanah_m2", "luas_bangunan_m2", "nop",
        "njop_tanah", "njop_bangunan", "nilai_pengalihan",
        "ntpn", "tgl_penyetoran", "jumlah_setoran", "keterangan",
    ):
        if attr in fields:
            val = getattr(payload, attr)
            if attr in ("penjual_npwp_nik", "pembeli_npwp_nik"):
                val = clean_tax_id(val) if val else None
            elif isinstance(val, str):
                val = val.strip() or None
            if val is not None or attr in nullable_fields:
                setattr(tx, attr, val)

    if "jenis_transaksi_code" in fields and payload.jenis_transaksi_code:
        code = payload.jenis_transaksi_code.strip().upper()
        tx.jenis_transaksi_code = code
        tx.jenis_transaksi = (payload.jenis_transaksi or "").strip() or JENIS_TRANSAKSI_LABELS.get(code, code)
    elif "jenis_transaksi" in fields and payload.jenis_transaksi:
        tx.jenis_transaksi = payload.jenis_transaksi.strip()

    tpl = db.scalar(select(MappingTemplate).where(MappingTemplate.is_default.is_(True)))
    pph_rate = float(tpl.pph_rate_pct) if tpl else 2.5
    pph_tol = float(tpl.pph_tolerance_pct) if tpl else 0.05
    exempt_set = {c.upper() for c in (tpl.ntpn_exempt_codes_json if tpl else ["APHT", "WARIS"])}

    tx.total_njop = float(tx.njop_tanah or 0) + float(tx.njop_bangunan or 0)
    nilai = float(tx.nilai_pengalihan or 0)
    setoran = float(tx.jumlah_setoran or 0)
    tx.tax_ratio_pct = round((setoran / nilai) * 100, 4) if (nilai > 0 and setoran > 0) else None
    is_exempt = tx.jenis_transaksi_code.upper() in exempt_set
    tx.flag_below_njop = tx.total_njop > 0 and nilai < tx.total_njop
    tx.flag_missing_ntpn = (not tx.ntpn) and (not is_exempt)
    tx.flag_tax_rate_mismatch = (tx.tax_ratio_pct is not None) and (abs(tx.tax_ratio_pct - pph_rate) > pph_tol)
    tx.flag_out_of_period = False
    if tx.tgl_akta and len(tx.tgl_akta) >= 7:
        try:
            y_akta, m_akta = int(tx.tgl_akta[:4]), int(tx.tgl_akta[5:7])
            tx.flag_out_of_period = (y_akta != tx.period_year) or (m_akta != tx.period_month)
        except ValueError:
            pass
    tx.has_anomaly = bool(tx.flag_below_njop or tx.flag_missing_ntpn or tx.flag_tax_rate_mismatch or tx.flag_out_of_period)

    db.flush()
    batch = db.get(ReportBatch, tx.batch_id)
    if batch:
        b_rows = list(db.scalars(select(PPATTransaction).where(PPATTransaction.batch_id == batch.id)).all())
        batch.anomaly_below_njop = sum(1 for r in b_rows if r.flag_below_njop)
        batch.anomaly_missing_ntpn = sum(1 for r in b_rows if r.flag_missing_ntpn)
        batch.anomaly_tax_mismatch = sum(1 for r in b_rows if r.flag_tax_rate_mismatch)
        batch.anomaly_out_of_period = sum(1 for r in b_rows if r.flag_out_of_period)
        batch.warning_count = (
            batch.anomaly_below_njop + batch.anomaly_missing_ntpn + batch.anomaly_tax_mismatch + batch.anomaly_out_of_period
        )
        batch.total_nilai_pengalihan = sum(float(r.nilai_pengalihan or 0) for r in b_rows)
        batch.total_njop = sum(float(r.total_njop or 0) for r in b_rows)
        batch.total_setoran = sum(float(r.jumlah_setoran or 0) for r in b_rows)

    record_audit(db, user, "TRANSACTION_EDIT", "PPAT_TRANSACTION", str(tx.id), f"Edit transaksi akta {tx.no_akta} (PPAT {tx.ppat.nama_notaris})", get_client_ip(request))
    db.commit()
    loaded = db.scalar(
        select(PPATTransaction)
        .options(joinedload(PPATTransaction.ppat).joinedload(PPATMaster.assigned_section))
        .where(PPATTransaction.id == tx.id)
    )
    assert loaded is not None
    return serialize_transaction(loaded)


@router.get("/transactions/export")
def export_transactions(
    request: Request,
    format: str = Query("xlsx", pattern="^(xlsx|csv)$"),
    year: int = Query(2026),
    month: int | None = Query(None),
    months: str | None = Query(None),
    section_id: str | None = Query(None),
    ppat_id: int | None = Query(None),
    ppat_ids: str | None = Query(None),
    jenis_transaksi_code: str | None = Query(None),
    jenis_codes: str | None = Query(None),
    objek_kec: str | None = Query(None),
    objek_kecs: str | None = Query(None),
    objek_desa_kel: str | None = Query(None),
    objek_desa_kels: str | None = Query(None),
    ar_ids: str | None = Query(None),
    anomaly_type: str | None = Query(None),
    anomaly_types: str | None = Query(None),
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    min_nilai: float | None = Query(None),
    max_nilai: float | None = Query(None),
    tx_ids: str | None = Query(None),
    search: str | None = Query(None),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    rows = _query_active_txs(
        db, user, year, month, section_id, ppat_id, jenis_transaksi_code, objek_kec, anomaly_type, search,
        months=months, ppat_ids=ppat_ids, jenis_codes=jenis_codes, objek_kecs=objek_kecs,
        objek_desa_kel=objek_desa_kel, objek_desa_kels=objek_desa_kels, ar_ids=ar_ids,
        anomaly_types=anomaly_types, date_from=date_from, date_to=date_to,
        min_nilai=min_nilai, max_nilai=max_nilai, tx_ids=tx_ids,
    )
    eff_months = sorted(set(_parse_int_csv(months, "months")))
    if not eff_months and month is not None:
        eff_months = [month]
    eff_ppat_filter = _parse_int_csv(ppat_ids, "ppat_ids")
    if not eff_ppat_filter and ppat_id is not None:
        eff_ppat_filter = [ppat_id]

    eff_sec_scope = _resolve_section_scope(user, section_id)
    non_null_secs = [sid for sid in eff_sec_scope if sid is not None]
    if len(eff_ppat_filter) == 1:
        sole_ppat = db.get(PPATMaster, eff_ppat_filter[0])
        base_scope = sole_ppat.nama_notaris if sole_ppat else f"PPAT_{eff_ppat_filter[0]}"
    elif user.role == "PENGAWASAN" and user.section:
        base_scope = user.section.name
    elif len(non_null_secs) == 1 and None not in eff_sec_scope:
        sec_obj = db.get(Section, non_null_secs[0])
        base_scope = sec_obj.name if sec_obj else f"Seksi_{non_null_secs[0]}"
    else:
        base_scope = "KPP734_Global"
    import re as _re
    scope_slug = _re.sub(r"[^A-Za-z0-9]+", "_", base_scope).strip("_")[:36] or "KPP734"

    # Compute BULAN LAPORAN label & filename period slug (e.g. Jan–Feb when months=1,2)
    label_months = list(eff_months)
    if not label_months and tx_ids:
        row_months = sorted({r.period_month for r in rows if r.period_month})
        if 0 < len(row_months) < 12:
            label_months = row_months

    if len(label_months) == 1:
        excel_period_label = month_label(label_months[0])
        period_slug = f"{year}_{label_months[0]:02d}"
    elif len(label_months) > 1 and len(label_months) < 12:
        contiguous = label_months == list(range(label_months[0], label_months[-1] + 1))
        if contiguous:
            excel_period_label = f"{MONTH_SHORT_ID[label_months[0] - 1]}–{MONTH_SHORT_ID[label_months[-1] - 1]}"
            period_slug = f"{year}_{MONTH_SHORT_ID[label_months[0] - 1]}-{MONTH_SHORT_ID[label_months[-1] - 1]}"
        else:
            excel_period_label = ", ".join(MONTH_SHORT_ID[m - 1] for m in label_months)
            period_slug = f"{year}_{'_'.join(f'{m:02d}' for m in label_months)}"
    else:
        excel_period_label = "Semua Bulan"
        period_slug = str(year)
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
            "jenis_nomor_hak": r.jenis_nomor_hak or "",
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
            "JENIS DAN NOMOR HAK",
            "ALAMAT TANAH/BANGUNAN", "DESA/KEL TANAH BANGUNAN", "KEC TANAH BANGUNAN",
            "LUAS TANAH", "LUAS BANGUNAN", "NOP", "NJOP TANAH", "NJOP BANGUNAN",
            "NILAI PENGALIHAN", "NTPN", "TGL PENYETORAN", "JUMLAH", "KET",
        ]
        def _csv_id(val: str) -> str:
            return f"'{val}" if val and not val.startswith("'") else val

        buf = io.StringIO()
        buf.write("\ufeff")
        writer = csv.writer(buf)
        writer.writerow(csv_headers)
        for d in dict_rows:
            writer.writerow([
                d["row_no"],
                sanitize_spreadsheet_text(d["no_akta"]),
                sanitize_spreadsheet_text(d["tgl_akta"]),
                sanitize_spreadsheet_text(d["jenis_transaksi"]),
                sanitize_spreadsheet_text(d["penjual_nama"]),
                _csv_id(sanitize_spreadsheet_text(d["penjual_npwp_nik"])),
                sanitize_spreadsheet_text(d["penjual_alamat"]),
                sanitize_spreadsheet_text(d["penjual_desa_kel"]),
                sanitize_spreadsheet_text(d["penjual_kec"]),
                sanitize_spreadsheet_text(d["pembeli_nama"]),
                _csv_id(sanitize_spreadsheet_text(d["pembeli_npwp_nik"])),
                sanitize_spreadsheet_text(d["pembeli_alamat"]),
                sanitize_spreadsheet_text(d["pembeli_desa_kel"]),
                sanitize_spreadsheet_text(d["pembeli_kec"]),
                sanitize_spreadsheet_text(d["jenis_nomor_hak"]),
                sanitize_spreadsheet_text(d["objek_alamat"]),
                sanitize_spreadsheet_text(d["objek_desa_kel"]),
                sanitize_spreadsheet_text(d["objek_kec"]),
                d["luas_tanah_m2"],
                d["luas_bangunan_m2"],
                _csv_id(sanitize_spreadsheet_text(d["nop"])),
                d["njop_tanah"],
                d["njop_bangunan"],
                d["nilai_pengalihan"],
                _csv_id(sanitize_spreadsheet_text(d["ntpn"])),
                sanitize_spreadsheet_text(d["tgl_penyetoran"]),
                d["jumlah_setoran"],
                sanitize_spreadsheet_text(d["keterangan"]),
            ])
        return StreamingResponse(
            iter([buf.getvalue().encode("utf-8")]),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
                "X-Export-Count": str(len(rows)),
                "Access-Control-Expose-Headers": "Content-Disposition, X-Export-Count",
            },
        )

    grouped_rows: dict[int, list[dict[str, Any]]] = {}
    ppat_meta: dict[int, PPATMaster] = {}
    for r, d in zip(rows, dict_rows):
        ppat_meta[r.ppat_id] = r.ppat
        grouped_rows.setdefault(r.ppat_id, []).append(d)

    sheets: list[dict[str, Any]] = []
    for pid in sorted(grouped_rows.keys()):
        ppat = ppat_meta[pid]
        sheets.append(
            {
                "nama_notaris": ppat.nama_notaris if ppat else f"PPAT {pid}",
                "nik_notaris": ppat.nik_notaris if ppat else "-",
                "rows": grouped_rows[pid],
            }
        )

    if not sheets and eff_ppat_filter:
        picked = db.get(PPATMaster, eff_ppat_filter[0])
        if picked:
            sheets.append(
                {
                    "nama_notaris": picked.nama_notaris,
                    "nik_notaris": picked.nik_notaris,
                    "rows": [],
                }
            )

    xlsx_bytes = build_ppat_sheets_excel_bytes(
        sheets=sheets,
        period_month=label_months[0] if len(label_months) == 1 else month,
        period_year=year,
        period_label=excel_period_label,
    )
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            "X-Export-Count": str(len(rows)),
            "Access-Control-Expose-Headers": "Content-Disposition, X-Export-Count",
        },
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
    if not batch.stored_path:
        raise HTTPException(status_code=404, detail="Belum ada berkas Excel untuk arsip ini.")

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
