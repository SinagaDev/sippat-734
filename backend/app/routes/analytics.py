import csv
import io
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
    month_label,
    sanitize_spreadsheet_text,
)
from ..models import PPATMaster, PPATTransaction, ReportBatch, Section, User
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

    stmt = _filter_sections(stmt, eff_scope)

    eff_ppat_ids = _parse_int_csv(ppat_ids, "ppat_ids")
    if not eff_ppat_ids and ppat_id is not None:
        eff_ppat_ids = [ppat_id]
    if eff_ppat_ids:
        if user.role == "PENGAWASAN":
            found = list(db.scalars(select(PPATMaster).where(PPATMaster.id.in_(eff_ppat_ids))).all())
            if len(found) != len(set(eff_ppat_ids)) or any(p.assigned_section_id != user.section_id for p in found):
                raise HTTPException(status_code=403, detail="PPAT di luar naungan Seksi Pengawasan Anda.")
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
                PPATTransaction.objek_kec.ilike(pat),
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
    jenis_transaksi_code: str | None = Query(None),
    objek_kec: str | None = Query(None),
    user: User = Depends(require_roles("PENGAWASAN", "PKD")),
    db: Session = Depends(get_db),
):
    eff_scope = _resolve_section_scope(user, section_id)
    eff_months = _parse_int_csv(months, "months")
    if not eff_months and month is not None:
        eff_months = [month]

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
    if ppat_id is not None:
        ppat_stmt = ppat_stmt.where(PPATMaster.id == ppat_id)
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
    jenis_transaksi_code: str | None = Query(None),
    objek_kec: str | None = Query(None),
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
    jenis_transaksi_code: str | None = Query(None),
    objek_kec: str | None = Query(None),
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

    return {
        "byJenis": by_jenis,
        "byKecamatan": by_kec,
        "byPpat": by_ppat,
        "bySection": by_section,
        "distinctKecamatan": distinct_kec,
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
    months: str | None = Query(None),
    section_id: str | None = Query(None),
    ppat_id: int | None = Query(None),
    ppat_ids: str | None = Query(None),
    jenis_transaksi_code: str | None = Query(None),
    jenis_codes: str | None = Query(None),
    objek_kec: str | None = Query(None),
    objek_kecs: str | None = Query(None),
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
        anomaly_types=anomaly_types, date_from=date_from, date_to=date_to,
        min_nilai=min_nilai, max_nilai=max_nilai, tx_ids=tx_ids,
    )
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

    if not sheets and ppat_id is not None:
        picked = db.get(PPATMaster, ppat_id)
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
        period_month=month,
        period_year=year,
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
