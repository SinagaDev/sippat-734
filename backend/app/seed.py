"""Idempotent initial seed for KPP Pratama Batulicin (734)."""

from datetime import datetime, timezone
import logging
import re
import secrets
import uuid

from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import BACKEND_ROOT, settings
from .excel_engine import (
    CANONICAL_FIELDS,
    DEFAULT_ALIASES,
    JENIS_TRANSAKSI_LABELS,
    build_raw_excel_bytes,
    compute_sha256,
)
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
from .security import hash_password

PENJUAL_POOL = [
    "H. Abdul Gani", "Hj. Norhalimah", "Syamsul Bahri", "Muhammad Ridwan",
    "PT Borneo Makmur Sejahtera", "Rusdiansyah", "Siti Aisyah", "M. Khairul Anwar",
    "Ahmad Zaini", "CV Tanah Bumbu Persada", "Darham Syahbana", "Hj. Mariatul Qibtiyah",
    "Supriyadi", "H. Zainuddin Noor",
]

PEMBELI_POOL = [
    "Arif Rahman Hakim", "Nurul Hidayah", "PT Kalimantan Prima Energi",
    "Bank Kalsel Cabang Batulicin", "PT Bank Rakyat Indonesia (Persero) Tbk",
    "Dedi Kurniawan", "Hj. Rahmiati", "M. Yusuf Effendi", "Wahyu Prasetyo",
    "Sri Wahyuni", "H. Kamaruddin", "Fitriani Hasanah",
]

LOCATIONS_BY_CODE = {
    "PENGAWASAN_1": [
        {"kec": "Simpang Empat", "desa": "Bersujud", "jalan": "Jl. Transmigrasi Plajau", "nop_prefix": "63.10.051.003"},
        {"kec": "Simpang Empat", "desa": "Tungkaran Pangeran", "jalan": "Jl. Kodeco Km 4", "nop_prefix": "63.10.051.005"},
        {"kec": "Batulicin", "desa": "Batulicin", "jalan": "Jl. Raya Batulicin", "nop_prefix": "63.10.050.002"},
        {"kec": "Karang Bintang", "desa": "Manunggal", "jalan": "Jl. Poros Karang Bintang", "nop_prefix": "63.10.052.001"},
    ],
    "PENGAWASAN_2": [
        {"kec": "Satui", "desa": "Sungai Danau", "jalan": "Jl. Provinsi Satui", "nop_prefix": "63.10.030.004"},
        {"kec": "Kusan Hilir", "desa": "Pagatan Kota", "jalan": "Jl. Hasanuddin Pagatan", "nop_prefix": "63.10.020.007"},
        {"kec": "Sungai Loban", "desa": "Sari Mulya", "jalan": "Jl. Sebamban Raya", "nop_prefix": "63.10.040.002"},
    ],
    "PENGAWASAN_3": [
        {"kec": "Pulau Laut Utara", "desa": "Sebelimbingan", "jalan": "Jl. Veteran Dirgahayu", "nop_prefix": "63.02.060.004"},
        {"kec": "Pulau Laut Sigam", "desa": "Kotabaru Tengah", "jalan": "Jl. Pangeran Indra Kesuma", "nop_prefix": "63.02.061.002"},
        {"kec": "Kelumpang Hilir", "desa": "Serongga", "jalan": "Jl. Raya Serongga Km 12", "nop_prefix": "63.02.180.001"},
    ],
}


def _standard_mappings() -> list[dict]:
    return [
        {
            "canonical_key": spec["key"],
            "petunjuk_no": spec["petunjuk_no"],
            "label": spec["label"],
            "required": spec["required"],
            "excel_col_index": spec["default_col"],
            "excel_col_letter": get_column_letter(spec["default_col"] + 1),
            "excel_header_raw": spec["label"],
            "confidence": 100,
            "match_mode": "EXACT",
        }
        for spec in CANONICAL_FIELDS
    ]


def ensure_default_template(db: Session, updated_by: int | None = None) -> MappingTemplate:
    tpl = db.scalar(
        select(MappingTemplate).where(MappingTemplate.is_default.is_(True))
    )
    if tpl:
        return tpl
    existing_any = db.scalar(select(MappingTemplate).order_by(MappingTemplate.id.asc()))
    if existing_any:
        existing_any.is_default = True
        db.commit()
        db.refresh(existing_any)
        return existing_any
    tpl = MappingTemplate(
        name="Template Baku PMK 261/PMK.03/2016 (KPP 734)",
        sheet_name="Format",
        header_row_index=5,
        data_start_row=8,
        pph_rate_pct=2.5,
        pph_tolerance_pct=0.05,
        ntpn_exempt_codes_json=["APHT", "WARIS"],
        column_map_json=DEFAULT_ALIASES,
        is_default=True,
        updated_by=updated_by,
    )
    db.add(tpl)
    db.commit()
    db.refresh(tpl)
    return tpl


logger = logging.getLogger(__name__)


def _resolve_initial_password() -> tuple[str, bool]:
    configured = settings.SEED_SAMPLE_PASSWORD.strip()
    is_prod = settings.APP_ENV.strip().lower() == "production"
    if configured and not (is_prod and configured == "batulicin734"):
        return configured, False
    if is_prod:
        return secrets.token_urlsafe(12), True
    return "batulicin734", False


def _save_generated_credentials(entries: list[tuple[str, str, str]]) -> None:
    if not entries:
        return
    cred_dir = BACKEND_ROOT / "data"
    cred_dir.mkdir(parents=True, exist_ok=True)
    cred_file = cred_dir / "initial-credentials.txt"
    ts = datetime.now(timezone.utc).isoformat()
    lines = [
        f"# SIPPAT 734 — Kredensial Awal ({ts})",
        "# PENTING: segera ubah kata sandi melalui menu Seksi & Pegawai PKD, lalu HAPUS file ini.",
    ]
    for username, role, password in entries:
        lines.append(f"{username}\t{role}\t{password}")
    lines.append("")
    mode = "a" if cred_file.exists() else "w"
    with cred_file.open(mode, encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    logger.warning(
        "Kredensial awal acak untuk %d akun baru telah ditulis ke %s — segera ubah password lalu hapus file tersebut.",
        len(entries),
        cred_file,
    )


def ensure_seed_data(db: Session) -> None:
    sections = [
        Section(code="PELAYANAN", name="Seksi Pelayanan", section_type="PELAYANAN"),
        Section(code="PENGAWASAN_1", name="Seksi Pengawasan I", section_type="PENGAWASAN"),
        Section(code="PENGAWASAN_2", name="Seksi Pengawasan II", section_type="PENGAWASAN"),
        Section(code="PENGAWASAN_3", name="Seksi Pengawasan III", section_type="PENGAWASAN"),
        Section(code="PENGAWASAN_4", name="Seksi Pengawasan IV", section_type="PENGAWASAN"),
        Section(code="PKD", name="Seksi Penjaminan Kualitas Data", section_type="PKD"),
        Section(code="PENGAWASAN_5", name="Seksi Pengawasan V", section_type="PENGAWASAN"),
    ]
    existing = db.scalars(select(Section)).all()
    if existing:
        codes = {s.code.upper() for s in existing}
        names = {s.name.strip().casefold() for s in existing}
        for section in sections:
            if section.section_type == "PENGAWASAN" and section.code not in codes and section.name.casefold() not in names:
                db.add(section)
        db.flush()
        sec_by_code = {s.code.upper(): s for s in db.scalars(select(Section)).all()}
        existing_users = list(db.scalars(select(User)).all())
        existing_usernames = {u.username.lower() for u in existing_users}
        generated_creds: list[tuple[str, str, str]] = []
        for uname, fname, nip, sec_code in (
            ("pengawasan4", "Akun Seksi Pengawasan IV", None, "PENGAWASAN_4"),
            ("pengawasan5", "Akun Seksi Pengawasan V", None, "PENGAWASAN_5"),
        ):
            if uname not in existing_usernames and sec_code in sec_by_code:
                raw_pw, is_generated = _resolve_initial_password()
                if is_generated:
                    generated_creds.append((uname, "PENGAWASAN", raw_pw))
                db.add(
                    User(
                        username=uname,
                        full_name=fname,
                        nip=nip,
                        password_hash=hash_password(raw_pw),
                        role="PENGAWASAN",
                        section_id=sec_by_code[sec_code].id,
                    )
                )
        db.commit()
        _save_generated_credentials(generated_creds)
        pkd_existing = next((u.id for u in existing_users if u.role == "PKD"), None)
        ensure_default_template(db, updated_by=pkd_existing)
        return

    db.add_all(sections)
    db.flush()
    sec_by_code = {s.code: s for s in sections}

    user_specs = [
        ("pkd", "Ahmad Rizky Pratama, S.Kom.", "198706032010121001", "PKD", "PKD"),
        ("pelayanan", "Rina Marlina, A.Md.Pjk.", "199405142016122001", "PELAYANAN", "PELAYANAN"),
        ("pengawasan1", "Hendra Saputra, S.E.", "198908212013101002", "PENGAWASAN", "PENGAWASAN_1"),
        ("pengawasan2", "Muhammad Fauzan, S.Pn.", "199103092015021004", "PENGAWASAN", "PENGAWASAN_2"),
        ("pengawasan3", "Dewi Kartikasari, S.Ak.", "199211172015022003", "PENGAWASAN", "PENGAWASAN_3"),
        ("pengawasan4", "Akun Seksi Pengawasan IV", None, "PENGAWASAN", "PENGAWASAN_4"),
        ("pengawasan5", "Akun Seksi Pengawasan V", None, "PENGAWASAN", "PENGAWASAN_5"),
    ]
    users: list[User] = []
    generated_creds = []
    for uname, fname, nip, role, sec_code in user_specs:
        raw_pw, is_generated = _resolve_initial_password()
        if is_generated:
            generated_creds.append((uname, role, raw_pw))
        users.append(
            User(
                username=uname,
                full_name=fname,
                nip=nip,
                password_hash=hash_password(raw_pw),
                role=role,
                section_id=sec_by_code[sec_code].id,
            )
        )
    db.add_all(users)
    db.flush()
    pkd_user, pel_user = users[0], users[1]

    ensure_default_template(db, updated_by=pkd_user.id)

    if not settings.SEED_DEMO_DATA:
        db.commit()
        _save_generated_credentials(generated_creds)
        return
    _save_generated_credentials(generated_creds)

    ar_specs = [
        ("199104122015021001", "Budi Hartono, S.E.", "PENGAWASAN_1"),
        ("199308192016122003", "Sari Puspita, A.Md.Pjk.", "PENGAWASAN_1"),
        ("199007252014021002", "Rizki Ramadhan, S.Ak.", "PENGAWASAN_2"),
        ("199210042015022004", "Dian Anggraini, S.E.", "PENGAWASAN_3"),
    ]
    ars_by_sec: dict[str, list[ARMaster]] = {}
    for ar_nip, ar_nama, sec_code in ar_specs:
        ar = ARMaster(
            nip=ar_nip,
            nama=ar_nama,
            section_id=sec_by_code[sec_code].id,
            is_active=True,
        )
        db.add(ar)
        ars_by_sec.setdefault(sec_code, []).append(ar)
    db.flush()

    ppat_specs = [
        ("6310011204780001", "Hj. Siti Rahmawati, S.H., M.Kn.", "Kab. Tanah Bumbu (Simpang Empat)", "Kab. Tanah Bumbu", "PENGAWASAN_1", False),
        ("6310022508810003", "H. Bambang Suryono, S.H., M.Kn.", "Kab. Tanah Bumbu (Batulicin)", "Kab. Tanah Bumbu", "PENGAWASAN_1", False),
        ("6310011906850002", "Nadia Kusumawardhani, S.H., M.Kn.", "Kab. Tanah Bumbu (Karang Bintang)", "Kab. Tanah Bumbu", "PENGAWASAN_1", False),
        ("6310040811790004", "Irwan Setiawan, S.H., M.Kn.", "Kab. Tanah Bumbu (Satui)", "Kab. Tanah Bumbu", "PENGAWASAN_2", False),
        ("6310031402830001", "Laila Nurjannah, S.H., M.Kn.", "Kab. Tanah Bumbu (Kusan Hilir)", "Kab. Tanah Bumbu", "PENGAWASAN_2", False),
        ("6302062209800002", "Gusti Maulana, S.H., M.Kn.", "Kab. Kotabaru (Pulau Laut Utara)", "Kab. Kotabaru", "PENGAWASAN_3", False),
        ("6302010507840005", "Ratna Sari Dewi, S.H., M.Kn.", "Kab. Kotabaru (Kelumpang Hilir)", "Kab. Kotabaru", "PENGAWASAN_3", False),
        ("6310063001880002", "Fajar Hidayatullah, S.H., M.Kn.", "Belum ditentukan (otomatis dari unggahan)", None, None, True),
    ]

    ppats: list[PPATMaster] = []
    for p_i, (nik, nama, wilayah, kab, sec_code, auto_created) in enumerate(ppat_specs):
        sec_id = sec_by_code[sec_code].id if sec_code else None
        sec_ars = ars_by_sec.get(sec_code or "", [])
        ar_id = sec_ars[p_i % len(sec_ars)].id if sec_ars else None
        p = PPATMaster(
            nik_notaris=nik,
            nama_notaris=nama,
            wilayah_kerja=wilayah,
            kabupaten=kab,
            assigned_section_id=sec_id,
            assigned_ar_id=ar_id,
            status="ASSIGNED" if sec_id else "UNASSIGNED",
            auto_created=auto_created,
            created_by=pel_user.id if auto_created else pkd_user.id,
        )
        db.add(p)
        ppats.append(p)
    db.flush()

    db.add_all(
        [
            PPATAssignmentHistory(
                ppat_id=ppats[0].id,
                from_section_id=None,
                to_section_id=sec_by_code["PENGAWASAN_1"].id,
                assigned_by=pkd_user.id,
                reason="Penetapan wilayah kerja awal KPP Pratama Batulicin 2026",
                assigned_at=datetime(2026, 1, 6, 1, 0, tzinfo=timezone.utc),
            ),
            PPATAssignmentHistory(
                ppat_id=ppats[3].id,
                from_section_id=sec_by_code["PENGAWASAN_1"].id,
                to_section_id=sec_by_code["PENGAWASAN_2"].id,
                assigned_by=pkd_user.id,
                reason="Penyesuaian pembagian wilayah Kecamatan Satui Semester II",
                assigned_at=datetime(2026, 7, 2, 2, 30, tzinfo=timezone.utc),
            ),
        ]
    )

    std_mappings = _standard_mappings()
    raw_dir = settings.raw_upload_path

    def _create_batch(
        ppat: PPATMaster,
        sec_code: str,
        month: int,
        year: int,
        count: int,
        version_no: int,
        is_active: bool,
        replaces_id: int | None,
        seed_offset: int,
    ) -> ReportBatch:
        locs = LOCATIONS_BY_CODE.get(sec_code, LOCATIONS_BY_CODE["PENGAWASAN_1"])
        tx_dicts: list[dict] = []
        for i in range(count):
            idx = seed_offset + i
            loc = locs[idx % len(locs)]
            day = f"{((i * 3 + month) % 26) + 2:02d}"
            mm = f"{month:02d}"

            jenis_code = "PENJUALAN"
            if idx % 5 == 3:
                jenis_code = "APHT"
            elif idx % 11 == 7:
                jenis_code = "HIBAH"
            elif idx % 13 == 9:
                jenis_code = "WARIS"

            luas_tanah = 96 + ((idx * 37) % 420)
            luas_bangunan = 0 if (jenis_code == "APHT" and idx % 2 == 0) else 36 + ((idx * 19) % 140)
            njop_tanah = luas_tanah * 450_000
            njop_bangunan = luas_bangunan * 1_250_000
            total_njop = njop_tanah + njop_bangunan

            is_below = is_active and jenis_code == "PENJUALAN" and idx % 9 == 4
            nilai = (
                round((total_njop * 0.84) / 100_000) * 100_000
                if is_below
                else round((total_njop * (1.14 + (idx % 4) * 0.08)) / 100_000) * 100_000
            )

            is_exempt = jenis_code in ("APHT", "WARIS")
            is_missing = is_active and not is_exempt and idx % 10 == 6
            is_mismatch = is_active and not is_exempt and not is_missing and idx % 12 == 8
            ntpn = None if (is_exempt or is_missing) else f"734{year}{mm}{ppat.id}{i + 1:03d}K9"
            applied_rate = 0.015 if is_mismatch else 0.025
            setoran = round(nilai * applied_rate) if ntpn else 0
            ratio_pct = round((setoran / nilai) * 100, 4) if (setoran > 0 and nilai > 0) else None
            is_oop = is_active and idx % 17 == 11 and month > 1
            akta_m = f"{month - 1:02d}" if is_oop else mm
            tgl_akta = f"{year}-{akta_m}-{day}"
            tgl_setor = f"{year}-{mm}-{day}" if ntpn else None

            pembeli = (
                ("Bank Kalsel Cabang Batulicin" if idx % 2 == 0 else "PT Bank Rakyat Indonesia (Persero) Tbk")
                if jenis_code == "APHT"
                else PEMBELI_POOL[idx % len(PEMBELI_POOL)]
            )

            f_below = total_njop > 0 and nilai < total_njop
            f_miss = ntpn is None and not is_exempt
            f_mis = ratio_pct is not None and abs(ratio_pct - 2.5) > 0.05
            f_oop = int(akta_m) != month

            tx_dicts.append(
                {
                    "row_no": i + 1,
                    "no_akta": f"{110 + i}/{ppat.id}/{mm}/{year}",
                    "tgl_akta": tgl_akta,
                    "jenis_transaksi": JENIS_TRANSAKSI_LABELS[jenis_code],
                    "jenis_transaksi_code": jenis_code,
                    "penjual_nama": PENJUAL_POOL[idx % len(PENJUAL_POOL)],
                    "penjual_npwp_nik": f"63100{str(10000000000 + idx * 7919)[:11]}",
                    "penjual_alamat": f"{loc['jalan']} No. {12 + i}",
                    "penjual_desa_kel": loc["desa"],
                    "penjual_kec": loc["kec"],
                    "pembeli_nama": pembeli,
                    "pembeli_npwp_nik": None if jenis_code == "APHT" else f"63100{str(20000000000 + idx * 6151)[:11]}",
                    "pembeli_alamat": f"{loc['jalan']} Blok B/{i + 3}",
                    "pembeli_desa_kel": loc["desa"],
                    "pembeli_kec": loc["kec"],
                    "jenis_nomor_hak": f"{'SHGB' if idx % 3 == 0 else 'SHM'} No. {1000 + (idx * 17) % 8500:05d}/{loc['desa']}",
                    "objek_alamat": f"{loc['jalan']} Kav. {i + 1}",
                    "objek_desa_kel": loc["desa"],
                    "objek_kec": loc["kec"],
                    "luas_tanah_m2": luas_tanah,
                    "luas_bangunan_m2": luas_bangunan,
                    "nop": f"{loc['nop_prefix']}.{(idx % 28) + 1:03d}-0{str(100 + i)[-3:]}.0",
                    "njop_tanah": njop_tanah,
                    "njop_bangunan": njop_bangunan,
                    "total_njop": total_njop,
                    "nilai_pengalihan": nilai,
                    "ntpn": ntpn,
                    "tgl_penyetoran": tgl_setor,
                    "jumlah_setoran": setoran,
                    "keterangan": "Hak Tanggungan Peringkat I" if jenis_code == "APHT" else None,
                    "tax_ratio_pct": ratio_pct,
                    "flag_below_njop": f_below,
                    "flag_missing_ntpn": f_miss,
                    "flag_tax_rate_mismatch": f_mis,
                    "flag_out_of_period": f_oop,
                    "has_anomaly": f_below or f_miss or f_mis or f_oop,
                }
            )

        raw_bytes = build_raw_excel_bytes(ppat.nama_notaris, ppat.nik_notaris, month, year, tx_dicts)
        sha = compute_sha256(raw_bytes)
        stored_name = f"{uuid.uuid4().hex}.xlsx"
        stored_file = raw_dir / stored_name
        stored_file.write_bytes(raw_bytes)

        slug = re.sub(r"[^A-Za-z0-9]+", "_", ppat.nama_notaris).strip("_")[:26]
        rev_sfx = f"_rev{version_no}" if version_no > 1 else ""
        upload_m = 12 if month == 12 else month + 1
        upload_d = 11 if version_no > 1 else 7
        ts = datetime(year, upload_m, upload_d, 1, 10 + (ppat.id * 3 + month) % 45, tzinfo=timezone.utc)

        batch = ReportBatch(
            ppat_id=ppat.id,
            period_year=year,
            period_month=month,
            version_no=version_no,
            is_active_version=is_active,
            replaces_batch_id=replaces_id,
            original_filename=f"Laporan_PPAT_{slug}_{year}_{month:02d}{rev_sfx}.xlsx",
            stored_path=stored_name,
            file_size_bytes=len(raw_bytes),
            file_sha256=sha,
            mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            status="COMMITTED",
            mapping_mode="EXACT_TEMPLATE",
            sheet_name="Format",
            data_start_row=8,
            mapping_snapshot_json=std_mappings,
            available_columns_json=[],
            issues_json=[],
            raw_nama_notaris=ppat.nama_notaris,
            raw_nik_notaris=ppat.nik_notaris,
            is_new_ppat=False,
            total_rows=len(tx_dicts),
            valid_rows=len(tx_dicts),
            warning_count=sum(
                int(t["flag_below_njop"]) + int(t["flag_missing_ntpn"]) + int(t["flag_tax_rate_mismatch"]) + int(t["flag_out_of_period"])
                for t in tx_dicts
            ),
            error_count=0,
            anomaly_below_njop=sum(1 for t in tx_dicts if t["flag_below_njop"]),
            anomaly_missing_ntpn=sum(1 for t in tx_dicts if t["flag_missing_ntpn"]),
            anomaly_tax_mismatch=sum(1 for t in tx_dicts if t["flag_tax_rate_mismatch"]),
            anomaly_out_of_period=sum(1 for t in tx_dicts if t["flag_out_of_period"]),
            total_nilai_pengalihan=sum(t["nilai_pengalihan"] for t in tx_dicts),
            total_njop=sum(t["total_njop"] for t in tx_dicts),
            total_setoran=sum(t["jumlah_setoran"] for t in tx_dicts),
            uploaded_by=pel_user.id,
            uploaded_at=ts,
            committed_at=ts,
        )
        db.add(batch)
        db.flush()

        for t in tx_dicts:
            db.add(
                PPATTransaction(
                    batch_id=batch.id,
                    ppat_id=ppat.id,
                    period_year=year,
                    period_month=month,
                    version_no=version_no,
                    is_active_version=is_active,
                    **t,
                )
            )
        return batch

    schedule = [
        (0, "PENGAWASAN_1", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], 7),
        (1, "PENGAWASAN_1", [7, 8, 9, 10, 11], 6),
        (2, "PENGAWASAN_1", [8, 9, 10], 5),
        (3, "PENGAWASAN_2", [6, 7, 8, 9, 10, 11], 7),
        (4, "PENGAWASAN_2", [8, 9, 10, 11], 5),
        (5, "PENGAWASAN_3", [7, 8, 9, 10, 11], 6),
        (6, "PENGAWASAN_3", [9, 10], 5),
        (7, "PENGAWASAN_2", [11], 6),
    ]

    seeded_wps: dict[str, WPMaster] = {}
    for p_idx, loc_code, months, base_cnt in schedule:
        ppat = ppats[p_idx]
        for m in months:
            cnt = base_cnt + ((m + p_idx) % 4)
            b = _create_batch(ppat, loc_code, m, 2026, cnt, 1, True, None, ppat.id * 100 + m * 9)
            if ppat.assigned_section_id:
                b_txs = db.scalars(select(PPATTransaction).where(PPATTransaction.batch_id == b.id)).all()
                for tx in b_txs:
                    if tx.penjual_npwp_nik and tx.penjual_npwp_nik not in seeded_wps:
                        wp = WPMaster(
                            npwp_nik=tx.penjual_npwp_nik,
                            nama_wp=tx.penjual_nama,
                            alamat=tx.penjual_alamat,
                            kabupaten=ppat.kabupaten or "Kab. Tanah Bumbu",
                            assigned_section_id=ppat.assigned_section_id,
                            assigned_ar_id=ppat.assigned_ar_id,
                        )
                        db.add(wp)
                        seeded_wps[tx.penjual_npwp_nik] = wp

    db.add_all(
        [
            AuditLog(
                user_id=pel_user.id,
                user_role="PELAYANAN",
                action="UPLOAD_COMMIT",
                target_type="REPORT_BATCH",
                target_id="38",
                summary="Publikasi laporan November 2026 — Fajar Hidayatullah, S.H., M.Kn. (PPAT baru otomatis dibuat Belum Di-assign)",
                ip_address="10.73.4.22",
                created_at=datetime(2026, 12, 12, 2, 18, tzinfo=timezone.utc),
            ),
            AuditLog(
                user_id=pkd_user.id,
                user_role="PKD",
                action="PPAT_ASSIGN",
                target_type="PPAT_MASTER",
                target_id=str(ppats[3].id),
                summary="Pemindahan Irwan Setiawan, S.H., M.Kn. dari Seksi Pengawasan I ke Seksi Pengawasan II",
                ip_address="10.73.4.11",
                created_at=datetime(2026, 7, 2, 2, 30, tzinfo=timezone.utc),
            ),
        ]
    )
    db.commit()
