"""Excel ingestion & column mapping engine ("Excel Skill") per PRD §6–§7."""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from datetime import date, datetime
from typing import Any

import openpyxl
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import from_excel
from rapidfuzz import fuzz

from .config import settings

MONTH_NAMES_ID = [
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
]

MONTH_SHORT_ID = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]

MONTH_MAP = {
    "januari": 1, "jan": 1, "january": 1,
    "februari": 2, "feb": 2, "february": 2,
    "maret": 3, "mar": 3, "march": 3,
    "april": 4, "apr": 4,
    "mei": 5, "may": 5,
    "juni": 6, "jun": 6, "june": 6,
    "juli": 7, "jul": 7, "july": 7,
    "agustus": 8, "agu": 8, "ags": 8, "aug": 8, "august": 8,
    "september": 9, "sep": 9, "sept": 9,
    "oktober": 10, "okt": 10, "oct": 10, "october": 10,
    "november": 11, "nov": 11, "nopember": 11,
    "desember": 12, "des": 12, "dec": 12, "december": 12,
}

CANONICAL_FIELDS: list[dict[str, Any]] = [
    {"key": "row_no", "petunjuk_no": "(5)", "default_col": 0, "label": "No. urut", "required": True},
    {"key": "no_akta", "petunjuk_no": "(6)", "default_col": 1, "label": "Akta > No. akta", "required": True},
    {"key": "tgl_akta", "petunjuk_no": "(7)", "default_col": 2, "label": "Akta > Tanggal akta", "required": True},
    {"key": "jenis_transaksi", "petunjuk_no": "(8)", "default_col": 3, "label": "Jenis transaksi", "required": True},
    {"key": "penjual_nama", "petunjuk_no": "(9)", "default_col": 4, "label": "Penjual > Nama", "required": True},
    {"key": "penjual_npwp_nik", "petunjuk_no": "(10)", "default_col": 5, "label": "Penjual > NPWP/NIK", "required": False},
    {"key": "penjual_alamat", "petunjuk_no": "(11)", "default_col": 6, "label": "Penjual > Alamat", "required": False},
    {"key": "penjual_desa_kel", "petunjuk_no": "(12)", "default_col": 7, "label": "Penjual > Desa/Kel", "required": False},
    {"key": "penjual_kec", "petunjuk_no": "(13)", "default_col": 8, "label": "Penjual > Kecamatan", "required": False},
    {"key": "pembeli_nama", "petunjuk_no": "(14)", "default_col": 9, "label": "Pembeli > Nama", "required": True},
    {"key": "pembeli_npwp_nik", "petunjuk_no": "(15)", "default_col": 10, "label": "Pembeli > NPWP/NIK", "required": False},
    {"key": "pembeli_alamat", "petunjuk_no": "(16)", "default_col": 11, "label": "Pembeli > Alamat", "required": False},
    {"key": "pembeli_desa_kel", "petunjuk_no": "(17)", "default_col": 12, "label": "Pembeli > Desa/Kel", "required": False},
    {"key": "pembeli_kec", "petunjuk_no": "(18)", "default_col": 13, "label": "Pembeli > Kecamatan", "required": False},
    {"key": "jenis_nomor_hak", "petunjuk_no": "(19)", "default_col": 14, "label": "Jenis dan Nomor Hak", "required": False},
    {"key": "objek_alamat", "petunjuk_no": "(20)", "default_col": 15, "label": "Alamat tanah/bangunan", "required": False},
    {"key": "objek_desa_kel", "petunjuk_no": "(21)", "default_col": 16, "label": "Desa/Kel tanah/bangunan", "required": False},
    {"key": "objek_kec", "petunjuk_no": "(22)", "default_col": 17, "label": "Kecamatan tanah/bangunan", "required": False},
    {"key": "luas_tanah_m2", "petunjuk_no": "(23)", "default_col": 18, "label": "Luas > Tanah (m²)", "required": False},
    {"key": "luas_bangunan_m2", "petunjuk_no": "(24)", "default_col": 19, "label": "Luas > Bangunan (m²)", "required": False},
    {"key": "nop", "petunjuk_no": "(25)", "default_col": 20, "label": "NOP", "required": False},
    {"key": "njop_tanah", "petunjuk_no": "(26)", "default_col": 21, "label": "NJOP > Tanah (Rp)", "required": False},
    {"key": "njop_bangunan", "petunjuk_no": "(27)", "default_col": 22, "label": "NJOP > Bangunan (Rp)", "required": False},
    {"key": "nilai_pengalihan", "petunjuk_no": "(28)", "default_col": 23, "label": "Nilai pengalihan (Rp)", "required": True},
    {"key": "ntpn", "petunjuk_no": "(29)", "default_col": 24, "label": "Bukti setoran > NTPN", "required": False},
    {"key": "tgl_penyetoran", "petunjuk_no": "(30)", "default_col": 25, "label": "Bukti setoran > Tgl setor", "required": False},
    {"key": "jumlah_setoran", "petunjuk_no": "(31)", "default_col": 26, "label": "Bukti setoran > Jumlah (Rp)", "required": False},
    {"key": "keterangan", "petunjuk_no": "(32)", "default_col": 27, "label": "Keterangan", "required": False},
]

DEFAULT_ALIASES: dict[str, list[str]] = {
    "row_no": ["no.", "no", "(5)", "nomor urut"],
    "no_akta": ["akta no. akta", "no. akta", "nomor akta", "(6)"],
    "tgl_akta": ["akta tgl akta", "tgl akta", "tanggal akta", "(7)"],
    "jenis_transaksi": ["jenis transaksi", "jenis peralihan", "(8)"],
    "penjual_nama": ["identitas penjual nama", "nama penjual", "pihak mengalihkan nama", "(9)"],
    "penjual_npwp_nik": ["identitas penjual npwp/nik", "npwp/nik penjual", "nik penjual", "(10)"],
    "penjual_alamat": ["identitas penjual alamat", "alamat penjual", "(11)"],
    "penjual_desa_kel": ["identitas penjual desa/kel", "desa penjual", "(12)"],
    "penjual_kec": ["identitas penjual kec", "kecamatan penjual", "(13)"],
    "pembeli_nama": ["identitas pembeli nama", "nama pembeli", "pihak menerima nama", "(14)"],
    "pembeli_npwp_nik": ["identitas pembeli npwp/nik", "npwp/nik pembeli", "nik pembeli", "(15)"],
    "pembeli_alamat": ["identitas pembeli alamat", "alamat pembeli", "(16)"],
    "pembeli_desa_kel": ["identitas pembeli desa/kel", "desa pembeli", "(17)"],
    "pembeli_kec": ["identitas pembeli kec", "kecamatan pembeli", "(18)"],
    "jenis_nomor_hak": ["jenis dan nomor hak", "jenis & nomor hak", "jenis nomor hak", "nomor hak", "jenis hak", "(19)"],
    "objek_alamat": ["alamat tanah/bangunan", "letak tanah dan bangunan", "alamat objek", "(20)"],
    "objek_desa_kel": ["desa/kel tanah bangunan", "desa objek", "kelurahan tanah", "(21)"],
    "objek_kec": ["kec tanah bangunan", "kecamatan tanah bangunan", "kecamatan objek", "(22)"],
    "luas_tanah_m2": ["luas tanah", "luas tanah m2", "(23)"],
    "luas_bangunan_m2": ["luas bangunan", "luas bangunan m2", "(24)"],
    "nop": ["nop", "nomor objek pajak", "(25)"],
    "njop_tanah": ["njop tanah", "(26)"],
    "njop_bangunan": ["njop bangunan", "(27)"],
    "nilai_pengalihan": ["nilai pengalihan", "harga transaksi", "nilai transaksi", "(28)"],
    "ntpn": ["bukti penyetoran ntpn", "ntpn", "nomor transaksi penerimaan negara", "(29)"],
    "tgl_penyetoran": ["bukti penyetoran tgl penyetoran", "tgl penyetoran", "tanggal setor", "(30)"],
    "jumlah_setoran": ["bukti penyetoran jumlah", "jumlah setoran", "pph dibayar", "(31)"],
    "keterangan": ["ket", "keterangan", "(32)"],
}

JENIS_TRANSAKSI_LABELS: dict[str, str] = {
    "PENJUALAN": "Penjualan",
    "TUKAR_MENUKAR": "Tukar menukar",
    "PELEPASAN_HAK": "Pelepasan hak",
    "PENYERAHAN_HAK": "Penyerahan hak",
    "LELANG": "Lelang",
    "HIBAH": "Hibah",
    "WARIS": "Waris",
    "APHT": "APHT",
    "SEWA": "Sewa",
    "PENGALIHAN_SAHAM": "Pengalihan saham",
    "LAINNYA": "Cara lain (PMK 261/2016)",
}


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def guard_excel_zip_bomb(data: bytes) -> None:
    """Reject corrupted archives or excessive decompressed sizes (PRD §11)."""
    if len(data) > settings.max_upload_bytes:
        raise ValueError(f"Ukuran berkas melebihi batas maksimum {settings.MAX_UPLOAD_MB} MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            total_uncompressed = sum(info.file_size for info in zf.infolist())
            if total_uncompressed > settings.max_unzipped_bytes:
                raise ValueError("Berkas Excel ditolak karena ukuran terdekompresi melebihi batas keamanan.")
    except zipfile.BadZipFile as exc:
        raise ValueError("Berkas bukan arsip Excel .xlsx/.xlsm yang valid atau mengalami kerusakan.") from exc


def month_label(month: int) -> str:
    if 1 <= month <= 12:
        return MONTH_NAMES_ID[month - 1]
    return "-"


def parse_month_input(raw: Any) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and 1 <= int(raw) <= 12:
        return int(raw)
    text = str(raw).strip().lower()
    if not text:
        return None
    if text.isdigit() and 1 <= int(text) <= 12:
        return int(text)
    return MONTH_MAP.get(text)


def clean_tax_id(raw: Any, pad16: bool = False) -> str | None:
    if raw is None:
        return None
    s = str(raw).strip().lstrip("'\"`")
    s = re.sub(r"[\s.\-]", "", s)
    if not s:
        return None
    if s.isdigit() and pad16 and len(s) == 15:
        s = "0" + s
    return s


def parse_number_id(raw: Any) -> float | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = re.sub(r"^[Rr][Pp]\.?\s*", "", str(raw).strip()).replace(" ", "")
    if not s or s in ("-", "—"):
        return None
    if "." in s and "," in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif re.match(r"^\d{1,3}(\.\d{3})+$", s):
        s = s.replace(".", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


_FORMULA_PREFIXES = ("=", "+", "-", "@")


def sanitize_spreadsheet_text(val: Any) -> str:
    if val is None:
        return ""
    s = str(val)
    stripped = s.lstrip(" \t\r\n")
    if stripped and stripped[0] in _FORMULA_PREFIXES:
        return f"'{s}"
    return s


def parse_date_iso(raw: Any) -> str | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw.date().isoformat()
    if isinstance(raw, date):
        return raw.isoformat()
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and 20000 < raw < 80000:
        try:
            dt = from_excel(raw)
            if isinstance(dt, datetime):
                return dt.date().isoformat()
            if isinstance(dt, date):
                return dt.isoformat()
        except (ValueError, OverflowError, TypeError):
            return None
    s = str(raw).strip()
    if not s:
        return None
    m_iso = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:\s|$|T)", s)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))).isoformat()
        except ValueError:
            return None
    m_dmy = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})$", s)
    if m_dmy:
        try:
            return date(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1))).isoformat()
        except ValueError:
            return None
    m_named = re.match(r"^(\d{1,2})[\s/.\-]+([A-Za-z]+)[\s/.\-]+(\d{4})$", s)
    if m_named:
        month_num = MONTH_MAP.get(m_named.group(2).lower())
        if month_num:
            try:
                return date(int(m_named.group(3)), month_num, int(m_named.group(1))).isoformat()
            except ValueError:
                return None
    return None


def normalize_jenis_transaksi(raw: str) -> str:
    s = raw.strip().lower()
    if "apht" in s or "hak tanggungan" in s:
        return "APHT"
    if "jual" in s or "penjualan" in s or "ajb" in s:
        return "PENJUALAN"
    if "tukar" in s:
        return "TUKAR_MENUKAR"
    if "pelepasan" in s:
        return "PELEPASAN_HAK"
    if "penyerahan" in s:
        return "PENYERAHAN_HAK"
    if "lelang" in s:
        return "LELANG"
    if "hibah" in s:
        return "HIBAH"
    if "waris" in s:
        return "WARIS"
    if "sewa" in s:
        return "SEWA"
    if "saham" in s:
        return "PENGALIHAN_SAHAM"
    return "LAINNYA"


def load_resolved_grid(data: bytes, preferred_sheet: str) -> tuple[str, list[list[Any]]]:
    """Load workbook data-only (never executes macros) and expand merged header cells."""
    wb = openpyxl.load_workbook(
        io.BytesIO(data),
        data_only=True,
        keep_vba=False,
        read_only=False,
    )
    try:
        sheet_name = preferred_sheet if preferred_sheet in wb.sheetnames else wb.sheetnames[0]
        ws = wb[sheet_name]
        max_col = min(45, ws.max_column or 27)
        grid: list[list[Any]] = []
        for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=max_col, values_only=True):
            grid.append(list(row))

        for m in ws.merged_cells.ranges:
            if m.min_row > 13:
                continue
            r0, c0 = m.min_row - 1, m.min_col - 1
            if r0 >= len(grid) or c0 >= len(grid[r0]):
                continue
            val = grid[r0][c0]
            if val is None:
                continue
            for r in range(m.min_row - 1, min(m.max_row, 13)):
                while len(grid) <= r:
                    grid.append([None] * max_col)
                for c in range(m.min_col - 1, min(m.max_col, max_col)):
                    if grid[r][c] is None:
                        grid[r][c] = val
        return sheet_name, grid
    finally:
        wb.close()


def detect_metadata(grid: list[list[Any]]) -> tuple[str, str, int, int]:
    nama = ""
    nik = ""
    month: int | None = None
    year: int | None = None

    for r in range(min(6, len(grid))):
        row = grid[r]
        for c in range(min(12, len(row))):
            cell = row[c]
            if cell is None:
                continue
            label = str(cell).strip().upper()

            def _next_val(start: int, stop_words: list[str]) -> Any:
                for k in range(start, min(start + 5, len(row))):
                    v = row[k]
                    if v is None:
                        continue
                    vs = str(v).strip()
                    if not vs or vs.upper() == label:
                        continue
                    if any(w in vs.upper() for w in stop_words):
                        break
                    return v
                return None

            if not nama and "NAMA NOTARIS" in label:
                v = _next_val(c + 1, ["NIK", "BULAN"])
                if v is not None:
                    nama = str(v).strip()
            elif not nik and "NIK NOTARIS" in label:
                v = _next_val(c + 1, ["NAMA", "BULAN"])
                if v is not None:
                    nik = clean_tax_id(v, pad16=True) or ""
            elif month is None and "BULAN LAPORAN" in label:
                v = _next_val(c + 1, ["TAHUN"])
                month = parse_month_input(v)
            elif year is None and "TAHUN LAPORAN" in label:
                v = _next_val(c + 1, ["BULAN"])
                try:
                    yn = int(str(v).strip())
                    if 2000 <= yn <= 2100:
                        year = yn
                except (TypeError, ValueError):
                    pass

    now = datetime.now()
    return nama, nik, month or now.month, year or now.year


TEMPLATES_FIELDS_KEY = "__fields__"


def resolve_template_config(column_map_json: dict[str, Any] | None) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Return ordered field definitions + clean alias dict from MappingTemplate.column_map_json."""
    raw = dict(column_map_json or {})
    stored_fields = raw.get(TEMPLATES_FIELDS_KEY)
    aliases: dict[str, list[str]] = {
        k: list(v) if isinstance(v, list) else []
        for k, v in raw.items()
        if k != TEMPLATES_FIELDS_KEY
    }
    canonical_keys = {f["key"] for f in CANONICAL_FIELDS}
    if isinstance(stored_fields, list) and stored_fields:
        fields: list[dict[str, Any]] = []
        seen_keys: set[str] = set()
        for idx, item in enumerate(stored_fields):
            if not isinstance(item, dict):
                continue
            key = str(item.get("key") or "").strip()
            if not key or key in seen_keys:
                continue
            seen_keys.add(key)
            label = str(item.get("label") or key).strip() or key
            petunjuk_no = str(item.get("petunjuk_no") or f"({idx + 5})").strip() or f"({idx + 5})"
            item_aliases = item.get("aliases")
            if isinstance(item_aliases, list):
                clean_aliases = [str(a).strip() for a in item_aliases if str(a).strip()]
            else:
                clean_aliases = list(aliases.get(key, DEFAULT_ALIASES.get(key, [label.lower()])))
            aliases[key] = clean_aliases
            fields.append(
                {
                    "key": key,
                    "petunjuk_no": petunjuk_no,
                    "default_col": int(item.get("default_col", idx)) if item.get("default_col") is not None else idx,
                    "label": label,
                    "required": bool(item.get("required", False)),
                    "aliases": clean_aliases,
                    "is_custom": bool(item.get("is_custom", key not in canonical_keys)),
                }
            )
        if fields:
            return fields, aliases

    # Default PMK 261/PMK.03/2016 ordered fields
    fields = []
    for idx, spec in enumerate(CANONICAL_FIELDS):
        key = spec["key"]
        clean_aliases = list(aliases.get(key, DEFAULT_ALIASES.get(key, [spec["label"].lower()])))
        aliases[key] = clean_aliases
        fields.append(
            {
                "key": key,
                "petunjuk_no": spec["petunjuk_no"],
                "default_col": idx,
                "label": spec["label"],
                "required": bool(spec["required"]),
                "aliases": clean_aliases,
                "is_custom": False,
            }
        )
    return fields, aliases


def detect_columns_and_start(
    grid: list[list[Any]],
    aliases: dict[str, list[str]],
    default_data_start_row: int = 8,
    fields: list[dict[str, Any]] | None = None,
) -> tuple[int, str, list[dict[str, Any]], list[dict[str, Any]]]:
    active_fields = fields if fields else CANONICAL_FIELDS
    row5 = grid[4] if len(grid) > 4 else []
    row6 = grid[5] if len(grid) > 5 else []
    row7 = grid[6] if len(grid) > 6 else []

    is_standard_exact = bool(active_fields) and all(
        int(spec.get("default_col", i)) < len(row7)
        and str(row7[int(spec.get("default_col", i))] or "").strip() == str(spec.get("petunjuk_no") or "").strip()
        for i, spec in enumerate(active_fields)
        if str(spec.get("petunjuk_no") or "").strip()
    )
    col14_hdr = f"{row5[14] if len(row5) > 14 else ''} {row6[14] if len(row6) > 14 else ''}".upper()
    is_legacy_27 = (
        not is_standard_exact
        and [f["key"] for f in active_fields] == [f["key"] for f in CANONICAL_FIELDS]
        and len(row7) >= 27
        and (len(row7) == 27 or not str(row7[27] or "").strip())
        and [str(row7[c] or "").strip() for c in range(27)] == [f"({i})" for i in range(5, 32)]
        and "HAK" not in col14_hdr
    )
    is_standard = is_standard_exact or is_legacy_27

    cfg_start = max(2, int(default_data_start_row or 8))
    header_top_idx, header_sub_idx = 4, 5
    data_start_row = cfg_start
    if not is_standard:
        for r in range(min(14, len(grid))):
            joined = " | ".join(str(v or "").upper() for v in grid[r])
            if ("AKTA" in joined and "TRANSAKSI" in joined) or ("PENJUAL" in joined and "PEMBELI" in joined):
                header_top_idx = r
                nxt = " | ".join(str(v or "").upper() for v in (grid[r + 1] if r + 1 < len(grid) else []))
                header_sub_idx = r + 1 if ("NAMA" in nxt or "NTPN" in nxt) else r
                idx_marker = str(grid[header_sub_idx + 1][0] or "").strip() if header_sub_idx + 1 < len(grid) and grid[header_sub_idx + 1] else ""
                auto_start = header_sub_idx + 3 if idx_marker.startswith("(") else header_sub_idx + 2
                data_start_row = max(auto_start, cfg_start) if cfg_start != 8 else auto_start
                break

    top_row = row5 if is_standard else (grid[header_top_idx] if header_top_idx < len(grid) else [])
    sub_row = row6 if is_standard else (grid[header_sub_idx] if header_sub_idx < len(grid) else [])
    sample_row = grid[data_start_row - 1] if data_start_row - 1 < len(grid) else []
    max_cols = min(40, max(len(top_row), len(sub_row), len(sample_row)))

    available_columns: list[dict[str, Any]] = []
    for c in range(max_cols):
        top_txt = str(top_row[c] or "").strip() if c < len(top_row) else ""
        sub_txt = str(sub_row[c] or "").strip() if c < len(sub_row) else ""
        idx_txt = str(row7[c] or "").strip() if is_standard and c < len(row7) else ""
        if top_txt and sub_txt and top_txt.upper() != sub_txt.upper():
            combined = f"{top_txt} > {sub_txt}"
        else:
            combined = top_txt or sub_txt or idx_txt
        sample_val = sample_row[c] if c < len(sample_row) else None
        if not combined and (sample_val is None or str(sample_val).strip() == ""):
            continue
        available_columns.append(
            {
                "col_index": c,
                "col_letter": get_column_letter(c + 1),
                "header_text": combined or f"Kolom {get_column_letter(c + 1)}",
                "sample_value": (
                    parse_date_iso(sample_val) or ""
                    if isinstance(sample_val, (datetime, date))
                    else (str(sample_val)[:36] if sample_val is not None else "")
                ),
            }
        )

    used_cols: set[int] = set()
    mappings: list[dict[str, Any]] = []
    all_exact = is_standard

    for idx, spec in enumerate(active_fields):
        key = spec["key"]
        def_col = int(spec.get("default_col", idx))
        if is_legacy_27:
            if key == "jenis_nomor_hak":
                mappings.append(
                    {
                        "canonical_key": key,
                        "petunjuk_no": spec["petunjuk_no"],
                        "label": spec["label"],
                        "required": spec["required"],
                        "excel_col_index": None,
                        "excel_col_letter": None,
                        "excel_header_raw": None,
                        "confidence": 0,
                        "match_mode": "UNMAPPED",
                    }
                )
                continue
            leg_col = def_col if def_col < 14 else def_col - 1
            avail = next((a for a in available_columns if a["col_index"] == leg_col), None)
            used_cols.add(leg_col)
            mappings.append(
                {
                    "canonical_key": key,
                    "petunjuk_no": f"({leg_col + 5})",
                    "label": spec["label"],
                    "required": spec["required"],
                    "excel_col_index": leg_col,
                    "excel_col_letter": get_column_letter(leg_col + 1),
                    "excel_header_raw": avail["header_text"] if avail else spec["label"],
                    "confidence": 100,
                    "match_mode": "EXACT",
                }
            )
            continue
        if is_standard_exact and def_col < len(row7) and str(row7[def_col] or "").strip() == spec["petunjuk_no"]:
            avail = next((a for a in available_columns if a["col_index"] == def_col), None)
            used_cols.add(def_col)
            mappings.append(
                {
                    "canonical_key": key,
                    "petunjuk_no": spec["petunjuk_no"],
                    "label": spec["label"],
                    "required": spec["required"],
                    "excel_col_index": def_col,
                    "excel_col_letter": get_column_letter(def_col + 1),
                    "excel_header_raw": avail["header_text"] if avail else spec["label"],
                    "confidence": 100,
                    "match_mode": "EXACT",
                }
            )
            continue

        all_exact = False
        best_col: dict[str, Any] | None = None
        best_score = 0
        for avail in available_columns:
            if avail["col_index"] in used_cols:
                continue
            norm_header = re.sub(r"\s+", " ", avail["header_text"].lower().replace(">", " ")).strip()
            for alias in aliases.get(key, [spec["label"]]):
                norm_alias = alias.lower().strip()
                score = 100 if norm_header == norm_alias else int(round(fuzz.ratio(norm_header, norm_alias)))
                if score > best_score:
                    best_score = score
                    best_col = avail

        if best_col and best_score >= 76:
            used_cols.add(best_col["col_index"])
            mappings.append(
                {
                    "canonical_key": key,
                    "petunjuk_no": spec["petunjuk_no"],
                    "label": spec["label"],
                    "required": spec["required"],
                    "excel_col_index": best_col["col_index"],
                    "excel_col_letter": best_col["col_letter"],
                    "excel_header_raw": best_col["header_text"],
                    "confidence": best_score,
                    "match_mode": "EXACT" if best_score == 100 else "FUZZY",
                }
            )
        else:
            mappings.append(
                {
                    "canonical_key": key,
                    "petunjuk_no": spec["petunjuk_no"],
                    "label": spec["label"],
                    "required": spec["required"],
                    "excel_col_index": None,
                    "excel_col_letter": None,
                    "excel_header_raw": None,
                    "confidence": 0,
                    "match_mode": "UNMAPPED",
                }
            )

    mapping_mode = "EXACT_TEMPLATE" if all_exact else "FUZZY_AUTO"
    return data_start_row, mapping_mode, mappings, available_columns


def extract_rows_with_mapping(
    grid: list[list[Any]],
    data_start_row: int,
    column_mappings: list[dict[str, Any]],
    nama_notaris: str,
    nik_notaris: str,
    period_month: int,
    period_year: int,
    pph_rate_pct: float,
    pph_tolerance_pct: float,
    ntpn_exempt_codes: list[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    col_of = {m["canonical_key"]: m["excel_col_index"] for m in column_mappings if m["excel_col_index"] is not None}
    issues: list[dict[str, Any]] = []

    if not nik_notaris.strip():
        issues.append(
            {
                "row_no": 0,
                "excel_row": 2,
                "field": "nik_notaris",
                "severity": "ERROR",
                "code": "MISSING_NIK_NOTARIS",
                "message": "NIK Notaris pada header laporan kosong.",
            }
        )
    elif not re.fullmatch(r"\d{16}", nik_notaris.strip()):
        issues.append(
            {
                "row_no": 0,
                "excel_row": 2,
                "field": "nik_notaris",
                "severity": "ERROR",
                "code": "INVALID_NIK_NOTARIS",
                "message": (
                    f'NIK Notaris "{nik_notaris.strip()}" tidak valid ({len(nik_notaris.strip())} karakter). '
                    "Wajib tepat 16 digit angka — perbaiki di kolom NIK Notaris sebelum menyimpan."
                ),
            }
        )

    for m in column_mappings:
        if m["required"] and m["excel_col_index"] is None:
            issues.append(
                {
                    "row_no": 0,
                    "excel_row": 5,
                    "field": m["canonical_key"],
                    "severity": "ERROR",
                    "code": "UNMAPPED_REQUIRED_COLUMN",
                    "message": f'Kolom wajib "{m["label"]}" {m["petunjuk_no"]} belum terpetakan.',
                }
            )

    def _cell(row: list[Any], key: str) -> Any:
        idx = col_of.get(key)
        if idx is None and key == "jenis_nomor_hak":
            for mk, midx in col_of.items():
                if "hak" in mk.lower():
                    idx = midx
                    break
        if idx is None or idx >= len(row):
            return None
        return row[idx]

    transactions: list[dict[str, Any]] = []
    start_idx = max(0, data_start_row - 1)
    exempt_set = {c.upper() for c in ntpn_exempt_codes}

    for r in range(start_idx, len(grid)):
        row = grid[r]
        excel_row = r + 1
        raw_no = _cell(row, "row_no")
        raw_no_akta = _cell(row, "no_akta")
        raw_penjual = _cell(row, "penjual_nama")
        raw_pembeli = _cell(row, "pembeli_nama")
        raw_nilai = _cell(row, "nilai_pengalihan")

        if not any(v is not None and str(v).strip() != "" for v in (raw_no_akta, raw_penjual, raw_pembeli, raw_nilai)):
            continue

        row_no_num = parse_number_id(raw_no)
        row_no = int(round(row_no_num)) if row_no_num is not None else len(transactions) + 1
        no_akta = str(raw_no_akta or "").strip()
        tgl_akta = parse_date_iso(_cell(row, "tgl_akta"))
        jenis_raw = str(_cell(row, "jenis_transaksi") or "").strip()
        jenis_code = normalize_jenis_transaksi(jenis_raw)
        penjual_nama = str(raw_penjual or "").strip()
        pembeli_nama = str(raw_pembeli or "").strip()
        nilai_pengalihan = parse_number_id(raw_nilai)

        if not no_akta:
            issues.append({"row_no": row_no, "excel_row": excel_row, "field": "no_akta", "severity": "ERROR", "code": "MISSING_NO_AKTA", "message": f"Baris {excel_row}: Nomor akta wajib diisi."})
        if not tgl_akta:
            issues.append({"row_no": row_no, "excel_row": excel_row, "field": "tgl_akta", "severity": "ERROR", "code": "INVALID_TGL_AKTA", "message": f"Baris {excel_row}: Tanggal akta kosong atau format tidak dikenali."})
        if not jenis_raw:
            issues.append({"row_no": row_no, "excel_row": excel_row, "field": "jenis_transaksi", "severity": "ERROR", "code": "MISSING_JENIS", "message": f"Baris {excel_row}: Jenis transaksi wajib diisi."})
        if not penjual_nama:
            issues.append({"row_no": row_no, "excel_row": excel_row, "field": "penjual_nama", "severity": "ERROR", "code": "MISSING_PENJUAL", "message": f"Baris {excel_row}: Nama pihak penjual wajib diisi."})
        if not pembeli_nama:
            issues.append({"row_no": row_no, "excel_row": excel_row, "field": "pembeli_nama", "severity": "ERROR", "code": "MISSING_PEMBELI", "message": f"Baris {excel_row}: Nama pihak pembeli wajib diisi."})
        if nilai_pengalihan is None or nilai_pengalihan < 0:
            issues.append({"row_no": row_no, "excel_row": excel_row, "field": "nilai_pengalihan", "severity": "ERROR", "code": "INVALID_NILAI_PENGALIHAN", "message": f"Baris {excel_row}: Nilai pengalihan wajib >= 0."})

        njop_tanah = parse_number_id(_cell(row, "njop_tanah")) or 0.0
        njop_bangunan = parse_number_id(_cell(row, "njop_bangunan")) or 0.0
        total_njop = njop_tanah + njop_bangunan
        safe_nilai = max(0.0, nilai_pengalihan or 0.0)
        ntpn_raw = _cell(row, "ntpn")
        ntpn = str(ntpn_raw).strip().upper() if ntpn_raw is not None and str(ntpn_raw).strip() else None
        jumlah_setoran = parse_number_id(_cell(row, "jumlah_setoran")) or 0.0
        tgl_penyetoran = parse_date_iso(_cell(row, "tgl_penyetoran"))

        flag_below_njop = total_njop > 0 and safe_nilai < total_njop
        flag_missing_ntpn = (ntpn is None) and (jenis_code not in exempt_set)
        tax_ratio_pct = round((jumlah_setoran / safe_nilai) * 100.0, 4) if (jumlah_setoran > 0 and safe_nilai > 0) else None
        flag_tax_mismatch = tax_ratio_pct is not None and abs(tax_ratio_pct - pph_rate_pct) > pph_tolerance_pct

        flag_out_of_period = False
        if tgl_akta:
            y_s, m_s, _ = tgl_akta.split("-")
            if int(y_s) != period_year or int(m_s) != period_month:
                flag_out_of_period = True

        if flag_below_njop:
            issues.append({"row_no": row_no, "excel_row": excel_row, "field": "nilai_pengalihan", "severity": "WARNING", "code": "ANOMALY_BELOW_NJOP", "message": f"Akta {no_akta or row_no}: Nilai pengalihan di bawah total NJOP."})
        if flag_missing_ntpn:
            issues.append({"row_no": row_no, "excel_row": excel_row, "field": "ntpn", "severity": "WARNING", "code": "ANOMALY_MISSING_NTPN", "message": f"Akta {no_akta or row_no}: Transaksi {jenis_raw} belum mencantumkan NTPN."})
        if flag_tax_mismatch and tax_ratio_pct is not None:
            issues.append({"row_no": row_no, "excel_row": excel_row, "field": "jumlah_setoran", "severity": "WARNING", "code": "ANOMALY_TAX_RATE", "message": f"Akta {no_akta or row_no}: Rasio setoran {tax_ratio_pct:.2f}% berbeda dari referensi {pph_rate_pct}%."})
        if flag_out_of_period:
            issues.append({"row_no": row_no, "excel_row": excel_row, "field": "tgl_akta", "severity": "WARNING", "code": "ANOMALY_OUT_OF_PERIOD", "message": f"Akta {no_akta or row_no}: Tanggal akta ({tgl_akta}) di luar periode {month_label(period_month)} {period_year}."})

        def _str_or_none(k: str) -> str | None:
            v = _cell(row, k)
            if v is None:
                return None
            s = str(v).strip()
            return s or None

        transactions.append(
            {
                "ppat_nama": nama_notaris or "PPAT Tanpa Nama",
                "ppat_nik": nik_notaris,
                "period_year": period_year,
                "period_month": period_month,
                "row_no": row_no,
                "no_akta": no_akta,
                "tgl_akta": tgl_akta or f"{period_year:04d}-{period_month:02d}-01",
                "jenis_transaksi": jenis_raw or JENIS_TRANSAKSI_LABELS[jenis_code],
                "jenis_transaksi_code": jenis_code,
                "penjual_nama": penjual_nama,
                "penjual_npwp_nik": clean_tax_id(_cell(row, "penjual_npwp_nik")),
                "penjual_alamat": _str_or_none("penjual_alamat"),
                "penjual_desa_kel": _str_or_none("penjual_desa_kel"),
                "penjual_kec": _str_or_none("penjual_kec"),
                "pembeli_nama": pembeli_nama,
                "pembeli_npwp_nik": clean_tax_id(_cell(row, "pembeli_npwp_nik")),
                "pembeli_alamat": _str_or_none("pembeli_alamat"),
                "pembeli_desa_kel": _str_or_none("pembeli_desa_kel"),
                "pembeli_kec": _str_or_none("pembeli_kec"),
                "objek_alamat": _str_or_none("objek_alamat"),
                "jenis_nomor_hak": _str_or_none("jenis_nomor_hak"),
                "objek_desa_kel": _str_or_none("objek_desa_kel"),
                "objek_kec": _str_or_none("objek_kec"),
                "luas_tanah_m2": parse_number_id(_cell(row, "luas_tanah_m2")) or 0.0,
                "luas_bangunan_m2": parse_number_id(_cell(row, "luas_bangunan_m2")) or 0.0,
                "nop": _str_or_none("nop"),
                "njop_tanah": njop_tanah,
                "njop_bangunan": njop_bangunan,
                "total_njop": total_njop,
                "nilai_pengalihan": safe_nilai,
                "ntpn": ntpn,
                "tgl_penyetoran": tgl_penyetoran,
                "jumlah_setoran": jumlah_setoran,
                "keterangan": _str_or_none("keterangan"),
                "tax_ratio_pct": tax_ratio_pct,
                "flag_below_njop": flag_below_njop,
                "flag_missing_ntpn": flag_missing_ntpn,
                "flag_tax_rate_mismatch": flag_tax_mismatch,
                "flag_out_of_period": flag_out_of_period,
                "has_anomaly": flag_below_njop or flag_missing_ntpn or flag_tax_mismatch or flag_out_of_period,
            }
        )

    if not transactions:
        issues.append(
            {
                "row_no": 0,
                "excel_row": data_start_row,
                "field": "row_no",
                "severity": "ERROR",
                "code": "EMPTY_DATASET",
                "message": "Tidak ditemukan baris transaksi akta pada lembar kerja ini.",
            }
        )

    return transactions, issues


def parse_workbook_bytes(
    data: bytes,
    preferred_sheet: str,
    aliases: dict[str, list[str]],
    pph_rate_pct: float,
    pph_tolerance_pct: float,
    ntpn_exempt_codes: list[str],
    default_data_start_row: int = 8,
    fields: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    guard_excel_zip_bomb(data)
    sheet_name, grid = load_resolved_grid(data, preferred_sheet)
    nama, nik, month, year = detect_metadata(grid)
    data_start_row, mapping_mode, mappings, available_cols = detect_columns_and_start(
        grid, aliases, default_data_start_row=default_data_start_row, fields=fields
    )
    txs, issues = extract_rows_with_mapping(
        grid=grid,
        data_start_row=data_start_row,
        column_mappings=mappings,
        nama_notaris=nama,
        nik_notaris=nik,
        period_month=month,
        period_year=year,
        pph_rate_pct=pph_rate_pct,
        pph_tolerance_pct=pph_tolerance_pct,
        ntpn_exempt_codes=ntpn_exempt_codes,
    )
    return {
        "sheet_name": sheet_name,
        "data_start_row": data_start_row,
        "raw_nama_notaris": nama,
        "raw_nik_notaris": nik,
        "period_month": month,
        "period_year": year,
        "mapping_mode": mapping_mode,
        "column_mappings": mappings,
        "available_columns": available_cols,
        "transactions": txs,
        "issues": issues,
    }


_INVALID_SHEET_CHARS_RE = re.compile(r"[:\\/?*\[\]\x00-\x1f]")


def make_excel_sheet_title(raw_name: str, used_lower: set[str]) -> str:
    cleaned = _INVALID_SHEET_CHARS_RE.sub(" ", (raw_name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" '") or "PPAT"
    base = cleaned[:31].rstrip(" '") or "PPAT"
    candidate = base
    seq = 2
    while candidate.casefold() in used_lower:
        suffix = f" ({seq})"
        prefix = base[: 31 - len(suffix)].rstrip(" '") or "PPAT"
        candidate = f"{prefix}{suffix}"
        seq += 1
    used_lower.add(candidate.casefold())
    return candidate


def _populate_pmk_sheet(
    ws: Any,
    nama_notaris: str,
    nik_notaris: str,
    period_month: int | None,
    period_year: int,
    rows: list[dict[str, Any]],
    period_label: str | None = None,
) -> None:
    """Populate a worksheet with PMK 261/PMK.03/2016 layout including JENIS DAN NOMOR HAK (columns A..AB)."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    thin = Side(style="thin", color="8FA3BD")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    font_bold = Font(name="Calibri", size=10, bold=True, color="000000")
    font_num_hdr = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    font_data = Font(name="Calibri", size=10, color="000000")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center", wrap_text=False)
    right = Alignment(horizontal="right", vertical="center", wrap_text=False)

    fill_blue_light = PatternFill("solid", fgColor="9CC2E5")
    fill_orange = PatternFill("solid", fgColor="F4B083")
    fill_green = PatternFill("solid", fgColor="A8D08D")
    fill_yellow = PatternFill("solid", fgColor="FFD965")
    fill_cyan = PatternFill("solid", fgColor="00B0F0")
    fill_num_hdr = PatternFill("solid", fgColor="2E75B5")

    bulan_text = period_label or (month_label(period_month) if period_month else "Semua Bulan")
    ws.append(["NAMA NOTARIS", None, nama_notaris])
    ws.append(["NIK NOTARIS", None, str(nik_notaris)])
    ws.append(["BULAN LAPORAN", None, bulan_text, None, "TAHUN LAPORAN", period_year])
    ws.append([])
    ws.append([
        "NO.", "AKTA", None, "JENIS TRANSAKSI",
        "IDENTITAS PENJUAL", None, None, None, None,
        "IDENTITAS PEMBELI", None, None, None, None,
        "JENIS DAN NOMOR HAK",
        "ALAMAT TANAH/BANGUNAN", "DESA/KEL TANAH BANGUNAN", "KEC TANAH BANGUNAN",
        "LUAS", None, "NOP", "NJOP", None, "NILAI PENGALIHAN",
        "BUKTI PENYETORAN", None, None, "KET",
    ])
    ws.append([
        None, "NO. AKTA", "TGL AKTA", None,
        "NAMA", "NPWP/NIK", "ALAMAT", "DESA/KEL", "KEC",
        "NAMA", "NPWP/NIK", "ALAMAT", "DESA/KEL", "KEC",
        None,
        None, None, None, "TANAH", "BANGUNAN", None,
        "TANAH", "BANGUNAN", None, "NTPN", "TGL PENYETORAN", "JUMLAH", None,
    ])
    ws.append([f"({i})" for i in range(5, 33)])

    merges = [
        "A1:B1", "C1:F1", "A2:B2", "C2:F2", "A3:B3", "C3:D3",
        "A5:A6", "B5:C5", "D5:D6", "E5:I5", "J5:N5",
        "O5:O6", "P5:P6", "Q5:Q6", "R5:R6", "S5:T5", "U5:U6",
        "V5:W5", "X5:X6", "Y5:AA5", "AB5:AB6",
    ]
    for rng in merges:
        ws.merge_cells(rng)

    # Style metadata rows 1..3
    for r_idx in (1, 2, 3):
        for c_idx in range(1, 7):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.fill = fill_blue_light
            cell.font = font_bold
            cell.border = border
            cell.alignment = left if c_idx in (1, 3, 6) else center
    ws["C2"].number_format = "@"

    # Style header rows 5..6 matching exact template color blocks
    for c_idx in range(1, 29):
        if c_idx <= 4:
            hdr_fill = fill_blue_light
        elif c_idx <= 9:
            hdr_fill = fill_orange
        elif c_idx <= 14:
            hdr_fill = fill_green
        elif c_idx <= 20:
            hdr_fill = fill_yellow
        else:
            hdr_fill = fill_cyan
        for r_idx in (5, 6):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.fill = hdr_fill
            cell.font = font_bold
            cell.alignment = center
            cell.border = border

    # Style column index row 7: (5)..(32)
    for c_idx in range(1, 29):
        cell = ws.cell(row=7, column=c_idx)
        cell.fill = fill_num_hdr
        cell.font = font_num_hdr
        cell.alignment = center
        cell.border = border

    ws.row_dimensions[5].height = 24
    ws.row_dimensions[6].height = 24
    ws.row_dimensions[7].height = 18

    text_cols = {2, 6, 11, 15, 21, 25}  # NO. AKTA, NPWP/NIK penjual & pembeli, JENIS & NO HAK, NOP, NTPN
    num_cols = {19, 20, 22, 23, 24, 27}  # LUAS, NJOP, NILAI PENGALIHAN, JUMLAH
    date_cols = {3, 26}  # TGL AKTA, TGL PENYETORAN

    for idx, r in enumerate(rows, start=1):
        row_vals = [
            idx,
            sanitize_spreadsheet_text(r["no_akta"]),
            sanitize_spreadsheet_text(r["tgl_akta"]),
            sanitize_spreadsheet_text(r["jenis_transaksi"]),
            sanitize_spreadsheet_text(r["penjual_nama"]),
            sanitize_spreadsheet_text(r["penjual_npwp_nik"] or ""),
            sanitize_spreadsheet_text(r["penjual_alamat"] or ""),
            sanitize_spreadsheet_text(r["penjual_desa_kel"] or ""),
            sanitize_spreadsheet_text(r["penjual_kec"] or ""),
            sanitize_spreadsheet_text(r["pembeli_nama"]),
            sanitize_spreadsheet_text(r["pembeli_npwp_nik"] or ""),
            sanitize_spreadsheet_text(r["pembeli_alamat"] or ""),
            sanitize_spreadsheet_text(r["pembeli_desa_kel"] or ""),
            sanitize_spreadsheet_text(r["pembeli_kec"] or ""),
            sanitize_spreadsheet_text(r.get("jenis_nomor_hak") or ""),
            sanitize_spreadsheet_text(r["objek_alamat"] or ""),
            sanitize_spreadsheet_text(r["objek_desa_kel"] or ""),
            sanitize_spreadsheet_text(r["objek_kec"] or ""),
            r["luas_tanah_m2"],
            r["luas_bangunan_m2"],
            sanitize_spreadsheet_text(r["nop"] or ""),
            r["njop_tanah"],
            r["njop_bangunan"],
            r["nilai_pengalihan"],
            sanitize_spreadsheet_text(r["ntpn"] or ""),
            sanitize_spreadsheet_text(r["tgl_penyetoran"] or ""),
            r["jumlah_setoran"],
            sanitize_spreadsheet_text(r["keterangan"] or ""),
        ]
        ws.append(row_vals)
        excel_row = 7 + idx
        for c_idx in range(1, 29):
            cell = ws.cell(row=excel_row, column=c_idx)
            cell.font = font_data
            cell.border = border
            if c_idx == 1:
                cell.alignment = center
                cell.number_format = "0"
            elif c_idx in num_cols:
                cell.alignment = right
                cell.number_format = "#,##0"
            elif c_idx in text_cols:
                cell.alignment = left
                cell.number_format = "@"
            elif c_idx in date_cols:
                cell.alignment = center
                cell.number_format = "@"
            else:
                cell.alignment = left

    widths = {
        "A": 6, "B": 16, "C": 13, "D": 18,
        "E": 24, "F": 20, "G": 28, "H": 16, "I": 16,
        "J": 24, "K": 20, "L": 28, "M": 16, "N": 16,
        "O": 24, "P": 28, "Q": 16, "R": 16, "S": 12, "T": 12,
        "U": 24, "V": 16, "W": 16, "X": 18, "Y": 20, "Z": 15, "AA": 16, "AB": 24,
    }
    for col_letter, width in widths.items():
        ws.column_dimensions[col_letter].width = width

    ws.freeze_panes = "A8"
    ws.auto_filter.ref = "A7:AB7"


def build_raw_excel_bytes(
    nama_notaris: str,
    nik_notaris: str,
    period_month: int | None,
    period_year: int,
    rows: list[dict[str, Any]],
) -> bytes:
    """Generate single-sheet PMK 261/PMK.03/2016 workbook (sheet 'Format')."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Format"
    _populate_pmk_sheet(ws, nama_notaris, nik_notaris, period_month, period_year, rows)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_ppat_sheets_excel_bytes(
    sheets: list[dict[str, Any]],
    period_month: int | None,
    period_year: int,
    period_label: str | None = None,
) -> bytes:
    """Generate multi-sheet PMK 261/PMK.03/2016 workbook split into one sheet per PPAT."""
    wb = openpyxl.Workbook()
    if not sheets:
        ws = wb.active
        ws.title = "Format"
        _populate_pmk_sheet(ws, "-", "-", period_month, period_year, [], period_label=period_label)
    else:
        used_titles: set[str] = set()
        for idx, item in enumerate(sheets):
            ws = wb.active if idx == 0 else wb.create_sheet()
            raw_title = str(item.get("sheet_title") or item.get("nama_notaris") or "PPAT")
            ws.title = make_excel_sheet_title(raw_title, used_titles)
            sheet_month = item.get("period_month", period_month)
            sheet_year = item.get("period_year", period_year)
            sheet_lbl = item.get("period_label", period_label)
            _populate_pmk_sheet(
                ws=ws,
                nama_notaris=str(item.get("nama_notaris") or "-"),
                nik_notaris=str(item.get("nik_notaris") or "-"),
                period_month=sheet_month,
                period_year=sheet_year,
                rows=list(item.get("rows") or []),
                period_label=sheet_lbl,
            )
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
