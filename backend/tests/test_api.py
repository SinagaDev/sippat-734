from pathlib import Path
import hashlib
import importlib
import io
import os
import sys
import time

import openpyxl
import pytest
from fastapi.testclient import TestClient

SAMPLE_EXCEL = Path(__file__).resolve().parents[2] / "outputs" / "ppat-200" / "Laporan_PPAT_200_Contoh.xlsx"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sippat_test")
    db_file = tmp / "test.db"
    raw_dir = tmp / "raw"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    os.environ["RAW_UPLOAD_DIR"] = str(raw_dir)
    os.environ["APP_SECRET_KEY"] = "test-secret-key-for-pytest-sippat-734-batulicin"
    os.environ["SEED_DEMO_DATA"] = "true"
    os.environ["SEED_SAMPLE_PASSWORD"] = "batulicin734"

    # Reload modules so env vars take effect cleanly
    for mod in list(sys.modules.keys()):
        if mod == "app" or mod.startswith("app."):
            del sys.modules[mod]

    app_main = importlib.import_module("app.main")
    with TestClient(app_main.app) as c:
        yield c


def _login(client: TestClient, username: str, password: str = "batulicin734"):
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def test_health_and_auth_enforcement(client: TestClient):
    h = client.get("/api/v1/health")
    assert h.status_code == 200
    assert h.json()["database"] in ("sqlite", "mysql")
    client.cookies.clear()
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/dashboard/summary").status_code == 401


def test_auto_database_url_resolution(monkeypatch):
    import app.database as db_mod

    orig_ensure = db_mod._ensure_mysql_database
    with pytest.raises(ValueError):
        orig_ensure("mysql+pymysql://root:@127.0.0.1:3306/bad;db")

    called = []
    monkeypatch.setattr(db_mod, "_try_start_xampp_mysql", lambda h, p: called.append((h, p)))
    monkeypatch.setattr(db_mod, "_ensure_mysql_database", lambda url, timeout=3: None)
    assert db_mod._resolve_database_url("auto") == db_mod.DEFAULT_XAMPP_URL
    assert called == [("127.0.0.1", 3306)]

    def _boom(url, timeout=3):
        raise RuntimeError("mysql down")

    monkeypatch.setattr(db_mod, "_ensure_mysql_database", _boom)
    assert db_mod._resolve_database_url("auto").startswith("sqlite:///")


def test_uat1_upload_sample_excel_and_auto_create_ppat(client: TestClient):
    _login(client, "pelayanan")
    data = SAMPLE_EXCEL.read_bytes()
    r = client.post(
        "/api/v1/uploads/preview",
        files={"file": ("Laporan_PPAT_200_Contoh.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r.status_code == 200, r.text
    payload = r.json()
    batch = payload["batch"]
    assert batch["mapping_mode"] == "EXACT_TEMPLATE"
    assert batch["nik_notaris"] == "0000000000000000"
    assert batch["period_month"] == 11
    assert batch["period_year"] == 2026
    assert batch["total_rows"] == 200
    assert batch["error_count"] == 0
    assert batch["is_new_ppat"] is True
    assert batch["anomaly_missing_ntpn"] == 0  # 50 APHT exempt

    # Commit final batch
    c1 = client.post(f"/api/v1/uploads/{batch['id']}/commit")
    assert c1.status_code == 200, c1.text
    committed1 = c1.json()
    assert committed1["version_no"] == 1
    assert committed1["is_active_version"] is True
    assert committed1["ppat_id"] is not None

    # Re-upload same NIK + period -> replaces existing report instead of creating v2
    r2 = client.post(
        "/api/v1/uploads/preview",
        files={"file": ("Laporan_PPAT_200_Contoh_rev2.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r2.status_code == 200
    b2 = r2.json()["batch"]
    assert b2["version_no"] == 1
    assert b2["replaces_batch_id"] == committed1["id"]
    assert b2["duplicate_sha256_batch_id"] == committed1["id"]

    c2 = client.post(f"/api/v1/uploads/{b2['id']}/commit")
    assert c2.status_code == 200, c2.text
    committed2 = c2.json()
    assert committed2["version_no"] == 1
    assert committed2["is_active_version"] is True
    assert committed2["replaces_batch_id"] is None

    # Pelayanan MUST get 403 on raw-download (UAT #5)
    assert client.get(f"/api/v1/batches/{committed2['id']}/raw-download").status_code == 403


def test_uat4_pengawasan_row_level_scoping_and_raw_download_blocked(client: TestClient):
    _login(client, "pengawasan1")
    # Allowed: own section
    ok_res = client.get("/api/v1/dashboard/summary?year=2026&month=11")
    assert ok_res.status_code == 200
    assert ok_res.json()["scope_label"] == "Seksi Pengawasan I"

    # Forbidden: requesting another section
    bad_res = client.get("/api/v1/dashboard/summary?year=2026&month=11&section_id=3")
    assert bad_res.status_code == 403

    # Forbidden: requesting UNASSIGNED
    assert client.get("/api/v1/transactions?year=2026&section_id=UNASSIGNED").status_code == 403

    # Bootstrap must only return Pengawasan I PPATs
    bs = client.get("/api/v1/bootstrap").json()
    assert bs["users"] == []
    assert bs["audit_logs"] == []
    assert all(p["assigned_section_id"] == 2 for p in bs["ppats"])

    # Scoped export allowed
    exp_csv = client.get("/api/v1/transactions/export?format=csv&year=2026&month=11")
    assert exp_csv.status_code == 200
    assert "text/csv" in exp_csv.headers["content-type"]

    # Raw soft copy download forbidden for Pengawasan
    assert client.get("/api/v1/batches/1/raw-download").status_code == 403


def test_pkd_raw_download_versions_and_assign_ppat(client: TestClient):
    _login(client, "pkd")
    ppats = client.get("/api/v1/ppat?status=UNASSIGNED").json()
    auto_ppat = next((p for p in ppats if p["nik_notaris"] == "0000000000000000"), None)
    assert auto_ppat is not None, "Auto-created PPAT must appear in PKD UNASSIGNED queue"

    # Assign auto-created PPAT to Seksi Pengawasan I (id=2)
    assign_res = client.post(
        f"/api/v1/ppat/{auto_ppat['id']}/assign",
        json={"section_id": 2, "reason": "Penugasan UAT PKD"},
    )
    assert assign_res.status_code == 200
    hist = client.get(f"/api/v1/ppat/{auto_ppat['id']}/history").json()
    assert len(hist) == 1
    assert hist[0]["to_section_id"] == 2

    # PKD sees only the replaced final batch (no old version kept)
    bs = client.get("/api/v1/bootstrap").json()
    sample_batches = [b for b in bs["batches"] if b["nik_notaris"] == "0000000000000000"]
    assert len(sample_batches) == 1
    dl = client.get(f"/api/v1/batches/{sample_batches[0]['id']}/raw-download")
    assert dl.status_code == 200
    assert dl.content[:2] == b"PK"  # valid .xlsx zip signature

    # Bootstrap is lightweight: transactions omitted & committed batch staging blobs stripped
    assert bs["transactions"] == []
    assert sample_batches[0]["version_no"] == 1
    assert sample_batches[0]["column_mappings"] == []

    # Audit log captures login, uploads, assignment, raw download
    logs = client.get("/api/v1/admin/audit-logs").json()
    actions = {log["action"] for log in logs}
    assert {"UPLOAD_COMMIT", "PPAT_ASSIGN", "RAW_DOWNLOAD"}.issubset(actions)

    # Export XLSX works, splits into 1 sheet per PPAT, and matches PMK 261/2016 + JENIS DAN NOMOR HAK template (A..AB)
    exp_xlsx = client.get("/api/v1/transactions/export?format=xlsx&year=2026&month=11")
    assert exp_xlsx.status_code == 200
    assert exp_xlsx.content[:2] == b"PK"
    wb_exp = openpyxl.load_workbook(io.BytesIO(exp_xlsx.content))
    assert len(wb_exp.sheetnames) > 1
    assert "Irwan Setiawan, S.H., M.Kn." in wb_exp.sheetnames
    assert "Laila Nurjannah, S.H., M.Kn." in wb_exp.sheetnames
    assert all(len(name) <= 31 for name in wb_exp.sheetnames)
    for ws_exp in wb_exp.worksheets:
        assert ws_exp.max_column == 28
        assert ws_exp.freeze_panes == "A8"
        assert ws_exp.auto_filter.ref == "A7:AB7"
        assert [ws_exp.cell(7, c).value for c in range(1, 29)] == [f"({i})" for i in range(5, 33)]
        assert ws_exp["A5"].value == "NO."
        assert ws_exp["B5"].value == "AKTA"
        assert ws_exp["E5"].value == "IDENTITAS PENJUAL"
        assert ws_exp["J5"].value == "IDENTITAS PEMBELI"
        assert ws_exp["O5"].value == "JENIS DAN NOMOR HAK"
        assert ws_exp["P5"].value == "ALAMAT TANAH/BANGUNAN"
        assert ws_exp["Y5"].value == "BUKTI PENYETORAN"
        assert ws_exp["AB5"].value == "KET"
        assert ws_exp["C1"].value != "Gabungan"
        assert ws_exp["A8"].value == 1

    # Section-scoped export (Pengawasan II / section_id=3) produces exact 2 sheets: Irwan & Laila
    exp_sec2 = client.get("/api/v1/transactions/export?format=xlsx&year=2026&month=11&section_id=3")
    wb_sec2 = openpyxl.load_workbook(io.BytesIO(exp_sec2.content))
    assert wb_sec2.sheetnames == ["Irwan Setiawan, S.H., M.Kn.", "Laila Nurjannah, S.H., M.Kn."]
    assert wb_sec2["Irwan Setiawan, S.H., M.Kn."]["C1"].value == "Irwan Setiawan, S.H., M.Kn."
    assert wb_sec2["Laila Nurjannah, S.H., M.Kn."]["C1"].value == "Laila Nurjannah, S.H., M.Kn."

    from app.excel_engine import make_excel_sheet_title
    used: set[str] = set()
    t1 = make_excel_sheet_title("Nadia Kusumawardhani, S.H., M.Kn.", used)
    t2 = make_excel_sheet_title("Nadia Kusumawardhani, S.H., M.Kn.", used)
    t3 = make_excel_sheet_title("PPAT / Uji: [1]*?", used)
    assert len(t1) <= 31 and len(t2) <= 31 and t1 != t2 and t2.endswith("(2)")
    assert all(ch not in t3 for ch in ":\\/?*[]")


def test_uat1_sha256_integrity_and_no_double_counting(client: TestClient):
    _login(client, "pkd")
    expected_sha = hashlib.sha256(SAMPLE_EXCEL.read_bytes()).hexdigest()
    bs = client.get("/api/v1/bootstrap").json()
    sample_batches = [b for b in bs["batches"] if b["nik_notaris"] == "0000000000000000"]
    assert len(sample_batches) == 1
    final_batch = sample_batches[0]

    assert final_batch["version_no"] == 1
    assert final_batch["is_active_version"] is True
    assert final_batch["file_sha256"] == expected_sha

    dl = client.get(f"/api/v1/batches/{final_batch['id']}/raw-download")
    assert dl.status_code == 200
    assert hashlib.sha256(dl.content).hexdigest() == expected_sha

    # Replaced upload must leave ONLY 200 rows, NEVER 400 rows
    tx_res = client.get(f"/api/v1/transactions?year=2026&month=11&ppat_id={final_batch['ppat_id']}&page_size=200").json()
    assert tx_res["total"] == 200


def test_uat6_shifted_columns_fuzzy_remap_and_commit(client: TestClient):
    _login(client, "pelayanan")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "DataPpat"
    ws.append(["NAMA NOTARIS", "Notaris Uji Fuzzy, S.H."])
    ws.append(["NIK NOTARIS", "6310991122334455"])
    ws.append(["BULAN LAPORAN", "Desember", "TAHUN LAPORAN", 2026])
    ws.append([])
    # Shifted / renamed columns without "(5)..(31)" index row
    ws.append(["NO", "NOMOR AKTA", "TANGGAL AKTA", "JENIS TRANSAKSI", "NAMA PENJUAL", "NAMA PEMBELI", "HARGA TRANSAKSI", "KOLOM ACAK"])
    ws.append([1, "901/2026", "15/12/2026", "Penjualan", "Budi Santoso", "Siti Aminah", "Rp150.000.000", "abc"])
    ws.append([2, "902/2026", "16/12/2026", "APHT", "Agus Salim", "Bank Kalsel", "200000000", "def"])
    buf = io.BytesIO()
    wb.save(buf)

    r = client.post(
        "/api/v1/uploads/preview",
        files={"file": ("shifted.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r.status_code == 200, r.text
    batch = r.json()["batch"]
    assert batch["mapping_mode"] == "FUZZY_AUTO"
    assert batch["period_month"] == 12
    assert batch["period_year"] == 2026
    assert batch["total_rows"] == 2
    assert batch["error_count"] == 0

    # Manual remap column override works and switches mode to MANUAL_REMAP
    rm = client.post(
        f"/api/v1/uploads/{batch['id']}/remap",
        json={"column_overrides": {"keterangan": 7}},
    )
    assert rm.status_code == 200, rm.text
    assert rm.json()["batch"]["mapping_mode"] == "MANUAL_REMAP"
    assert rm.json()["previewRows"][0]["keterangan"] == "abc"

    cm = client.post(f"/api/v1/uploads/{batch['id']}/commit")
    assert cm.status_code == 200, cm.text
    assert cm.json()["status"] == "COMMITTED"


def test_upload_security_guards_and_blocking_errors(client: TestClient):
    _login(client, "pelayanan")

    # Non-Excel extension rejected
    r_ext = client.post(
        "/api/v1/uploads/preview",
        files={"file": ("malware.exe", b"MZ1234", "application/octet-stream")},
    )
    assert r_ext.status_code == 400

    # Corrupted .xlsx rejected
    r_bad = client.post(
        "/api/v1/uploads/preview",
        files={"file": ("broken.xlsx", b"not-a-zip-file", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r_bad.status_code == 400

    # Missing required column blocks commit
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["NAMA NOTARIS", "Notaris Rusak"])
    ws.append(["NIK NOTARIS", ""])
    ws.append(["BULAN LAPORAN", "November", "TAHUN LAPORAN", 2026])
    ws.append([])
    ws.append(["NO", "NOMOR AKTA"])
    ws.append([1, ""])
    buf = io.BytesIO()
    wb.save(buf)

    r_err = client.post(
        "/api/v1/uploads/preview",
        files={"file": ("missing_cols.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r_err.status_code == 200
    err_batch = r_err.json()["batch"]
    assert err_batch["error_count"] > 0
    assert client.post(f"/api/v1/uploads/{err_batch['id']}/commit").status_code == 400
    assert client.delete(f"/api/v1/uploads/{err_batch['id']}/cancel").status_code == 200


def test_ppat_crud_reassign_scoping_and_dashboard_reconciliation(client: TestClient):
    _login(client, "pkd")

    # Invalid NIK length rejected
    assert client.post("/api/v1/ppat", json={"nik_notaris": "12345", "nama_notaris": "Invalid"}).status_code == 400
    # Duplicate NIK rejected
    assert client.post("/api/v1/ppat", json={"nik_notaris": "0000000000000000", "nama_notaris": "Dup"}).status_code == 409

    # Create valid PPAT assigned to Pengawasan II (id=3)
    p = client.post(
        "/api/v1/ppat",
        json={"nik_notaris": "6310555566667777", "nama_notaris": "PPAT Uji Pindah", "assigned_section_id": 3},
    )
    assert p.status_code == 201
    ppat_id = p.json()["id"]

    # Reassign from Pengawasan II (3) -> Pengawasan III (4)
    assert client.post(
        f"/api/v1/ppat/{ppat_id}/assign",
        json={"section_id": 4, "reason": "Rotasi wilayah"},
    ).status_code == 200

    # Pengawasan II must NOT see reassigned PPAT; Pengawasan III MUST see it
    _login(client, "pengawasan2")
    assert all(x["id"] != ppat_id for x in client.get("/api/v1/ppat").json())
    _login(client, "pengawasan3")
    assert any(x["id"] == ppat_id for x in client.get("/api/v1/ppat").json())

    # Dashboard trends/breakdown/compliance reconcile with summary
    _login(client, "pengawasan1")
    summary = client.get("/api/v1/dashboard/summary?year=2026").json()
    trends = client.get("/api/v1/dashboard/trends?year=2026").json()
    breakdown = client.get("/api/v1/dashboard/breakdown?year=2026").json()
    compliance = client.get("/api/v1/dashboard/compliance?year=2026").json()

    assert sum(t["akta_count"] for t in trends) == summary["total_akta"]
    assert round(sum(b["nilai_pengalihan"] for b in breakdown["byJenis"])) == round(summary["total_nilai_pengalihan"])
    assert len(compliance) == summary["ppat_total_scoped"]


def test_admin_user_validation_and_performance(client: TestClient):
    _login(client, "pkd")
    # PENGAWASAN without section_id rejected
    assert (
        client.post(
            "/api/v1/admin/users",
            json={
                "username": "tanpa_seksi",
                "full_name": "Tanpa Seksi",
                "role": "PENGAWASAN",
                "section_id": None,
                "password": "password123",
                "is_active": True,
            },
        ).status_code
        == 400
    )

    # Create then deactivate user -> login blocked
    u = client.post(
        "/api/v1/admin/users",
        json={
            "username": "uji_nonaktif",
            "full_name": "Pegawai Nonaktif",
            "role": "PELAYANAN",
            "section_id": 1,
            "password": "password123",
            "is_active": True,
        },
    )
    assert u.status_code == 200
    uid = u.json()["id"]
    assert (
        client.patch(
            f"/api/v1/admin/users/{uid}",
            json={
                "username": "uji_nonaktif",
                "full_name": "Pegawai Nonaktif",
                "role": "PELAYANAN",
                "section_id": 1,
                "is_active": False,
            },
        ).status_code
        == 200
    )
    assert client.post("/api/v1/auth/login", json={"username": "uji_nonaktif", "password": "password123"}).status_code == 403

    # PRD §11 performance: 200-row upload preview <= 2s
    _login(client, "pelayanan")
    data = SAMPLE_EXCEL.read_bytes()
    t0 = time.perf_counter()
    r = client.post(
        "/api/v1/uploads/preview",
        files={"file": ("perf_200.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    elapsed = time.perf_counter() - t0
    assert r.status_code == 200
    assert elapsed <= 2.0, f"200-row preview took {elapsed:.2f}s (PRD target <= 2.0s)"
    assert client.delete(f"/api/v1/uploads/{r.json()['batch']['id']}/cancel").status_code == 200


def test_pkd_user_role_password_and_delete(client: TestClient):
    _login(client, "pkd")
    me = client.get("/api/v1/auth/me").json()

    # Cannot delete self
    assert client.delete(f"/api/v1/admin/users/{me['id']}").status_code == 400
    # Cannot demote or deactivate the sole active PKD account
    assert (
        client.patch(
            f"/api/v1/admin/users/{me['id']}",
            json={
                "username": me["username"],
                "full_name": me["full_name"],
                "role": "PELAYANAN",
                "section_id": 1,
                "is_active": True,
            },
        ).status_code
        == 400
    )

    # Create fresh employee user
    u = client.post(
        "/api/v1/admin/users",
        json={
            "username": "pegawai_baru",
            "full_name": "Pegawai Baru Batulicin",
            "nip": "199801012023121001",
            "role": "PELAYANAN",
            "section_id": 1,
            "password": "initialPassword1",
            "is_active": True,
        },
    )
    assert u.status_code == 200, u.text
    uid = u.json()["id"]

    # Too-short password reset rejected
    assert (
        client.patch(
            f"/api/v1/admin/users/{uid}",
            json={
                "username": "pegawai_baru",
                "full_name": "Pegawai Baru Batulicin",
                "role": "PELAYANAN",
                "section_id": 1,
                "password": "123",
                "is_active": True,
            },
        ).status_code
        == 400
    )

    # Change role PELAYANAN -> PENGAWASAN (section 2) + reset password
    upd = client.patch(
        f"/api/v1/admin/users/{uid}",
        json={
            "username": "pegawai_baru",
            "full_name": "Pegawai Baru Batulicin",
            "nip": "199801012023121001",
            "role": "PENGAWASAN",
            "section_id": 2,
            "password": "newPassword99",
            "is_active": True,
        },
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["role"] == "PENGAWASAN"

    # Login with old password fails, new password succeeds
    assert client.post("/api/v1/auth/login", json={"username": "pegawai_baru", "password": "initialPassword1"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "pegawai_baru", "password": "newPassword99"}).status_code == 200

    # Back to PKD: deleting a user WITH audit history returns 409
    _login(client, "pkd")
    assert client.delete(f"/api/v1/admin/users/{uid}").status_code == 409

    # Fresh user WITHOUT any history can be permanently deleted
    u2 = client.post(
        "/api/v1/admin/users",
        json={
            "username": "pegawai_hapus",
            "full_name": "Pegawai Sementara",
            "role": "PELAYANAN",
            "section_id": 1,
            "password": "tempPassword1",
            "is_active": True,
        },
    )
    assert u2.status_code == 200
    uid2 = u2.json()["id"]
    assert client.delete(f"/api/v1/admin/users/{uid2}").status_code == 200
    assert all(x["id"] != uid2 for x in client.get("/api/v1/admin/users").json())


def test_bootstrap_recovers_missing_mapping_template(client: TestClient):
    from sqlalchemy import delete
    from app.database import SessionLocal
    from app.models import MappingTemplate

    with SessionLocal() as db:
        db.execute(delete(MappingTemplate))
        db.commit()

    _login(client, "pkd")
    res = client.get("/api/v1/bootstrap")
    assert res.status_code == 200, res.text
    assert res.json()["template"]["name"].startswith("Template Baku")


def test_multi_section_scope(client: TestClient):
    _login(client, "pkd")
    url = "/api/v1/dashboard/summary"
    params = {"year": 2026, "month": 11}

    def summary(scope):
        response = client.get(url, params={**params, "section_id": scope})
        assert response.status_code == 200
        return response.json()

    for scope in ("2,4", "2,UNASSIGNED"):
        combined = summary(scope)
        parts = [summary(key) for key in scope.split(",")]
        for field in ("total_akta", "total_nilai_pengalihan", "ppat_total_scoped", "ppat_reported_scoped"):
            assert combined[field] == sum(part[field] for part in parts)
        query = {**params, "section_id": scope}
        compliance = client.get("/api/v1/dashboard/compliance", params=query)
        assert len(compliance.json()) == combined["ppat_total_scoped"]
        export = client.get("/api/v1/transactions/export", params={**query, "format": "csv"})
        assert export.status_code == 200
        assert len(export.text.splitlines()) == combined["total_akta"] + 1

    assert client.get(url, params={"section_id": "2,invalid"}).status_code == 400
    _login(client, "pengawasan1")
    for path in (url, "/api/v1/transactions/export", "/api/v1/dashboard/compliance"):
        assert client.get(path, params={"section_id": "2,4"}).status_code == 403


def test_should_fix_date_parsing_template_start_row_and_cancel_cleanup(client: TestClient):
    from app.config import settings
    from app.excel_engine import parse_date_iso

    # Strict calendar validation & Indonesian month name / Excel serial support
    assert parse_date_iso("31/02/2026") is None
    assert parse_date_iso("11/25/2026") is None
    assert parse_date_iso("15 November 2026") == "2026-11-15"
    assert parse_date_iso("05-Agu-2026") == "2026-08-05"
    assert parse_date_iso(46341) == "2026-11-15"

    # Update template data_start_row -> respected on preview_upload
    _login(client, "pkd")
    assert client.put("/api/v1/admin/mapping-templates", json={"data_start_row": 9}).status_code == 200
    try:
        _login(client, "pelayanan")
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Format"
        ws.append(["NAMA NOTARIS", None, "Notaris Baris 9"])
        ws.append(["NIK NOTARIS", None, "6310888877776666"])
        ws.append(["BULAN LAPORAN", None, "Desember", None, "TAHUN LAPORAN", 2026])
        ws.append([])
        ws.append(["NO."] + [""] * 26)
        ws.append([""] * 27)
        ws.append([f"({i})" for i in range(5, 32)])
        # Row 8 is a sub-note row that must be skipped when data_start_row=9
        ws.append(["CATATAN", "BARIS CONTOH DILEWATI", "bukan-tanggal", "Contoh"])
        row9 = [None] * 27
        row9[0], row9[1], row9[2], row9[3] = 1, "99/XII/2026", "15 Desember 2026", "Penjualan"
        row9[4], row9[9], row9[22] = "Penjual A", "Pembeli B", 250_000_000
        row9[27 - 1] = "=CMD|' /C calc'!A0"
        ws.append(row9)
        buf = io.BytesIO()
        wb.save(buf)

        files_before = set(settings.raw_upload_path.iterdir())
        prev = client.post(
            "/api/v1/uploads/preview",
            files={"file": ("row9.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert prev.status_code == 200, prev.text
        b = prev.json()["batch"]
        assert b["data_start_row"] == 9
        assert b["total_rows"] == 1
        assert b["error_count"] == 0
        files_during = set(settings.raw_upload_path.iterdir())
        assert len(files_during) == len(files_before) + 1

        # Cancel staging upload must delete the orphan raw .xlsx file from disk
        assert client.delete(f"/api/v1/uploads/{b['id']}/cancel").status_code == 200
        files_after = set(settings.raw_upload_path.iterdir())
        assert files_after == files_before
    finally:
        _login(client, "pkd")
        assert client.put("/api/v1/admin/mapping-templates", json={"data_start_row": 8}).status_code == 200


def test_should_fix_ppat_unassign_jan_mom_ip_formula_and_mysql_ddl(client: TestClient):
    from sqlalchemy.dialects import mysql
    from sqlalchemy.schema import CreateIndex, CreateTable
    from app.database import Base

    # 1. Every table & index compiles cleanly under MySQL/MariaDB dialect (no JSON keyword for MariaDB < 10.2)
    dialect = mysql.dialect()
    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=dialect))
        assert "CREATE TABLE" in ddl
        assert " JSON" not in ddl, f"Table {table.name} still uses JSON type incompatible with MariaDB < 10.2: {ddl}"
        for idx in table.indexes:
            assert "CREATE " in str(CreateIndex(idx).compile(dialect=dialect))

    # 2. Untrusted X-Forwarded-For spoofing is ignored
    r_login = client.post(
        "/api/v1/auth/login",
        json={"username": "pkd", "password": "batulicin734"},
        headers={"X-Forwarded-For": "1.2.3.4"},
    )
    assert r_login.status_code == 200
    logs = client.get("/api/v1/admin/audit-logs?limit=5").json()
    assert logs[0]["action"] == "LOGIN"
    assert logs[0]["ip_address"] != "1.2.3.4"

    # 3. Updating PPAT status to UNASSIGNED clears assigned_section_id & allows clean re-assign
    created = client.post(
        "/api/v1/ppat",
        json={"nik_notaris": "6310123412341234", "nama_notaris": "PPAT Uji Unassign", "assigned_section_id": 2},
    ).json()
    pid = created["id"]
    unassigned = client.patch(f"/api/v1/ppat/{pid}", json={"status": "UNASSIGNED"}).json()
    assert unassigned["status"] == "UNASSIGNED"
    assert unassigned["assigned_section_id"] is None
    # Cannot set ASSIGNED while section is None
    assert client.patch(f"/api/v1/ppat/{pid}", json={"status": "ASSIGNED"}).status_code == 400
    # Reassigning back to section 2 restores ASSIGNED status
    assert client.post(f"/api/v1/ppat/{pid}/assign", json={"section_id": 2, "reason": "Tugaskan kembali"}).status_code == 200
    reassigned = next(p for p in client.get("/api/v1/ppat").json() if p["id"] == pid)
    assert reassigned["status"] == "ASSIGNED"
    assert reassigned["assigned_section_id"] == 2

    # 4. Upload December 2026 report with formula-like strings, then check January 2027 MoM & export sanitization
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(["NAMA NOTARIS", "PPAT Uji Unassign"])
    ws.append(["NIK NOTARIS", "6310123412341234"])
    ws.append(["BULAN LAPORAN", "Desember", "TAHUN LAPORAN", 2026])
    ws.append([])
    ws.append(["NO", "NOMOR AKTA", "TANGGAL AKTA", "JENIS TRANSAKSI", "NAMA PENJUAL", "NAMA PEMBELI", "HARGA TRANSAKSI", "KET"])
    ws.append([1, "10/XII/2026", "20/12/2026", "Penjualan", "Penjual Uji", "Pembeli Uji", "100000000", "@evil"])
    ws.cell(6, 5, "=SUM(1,2)").data_type = "s"
    ws.cell(6, 6, "+62812345678").data_type = "s"
    buf = io.BytesIO()
    wb.save(buf)

    prev = client.post(
        "/api/v1/uploads/preview",
        files={"file": ("dec26.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()["batch"]
    assert client.post(f"/api/v1/uploads/{prev['id']}/commit").status_code == 200

    dec_sum = client.get("/api/v1/dashboard/summary?year=2026&month=12").json()
    jan_sum = client.get("/api/v1/dashboard/summary?year=2027&month=1").json()
    assert jan_sum["prior_period_akta"] == dec_sum["total_akta"]
    assert jan_sum["prior_period_nilai"] == dec_sum["total_nilai_pengalihan"]
    assert jan_sum["prior_period_setoran"] == dec_sum["total_setoran"]

    # Breakdown includes distinctKecamatan & paginated /transactions supports ppat_nama sort
    br = client.get("/api/v1/dashboard/breakdown?year=2026&month=11").json()
    assert "distinctKecamatan" in br and len(br["distinctKecamatan"]) > 0
    tx_page = client.get("/api/v1/transactions?year=2026&month=11&page=1&page_size=5&sort_by=ppat_nama&sort_dir=asc").json()
    assert len(tx_page["items"]) == 5 and tx_page["total"] > 5

    # Formula injection neutralized in both CSV and XLSX exports + X-Export-Count header present
    csv_exp = client.get(f"/api/v1/transactions/export?format=csv&year=2026&month=12&ppat_id={pid}")
    assert csv_exp.status_code == 200
    assert csv_exp.headers.get("x-export-count") == "1"
    assert "'=SUM(1,2)" in csv_exp.text
    assert "'+62812345678" in csv_exp.text
    assert "'@evil" in csv_exp.text

    xlsx_exp = client.get(f"/api/v1/transactions/export?format=xlsx&year=2026&month=12&ppat_id={pid}")
    assert xlsx_exp.status_code == 200
    assert xlsx_exp.headers.get("x-export-count") == "1"
    wb_out = openpyxl.load_workbook(io.BytesIO(xlsx_exp.content))
    assert wb_out.sheetnames == ["PPAT Uji Unassign"]
    ws_out = wb_out["PPAT Uji Unassign"]
    assert ws_out["E8"].value == "'=SUM(1,2)" and ws_out["E8"].data_type == "s"
    assert ws_out["J8"].value == "'+62812345678" and ws_out["J8"].data_type == "s"
    assert ws_out["AB8"].value == "'@evil" and ws_out["AB8"].data_type == "s"


def test_must_fix_prod_db_fail_fast_and_random_passwords(monkeypatch, tmp_path):
    import app.database as db_mod
    import app.seed as seed_mod
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker

    # 1. Production mode must NOT silently fall back to SQLite when MySQL is unreachable
    monkeypatch.setattr(db_mod.settings, "APP_ENV", "production")
    monkeypatch.setattr(db_mod, "_try_start_xampp_mysql", lambda h, p: None)

    def _down(url, timeout=3):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(db_mod, "_ensure_mysql_database", _down)
    with pytest.raises(RuntimeError, match="Fallback otomatis ke SQLite dinonaktifkan"):
        db_mod._resolve_database_url("auto")

    monkeypatch.setattr(db_mod, "_ensure_mysql_with_retry", _down)
    with pytest.raises(RuntimeError, match="Gagal terhubung ke database MySQL"):
        db_mod._resolve_database_url("mysql+pymysql://root:@127.0.0.1:3306/sippat734")

    # 2. Production seeding generates strong unique passwords (never batulicin734) and writes initial-credentials.txt
    monkeypatch.setattr(seed_mod, "BACKEND_ROOT", tmp_path)
    monkeypatch.setattr(seed_mod.settings, "APP_ENV", "production")
    monkeypatch.setattr(seed_mod.settings, "SEED_SAMPLE_PASSWORD", "batulicin734")
    monkeypatch.setattr(seed_mod.settings, "SEED_DEMO_DATA", False)
    test_engine = create_engine(f"sqlite:///{(tmp_path / 'prod.db').as_posix()}", future=True)
    db_mod.Base.metadata.create_all(bind=test_engine)
    TestSession = sessionmaker(bind=test_engine, future=True)
    with TestSession() as db:
        seed_mod.ensure_seed_data(db)
        users = list(db.scalars(select(seed_mod.User)).all())
        assert len(users) == 7
        assert len({u.password_hash for u in users}) == 7

    cred_file = tmp_path / "data" / "initial-credentials.txt"
    assert cred_file.is_file()
    content = cred_file.read_text(encoding="utf-8")
    assert "batulicin734" not in content
    assert "pkd\tPKD\t" in content


def test_must_fix_strict_nik_integrity_409_and_login_rate_limit(client: TestClient):
    from app.routes import auth as auth_mod

    # 1. Invalid NIK (>20 chars / non-digit) blocks upload preview AND commit (no MySQL VARCHAR(20) 500)
    _login(client, "pelayanan")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["NAMA NOTARIS", "Notaris NIK Salah"])
    ws.append(["NIK NOTARIS", "6310011204780001 (Sementara)"])
    ws.append(["BULAN LAPORAN", "November", "TAHUN LAPORAN", 2026])
    ws.append([])
    ws.append(["NO", "NOMOR AKTA", "TANGGAL AKTA", "JENIS TRANSAKSI", "NAMA PENJUAL", "NAMA PEMBELI", "HARGA TRANSAKSI"])
    ws.append([1, "1/2026", "10/11/2026", "Penjualan", "A", "B", "100000000"])
    buf = io.BytesIO()
    wb.save(buf)

    bad_prev = client.post(
        "/api/v1/uploads/preview",
        files={"file": ("bad_nik.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert bad_prev.status_code == 200
    bad_batch = bad_prev.json()["batch"]
    assert bad_batch["error_count"] >= 1
    assert any(i["code"] == "INVALID_NIK_NOTARIS" and i["severity"] == "ERROR" for i in bad_batch["issues"])
    assert client.post(f"/api/v1/uploads/{bad_batch['id']}/commit").status_code == 400
    assert client.delete(f"/api/v1/uploads/{bad_batch['id']}/cancel").status_code == 200

    # 2. Duplicate NIP on user create/update and duplicate section code on update return 409 (not 500)
    _login(client, "pkd")
    u1 = client.post(
        "/api/v1/admin/users",
        json={
            "username": "nip_unik_1",
            "full_name": "Pegawai NIP 1",
            "nip": "199001012020121009",
            "role": "PELAYANAN",
            "section_id": 1,
            "password": "password123",
            "is_active": True,
        },
    )
    assert u1.status_code == 200
    u_dup = client.post(
        "/api/v1/admin/users",
        json={
            "username": "nip_unik_2",
            "full_name": "Pegawai NIP Dup",
            "nip": "199001012020121009",
            "role": "PELAYANAN",
            "section_id": 1,
            "password": "password123",
            "is_active": True,
        },
    )
    assert u_dup.status_code == 409

    u2 = client.post(
        "/api/v1/admin/users",
        json={
            "username": "nip_unik_3",
            "full_name": "Pegawai NIP 3",
            "nip": "199001012020121010",
            "role": "PELAYANAN",
            "section_id": 1,
            "password": "password123",
            "is_active": True,
        },
    )
    assert u2.status_code == 200
    assert (
        client.patch(
            f"/api/v1/admin/users/{u2.json()['id']}",
            json={
                "username": "nip_unik_3",
                "full_name": "Pegawai NIP 3",
                "nip": "199001012020121009",
                "role": "PELAYANAN",
                "section_id": 1,
                "is_active": True,
            },
        ).status_code
        == 409
    )

    sections = client.get("/api/v1/admin/sections").json()
    assert len(sections) >= 2
    assert (
        client.patch(
            f"/api/v1/admin/sections/{sections[1]['id']}",
            json={
                "code": sections[0]["code"],
                "name": sections[1]["name"],
                "section_type": sections[1]["section_type"],
                "is_active": True,
            },
        ).status_code
        == 409
    )

    # 3. Login rate limiter blocks after 5 failed attempts with 429 & Retry-After
    auth_mod.reset_login_rate_limiter()
    try:
        for _ in range(5):
            resp = client.post("/api/v1/auth/login", json={"username": "pkd", "password": "wrong-password"})
            assert resp.status_code == 401
        blocked = client.post("/api/v1/auth/login", json={"username": "pkd", "password": "batulicin734"})
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers
    finally:
        auth_mod.reset_login_rate_limiter()


def test_v120_multiselect_range_filters_and_tx_ids_export(client: TestClient):
    _login(client, "pkd")
    base = client.get("/api/v1/transactions", params={"year": 2026, "page_size": 5000})
    assert base.status_code == 200
    all_items = base.json()["items"]
    assert len(all_items) >= 3

    # Multi-select months
    months_present = sorted({it["period_month"] for it in all_items})
    m_res = client.get(
        "/api/v1/transactions",
        params={"year": 2026, "months": ",".join(str(m) for m in months_present[:2]), "page_size": 50},
    )
    assert m_res.status_code == 200
    assert m_res.json()["total"] > 0
    assert all(it["period_month"] in months_present[:2] for it in m_res.json()["items"])

    # Invalid CSV int rejected cleanly with 400
    assert client.get("/api/v1/transactions", params={"year": 2026, "months": "abc"}).status_code == 400

    # Multi-select jenis_codes
    jenis_present = sorted({it["jenis_transaksi_code"] for it in all_items})
    j_res = client.get(
        "/api/v1/transactions",
        params={"year": 2026, "jenis_codes": ",".join(jenis_present[:2]), "page_size": 50},
    )
    assert j_res.status_code == 200
    assert all(it["jenis_transaksi_code"] in jenis_present[:2] for it in j_res.json()["items"])

    # Range filter min_nilai / max_nilai
    mid_val = sorted(it["nilai_pengalihan"] for it in all_items)[len(all_items) // 2]
    r_res = client.get(
        "/api/v1/transactions",
        params={"year": 2026, "min_nilai": mid_val, "max_nilai": mid_val + 1, "page_size": 50},
    )
    assert r_res.status_code == 200
    assert all(mid_val <= it["nilai_pengalihan"] <= mid_val + 1 for it in r_res.json()["items"])

    # Selected-row export via tx_ids
    picked = [all_items[0]["id"], all_items[1]["id"]]
    exp = client.get(
        "/api/v1/transactions/export",
        params={"format": "csv", "year": 2026, "tx_ids": ",".join(str(i) for i in picked)},
    )
    assert exp.status_code == 200
    assert exp.headers["x-export-count"] == "2"

    # Timestamps serialized with WITA (+08:00) offset
    from datetime import datetime
    from app.serializers import _iso

    assert _iso(datetime(2026, 12, 29, 8, 15)) == "2026-12-29T16:15:00+08:00"
    summary = client.get("/api/v1/dashboard/summary", params={"year": 2026})
    assert summary.status_code == 200
    if summary.json()["last_updated_at"]:
        assert summary.json()["last_updated_at"].endswith("+08:00")

    # SQL-aggregated range summary & breakdown match transaction list total
    s_rng = client.get("/api/v1/dashboard/summary", params={"year": 2026, "months": "1,2,3"})
    assert s_rng.status_code == 200
    t_rng = client.get("/api/v1/transactions", params={"year": 2026, "months": "1,2,3", "page_size": 1})
    assert s_rng.json()["total_akta"] == t_rng.json()["total"]
    b_rng = client.get("/api/v1/dashboard/breakdown", params={"year": 2026, "months": "1,2,3"})
    assert b_rng.status_code == 200
    assert sum(x["akta_count"] for x in b_rng.json()["byJenis"]) == t_rng.json()["total"]

    # Invalid section_id on user creation returns 400 (not FK 500/409)
    bad_user = client.post(
        "/api/v1/admin/users",
        json={
            "username": "bad_sec_user",
            "full_name": "Bad Section",
            "nip": "",
            "role": "PENGAWASAN",
            "section_id": 999999,
            "is_active": True,
            "password": "password123",
        },
    )
    assert bad_user.status_code == 400


def test_v126_all_new_features_end_to_end(client: TestClient):
    # 1. Dynamic mapping template + 28-col upload with JENIS DAN NOMOR HAK + PDF letter upload
    _login(client, "pkd")
    tpl = client.get("/api/v1/admin/mapping-templates").json()
    assert len(tpl["fields"]) == 28
    assert tpl["fields"][14]["key"] == "jenis_nomor_hak"
    assert tpl["fields"][14]["petunjuk_no"] == "(19)"

    # Save dynamic custom column reordering / update and restore
    upd_tpl = client.put("/api/v1/admin/mapping-templates", json={"fields": tpl["fields"]})
    assert upd_tpl.status_code == 200
    assert len(upd_tpl.json()["fields"]) == 28

    # Upload 28-col Excel with JENIS DAN NOMOR HAK + attach PDF scan surat
    _login(client, "pelayanan")
    from app.excel_engine import build_raw_excel_bytes

    raw_28 = build_raw_excel_bytes(
        "Notaris Uji 28 Kolom, S.H.",
        "6310777788889999",
        2,
        2026,
        [
            {
                "no_akta": "55/II/2026",
                "tgl_akta": "2026-02-14",
                "jenis_transaksi": "Penjualan",
                "penjual_nama": "PT Uji Penjual Hak",
                "penjual_npwp_nik": "6310770011223344",
                "penjual_alamat": "Jl. Pelabuhan",
                "penjual_desa_kel": "Bersujud",
                "penjual_kec": "Simpang Empat",
                "pembeli_nama": "H. Pembeli Hak",
                "pembeli_npwp_nik": "6310880011223344",
                "pembeli_alamat": "Jl. Kodeco",
                "pembeli_desa_kel": "Bersujud",
                "pembeli_kec": "Simpang Empat",
                "jenis_nomor_hak": "SHM No. 09988/Bersujud",
                "objek_alamat": "Jl. Transmigrasi",
                "objek_desa_kel": "Bersujud",
                "objek_kec": "Simpang Empat",
                "luas_tanah_m2": 200,
                "luas_bangunan_m2": 100,
                "nop": "63.10.051.003.001-0999.0",
                "njop_tanah": 90_000_000,
                "njop_bangunan": 110_000_000,
                "nilai_pengalihan": 250_000_000,
                "ntpn": "734202602999K1",
                "tgl_penyetoran": "2026-02-14",
                "jumlah_setoran": 6_250_000,
                "keterangan": "Lunas",
            }
        ],
    )
    prev = client.post(
        "/api/v1/uploads/preview",
        files={"file": ("uji_28_kolom.xlsx", raw_28, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert prev.status_code == 200, prev.text
    b28 = prev.json()["batch"]
    assert b28["mapping_mode"] == "EXACT_TEMPLATE"
    assert prev.json()["previewRows"][0]["jenis_nomor_hak"] == "SHM No. 09988/Bersujud"

    # Reject non-PDF and invalid magic header, accept valid %PDF-
    assert (
        client.post(
            f"/api/v1/uploads/{b28['id']}/letter-pdf",
            files={"file": ("bukan.txt", b"hello", "text/plain")},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/uploads/{b28['id']}/letter-pdf",
            files={"file": ("palsu.pdf", b"NOTPDF", "application/pdf")},
        ).status_code
        == 400
    )
    pdf_bytes = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
    up_pdf = client.post(
        f"/api/v1/uploads/{b28['id']}/letter-pdf",
        files={"file": ("Surat_Pengantar_Feb.pdf", pdf_bytes, "application/pdf")},
    )
    assert up_pdf.status_code == 200, up_pdf.text
    assert up_pdf.json()["letter_pdf_filename"] == "Surat_Pengantar_Feb.pdf"

    cm = client.post(f"/api/v1/uploads/{b28['id']}/commit")
    assert cm.status_code == 200, cm.text
    committed = cm.json()
    new_ppat_id = committed["ppat_id"]

    # Download PDF works for uploader & PKD
    dl_pdf = client.get(f"/api/v1/batches/{committed['id']}/letter-pdf")
    assert dl_pdf.status_code == 200
    assert dl_pdf.content == pdf_bytes

    # 2. Master AR (with user link) + PPAT assign AR & Kabupaten (Kotabaru / Tanah Bumbu)
    _login(client, "pkd")
    u_ar = client.post(
        "/api/v1/admin/users",
        json={
            "username": "ar_kotabaru",
            "full_name": "AR Kotabaru Uji",
            "nip": "199505052019021001",
            "role": "PENGAWASAN",
            "section_id": 4,
            "password": "password123",
            "is_active": True,
        },
    ).json()
    ar_res = client.post(
        "/api/v1/admin/ar",
        json={
            "nama": "AR Kotabaru Uji",
            "nip": "199505052019021001",
            "section_id": 4,
            "user_id": u_ar["id"],
            "is_active": True,
        },
    )
    assert ar_res.status_code == 201, ar_res.text
    ar_obj = ar_res.json()
    assert ar_obj["user_username"] == "ar_kotabaru"
    # Updating same AR keeps its own user_id without 409
    assert (
        client.patch(
            f"/api/v1/admin/ar/{ar_obj['id']}",
            json={
                "nama": "AR Kotabaru Uji",
                "nip": "199505052019021001",
                "section_id": 4,
                "user_id": u_ar["id"],
                "is_active": True,
            },
        ).status_code
        == 200
    )

    # Assign PPAT with AR & Kabupaten
    asg = client.post(
        f"/api/v1/ppat/{new_ppat_id}/assign",
        json={
            "section_id": 4,
            "assigned_ar_id": ar_obj["id"],
            "kabupaten": "Kab. Kotabaru",
            "reason": "Penugasan AR Kotabaru",
        },
    )
    assert asg.status_code == 200
    ppat_info = next(p for p in client.get("/api/v1/ppat").json() if p["id"] == new_ppat_id)
    assert ppat_info["kabupaten"] == "Kab. Kotabaru"
    assert ppat_info["assigned_ar_id"] == ar_obj["id"]

    # 3. Compliance total_akta_year, nilai_pengalihan, setoran, & jenis_breakdown
    comp = client.get(f"/api/v1/dashboard/compliance?year=2026&ppat_ids={new_ppat_id}").json()
    assert len(comp) == 1
    assert comp[0]["total_akta_year"] == 1
    assert comp[0]["total_nilai_pengalihan"] == 250_000_000.0
    assert comp[0]["total_setoran"] == 6_250_000.0
    feb_cell = next(m for m in comp[0]["months"] if m["month"] == 2)
    assert feb_cell["nilai_pengalihan"] == 250_000_000.0
    assert feb_cell["total_setoran"] == 6_250_000.0
    assert comp[0]["jenis_breakdown"] == [
        {
            "code": "PENJUALAN",
            "label": "Penjualan",
            "count": 1,
            "nilai_pengalihan": 250_000_000.0,
            "total_setoran": 6_250_000.0,
        }
    ]

    # 4. Master File WP + strict PENGAWASAN & AR-user scoping
    # Before assigning WP to ar_kotabaru, ar_kotabaru sees 0 transactions
    _login(client, "ar_kotabaru", "password123")
    assert client.get("/api/v1/transactions?year=2026").json()["total"] == 0

    # PKD assigns WP 6310770011223344 to section 4 + ar_obj via CSV import
    _login(client, "pkd")
    csv_wp = "npwp_nik,nama_wp,alamat,kabupaten,section_code,ar_nip\n6310770011223344,PT Uji Penjual Hak,Jl. Pelabuhan,Kotabaru,PENGAWASAN_3,199505052019021001\n"
    imp = client.post(
        "/api/v1/admin/wp/import",
        files={"file": ("master_wp.csv", csv_wp.encode("utf-8"), "text/csv")},
    )
    assert imp.status_code == 200
    assert imp.json()["created"] == 1

    # Now ar_kotabaru sees ONLY that WP's transaction (with jenis_nomor_hak)!
    _login(client, "ar_kotabaru", "password123")
    ar_txs = client.get("/api/v1/transactions?year=2026").json()
    assert ar_txs["total"] == 1
    tx_item = ar_txs["items"][0]
    assert tx_item["jenis_nomor_hak"] == "SHM No. 09988/Bersujud"

    # 5. PENGAWASAN/AR must NOT edit transactions (403); PKD can edit (recomputes anomaly)
    denied_tx = client.patch(
        f"/api/v1/transactions/{tx_item['id']}",
        json={"nilai_pengalihan": 150_000_000, "jenis_nomor_hak": "SHGB No. 00111/Kotabaru"},
    )
    assert denied_tx.status_code == 403

    _login(client, "pkd")
    ed_tx = client.patch(
        f"/api/v1/transactions/{tx_item['id']}",
        json={"nilai_pengalihan": 150_000_000, "jenis_nomor_hak": "SHGB No. 00111/Kotabaru"},
    )
    assert ed_tx.status_code == 200, ed_tx.text
    assert ed_tx.json()["jenis_nomor_hak"] == "SHGB No. 00111/Kotabaru"
    assert ed_tx.json()["flag_below_njop"] is True

    # 6. Dashboard PPAT filter + Export Excel for Was 1 (section_id=2) & Jan–Feb 2026 shows "Jan–Feb" in C3
    _login(client, "pkd")
    sum_single_ppat = client.get(f"/api/v1/dashboard/summary?year=2026&ppat_ids={new_ppat_id}").json()
    assert sum_single_ppat["total_akta"] == 1

    exp_was1 = client.get("/api/v1/transactions/export?format=xlsx&year=2026&months=1,2&section_id=2")
    assert exp_was1.status_code == 200
    assert "Seksi_Pengawasan_I_2026_Jan-Feb.xlsx" in exp_was1.headers["content-disposition"]
    wb_was1 = openpyxl.load_workbook(io.BytesIO(exp_was1.content))
    for ws_w in wb_was1.worksheets:
        assert ws_w["C3"].value == "Jan–Feb"

    # 7. PKD edit & delete submitted batch
    ed_b = client.patch(
        f"/api/v1/batches/{committed['id']}",
        json={"period_month": 3, "period_year": 2026},
    )
    assert ed_b.status_code == 200
    assert ed_b.json()["period_month"] == 3
    assert ed_b.json()["anomaly_out_of_period"] == 1  # Feb deed in March period

    del_b = client.delete(f"/api/v1/batches/{committed['id']}")
    assert del_b.status_code == 200
    assert client.get(f"/api/v1/dashboard/summary?year=2026&ppat_ids={new_ppat_id}").json()["total_akta"] == 0


def test_pdf_only_attach_excel_and_cross_section_wp_scoping(client: TestClient):
    import json

    # 1. Pelayanan uploads PDF-only WITHOUT NIK (only Nama PPAT, Bulan, Tahun, manual APHT count)
    _login(client, "pelayanan")
    pdf_bytes = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n"
    r_pdf = client.post(
        "/api/v1/uploads/pdf-only",
        files={"file": ("surat_feb.pdf", pdf_bytes, "application/pdf")},
        data={
            "nama_notaris": "Notaris PDF Saja, S.H.",
            "nik_notaris": "",
            "period_year": "2026",
            "period_month": "2",
            "manual_jenis_counts": json.dumps({"APHT": 7, "PENJUALAN": 3}),
        },
    )
    assert r_pdf.status_code == 200, r_pdf.text
    b_pdf = r_pdf.json()
    assert b_pdf["mapping_mode"] == "PDF_ONLY"
    assert b_pdf["has_excel"] is False
    assert b_pdf["total_rows"] == 10
    assert b_pdf["manual_jenis_counts"] == {"APHT": 7, "PENJUALAN": 3}

    # 2. PKD checks raw-download fails cleanly with 404 before Excel is attached
    _login(client, "pkd")
    assert client.get(f"/api/v1/batches/{b_pdf['id']}/raw-download").status_code == 404

    # 3. PKD attaches Excel to that PDF-only batch -> generates transactions & preserves PDF
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Format"
    ws.append(["NAMA NOTARIS", None, "Notaris PDF Saja, S.H."])
    ws.append(["NIK NOTARIS", None, "6310999900001234"])
    ws.append(["BULAN LAPORAN", None, "Februari", None, "TAHUN LAPORAN", 2026])
    ws.append([])
    ws.append(["NO."] + [""] * 27)
    ws.append([""] * 28)
    ws.append([f"({i})" for i in range(5, 33)])
    row = [None] * 28
    row[0], row[1], row[2], row[3] = 1, "01/II/2026", "10/02/2026", "Penjualan"
    row[4], row[5] = "Penjual Lintas", "6310555511112222"
    row[9], row[10] = "Pembeli Umum", "6310555599998888"
    row[14] = "SHM No. 00999/Batulicin"
    row[21], row[23] = 200_000_000, 150_000_000  # below NJOP anomaly
    ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)

    r_xls = client.post(
        f"/api/v1/uploads/{b_pdf['id']}/excel",
        files={"file": ("rekap_feb.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r_xls.status_code == 200, r_xls.text
    b_full = r_xls.json()
    assert b_full["has_excel"] is True
    assert b_full["total_rows"] == 1
    assert b_full["letter_pdf_filename"] == "surat_feb.pdf"
    assert b_full["manual_jenis_counts"] == {}
    assert client.get(f"/api/v1/batches/{b_pdf['id']}/raw-download").status_code == 200

    # 4. Cross-section WP scoping: assign PPAT to Seksi II (3), assign Seller WP to Seksi I (2)
    ppat_id = b_full["ppat_id"]
    client.post(
        "/api/v1/admin/ppats/assign",
        json={"ppat_ids": [ppat_id], "section_id": 3, "reason": "Test lintas seksi"},
    )
    r_wp = client.post(
        "/api/v1/admin/wp",
        json={
            "npwp_nik": "6310555511112222",
            "nama_wp": "Penjual Lintas",
            "assigned_section_id": 2,
        },
    )
    assert r_wp.status_code in (200, 201), r_wp.text

    # pengawasan1 (Seksi I) MUST see this transaction even though PPAT is in Seksi II!
    _login(client, "pengawasan1")
    txs = client.get("/api/v1/transactions?year=2026&search=01/II/2026").json()
    assert txs["total"] == 1
    assert txs["items"][0]["penjual_npwp_nik"] == "6310555511112222"

    # pengawasan2 (Seksi II) must NOT see it because neither seller nor buyer is assigned to Seksi II
    _login(client, "pengawasan2")
    txs2 = client.get("/api/v1/transactions?year=2026&search=01/II/2026").json()
    assert txs2["total"] == 0

    # Clean up
    _login(client, "pkd")
    client.delete(f"/api/v1/admin/wp/{r_wp.json()['id']}")
    client.delete(f"/api/v1/batches/{b_pdf['id']}")


def test_audit_hardening_templates_exports_password_and_manual_edit(client: TestClient):
    import json

    # 1. Self-service password change (pengawasan4)
    _login(client, "pengawasan4")
    bad_pw = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "wrong", "new_password": "newpassword123"},
    )
    assert bad_pw.status_code == 400
    ok_pw = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "batulicin734", "new_password": "newpassword123"},
    )
    assert ok_pw.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.post(
        "/api/v1/auth/login",
        json={"username": "pengawasan4", "password": "newpassword123"},
    ).status_code == 200
    # Restore default password
    assert client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "newpassword123", "new_password": "batulicin734"},
    ).status_code == 200

    # 2. Templates & Exports (AR, WP, Compliance)
    _login(client, "pkd")
    for url in (
        "/api/v1/admin/ar/template",
        "/api/v1/admin/wp/template",
        "/api/v1/admin/ar/export",
        "/api/v1/admin/wp/export",
        "/api/v1/dashboard/compliance/export?year=2026",
    ):
        r = client.get(url)
        assert r.status_code == 200, url
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        assert len(wb.sheetnames) >= 1
        if "compliance/export" in url:
            assert wb.sheetnames == ["Kepatuhan 2026", "Rincian Jenis"]
            s1_hdrs = [wb["Kepatuhan 2026"].cell(row=4, column=c).value for c in range(1, wb["Kepatuhan 2026"].max_column + 1)]
            assert "Nilai\nPengalihan (Rp)" in s1_hdrs
            assert "Setoran\nNTPN (Rp)" in s1_hdrs
            s2_hdrs = [wb["Rincian Jenis"].cell(row=4, column=c).value for c in range(1, wb["Rincian Jenis"].max_column + 1)]
            assert s2_hdrs[-2:] == ["Nilai Pengalihan (Rp)", "Setoran NTPN (Rp)"]

    # 3. Edit manual_jenis_counts on a PDF-only batch
    _login(client, "pelayanan")
    r_pdf = client.post(
        "/api/v1/uploads/pdf-only",
        files={"file": ("surat_edit.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")},
        data={
            "nama_notaris": "Notaris Edit Manual",
            "period_year": "2026",
            "period_month": "4",
            "manual_jenis_counts": json.dumps({"APHT": 2}),
        },
    )
    assert r_pdf.status_code == 200
    bid = r_pdf.json()["id"]

    _login(client, "pkd")
    r_ed = client.patch(
        f"/api/v1/batches/{bid}",
        json={"manual_jenis_counts": {"APHT": 5, "PENJUALAN": 3}},
    )
    assert r_ed.status_code == 200, r_ed.text
    assert r_ed.json()["total_rows"] == 8
    assert r_ed.json()["manual_jenis_counts"] == {"APHT": 5, "PENJUALAN": 3}
    client.delete(f"/api/v1/batches/{bid}")


def test_kabupaten_lainnya_normalized_and_persisted(client: TestClient):
    _login(client, "pkd")
    r_ppat = client.post(
        "/api/v1/ppat",
        json={
            "nik_notaris": "6399990000111122",
            "nama_notaris": "Notaris Lainnya Uji",
            "wilayah_kerja": "Luar Wilayah",
            "kabupaten": "lainnya",
        },
    )
    assert r_ppat.status_code == 201, r_ppat.text
    assert r_ppat.json()["kabupaten"] == "Lainnya"
    ppat_id = r_ppat.json()["id"]

    r_asg = client.post(
        f"/api/v1/ppat/{ppat_id}/assign",
        json={"section_id": 2, "kabupaten": "other", "reason": "Uji lainnya"},
    )
    assert r_asg.status_code == 200, r_asg.text
    ppat_row = next(p for p in client.get("/api/v1/ppat").json() if p["id"] == ppat_id)
    assert ppat_row["kabupaten"] == "Lainnya"

    r_wp = client.post(
        "/api/v1/admin/wp",
        json={"npwp_nik": "6399998888777766", "nama_wp": "WP Lainnya Uji", "kabupaten": "lain-lain"},
    )
    assert r_wp.status_code == 201, r_wp.text
    assert r_wp.json()["kabupaten"] == "Lainnya"
