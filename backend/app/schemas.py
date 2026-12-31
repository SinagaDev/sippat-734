from typing import Any, Literal

from pydantic import BaseModel, Field

UserRole = Literal["PELAYANAN", "PENGAWASAN", "PKD"]
SectionType = Literal["PELAYANAN", "PENGAWASAN", "PKD"]
PPATStatus = Literal["UNASSIGNED", "ASSIGNED", "INACTIVE"]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)


class SectionOut(BaseModel):
    id: int
    code: str
    name: str
    section_type: SectionType
    is_active: bool
    updated_at: str


class SectionSaveRequest(BaseModel):
    id: int | None = None
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=120)
    section_type: SectionType
    is_active: bool = True


class UserOut(BaseModel):
    id: int
    username: str
    full_name: str
    nip: str | None = None
    role: UserRole
    section_id: int | None = None
    section_name: str | None = None
    is_active: bool
    last_login_at: str | None = None


class UserSaveRequest(BaseModel):
    id: int | None = None
    username: str = Field(min_length=1, max_length=64)
    full_name: str = Field(min_length=1, max_length=150)
    nip: str = ""
    role: UserRole
    section_id: int | None = None
    password: str | None = None
    is_active: bool = True


class ARSaveRequest(BaseModel):
    nip: str | None = None
    nama: str = Field(min_length=1, max_length=150)
    section_id: int | None = None
    user_id: int | None = None
    is_active: bool = True


class WPSaveRequest(BaseModel):
    npwp_nik: str = Field(min_length=1, max_length=32)
    npwp16: str | None = None
    nik: str | None = None
    nama_wp: str = Field(min_length=1, max_length=200)
    alamat: str | None = None
    kelurahan: str | None = None
    kecamatan: str | None = None
    kabupaten: str | None = None
    status_wp: str | None = None
    jenis_wp: str | None = None
    assigned_section_id: int | None = None
    assigned_ar_id: int | None = None


class WPUpdateRequest(BaseModel):
    npwp16: str | None = None
    nik: str | None = None
    nama_wp: str | None = None
    alamat: str | None = None
    kelurahan: str | None = None
    kecamatan: str | None = None
    kabupaten: str | None = None
    status_wp: str | None = None
    jenis_wp: str | None = None
    assigned_section_id: int | None = None
    assigned_ar_id: int | None = None


class WPBulkAssignRequest(BaseModel):
    wp_ids: list[int]
    assigned_section_id: int | None = None
    assigned_ar_id: int | None = None


class BatchUpdateRequest(BaseModel):
    ppat_id: int | None = None
    period_year: int | None = Field(default=None, ge=2000, le=2100)
    period_month: int | None = Field(default=None, ge=1, le=12)
    nama_notaris: str | None = None
    nik_notaris: str | None = None
    manual_jenis_counts: dict[str, int] | None = None


class TransactionUpdateRequest(BaseModel):
    no_akta: str | None = None
    tgl_akta: str | None = None
    jenis_transaksi_code: str | None = None
    jenis_transaksi: str | None = None
    penjual_nama: str | None = None
    penjual_npwp_nik: str | None = None
    pembeli_nama: str | None = None
    pembeli_npwp_nik: str | None = None
    jenis_nomor_hak: str | None = None
    objek_alamat: str | None = None
    objek_desa_kel: str | None = None
    objek_kec: str | None = None
    luas_tanah_m2: float | None = Field(default=None, ge=0)
    luas_bangunan_m2: float | None = Field(default=None, ge=0)
    nop: str | None = None
    njop_tanah: float | None = Field(default=None, ge=0)
    njop_bangunan: float | None = Field(default=None, ge=0)
    nilai_pengalihan: float | None = Field(default=None, ge=0)
    ntpn: str | None = None
    tgl_penyetoran: str | None = None
    jumlah_setoran: float | None = Field(default=None, ge=0)
    keterangan: str | None = None


class PPATOut(BaseModel):
    id: int
    nik_notaris: str
    nama_notaris: str
    wilayah_kerja: str
    kabupaten: str | None = None
    assigned_section_id: int | None = None
    assigned_section_name: str | None = None
    assigned_ar_id: int | None = None
    assigned_ar_name: str | None = None
    status: PPATStatus
    auto_created: bool
    active_batches_count: int = 0
    total_akta_ytd: int = 0
    total_nilai_ytd: float = 0
    last_reported_period: str | None = None
    updated_at: str


class PPATCreateRequest(BaseModel):
    nik_notaris: str
    nama_notaris: str
    wilayah_kerja: str = "Kab. Tanah Bumbu / Kotabaru"
    kabupaten: str | None = None
    assigned_section_id: int | None = None
    assigned_ar_id: int | None = None


class PPATUpdateRequest(BaseModel):
    nama_notaris: str | None = None
    wilayah_kerja: str | None = None
    kabupaten: str | None = None
    assigned_ar_id: int | None = None
    status: PPATStatus | None = None


class PPATAssignRequest(BaseModel):
    ppat_ids: list[int] | None = None
    section_id: int | None = None
    assigned_ar_id: int | None = None
    kabupaten: str | None = None
    reason: str = ""


class PPATAssignmentHistoryOut(BaseModel):
    id: int
    ppat_id: int
    from_section_id: int | None = None
    from_section_name: str | None = None
    to_section_id: int | None = None
    to_section_name: str | None = None
    assigned_by_name: str
    reason: str
    assigned_at: str


class MappingFieldDef(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    petunjuk_no: str = Field(min_length=1, max_length=16)
    label: str = Field(min_length=1, max_length=120)
    required: bool = False
    default_col: int = Field(default=0, ge=0, le=99)
    aliases: list[str] = Field(default_factory=list)
    is_custom: bool = False


class MappingTemplateOut(BaseModel):
    id: int
    name: str
    sheet_name: str
    header_row_index: int
    data_start_row: int
    pph_rate_pct: float
    pph_tolerance_pct: float
    ntpn_exempt_codes: list[str]
    aliases: dict[str, list[str]]
    fields: list[MappingFieldDef] = Field(default_factory=list)
    updated_by_name: str
    updated_at: str


class MappingTemplateUpdateRequest(BaseModel):
    sheet_name: str | None = None
    data_start_row: int | None = None
    pph_rate_pct: float | None = None
    pph_tolerance_pct: float | None = None
    ntpn_exempt_codes: list[str] | None = None
    aliases: dict[str, list[str]] | None = None
    fields: list[MappingFieldDef] | None = None


class UploadRemapRequest(BaseModel):
    nik_notaris: str | None = None
    nama_notaris: str | None = None
    period_month: int | None = Field(default=None, ge=1, le=12)
    period_year: int | None = Field(default=None, ge=2000, le=2100)
    data_start_row: int | None = Field(default=None, ge=2, le=100)
    column_overrides: dict[str, int | None] | None = None


class ReportBatchOut(BaseModel):
    id: int
    ppat_id: int | None = None
    nik_notaris: str
    nama_notaris: str
    is_new_ppat: bool
    assigned_section_id: int | None = None
    assigned_section_name: str | None = None
    period_year: int
    period_month: int
    version_no: int
    is_active_version: bool
    replaces_batch_id: int | None = None
    duplicate_sha256_batch_id: int | None = None
    original_filename: str
    file_size_bytes: int
    file_sha256: str
    letter_pdf_filename: str | None = None
    letter_pdf_size_bytes: int | None = None
    letter_pdf_sha256: str | None = None
    status: str
    mapping_mode: str
    sheet_name: str
    data_start_row: int
    column_mappings: list[dict[str, Any]]
    available_columns: list[dict[str, Any]]
    issues: list[dict[str, Any]]
    total_rows: int
    valid_rows: int
    warning_count: int
    error_count: int
    anomaly_below_njop: int
    anomaly_missing_ntpn: int
    anomaly_tax_mismatch: int
    anomaly_out_of_period: int
    total_nilai_pengalihan: float
    total_njop: float
    total_setoran: float
    uploaded_by: int
    uploaded_by_name: str
    uploaded_at: str
    committed_at: str | None = None


class TransactionOut(BaseModel):
    id: int
    batch_id: int
    ppat_id: int
    ppat_nama: str
    ppat_nik: str
    section_id: int | None = None
    section_name: str | None = None
    period_year: int
    period_month: int
    version_no: int
    is_active_version: bool
    row_no: int
    no_akta: str
    tgl_akta: str
    jenis_transaksi: str
    jenis_transaksi_code: str
    penjual_nama: str
    penjual_npwp_nik: str | None = None
    penjual_alamat: str | None = None
    penjual_desa_kel: str | None = None
    penjual_kec: str | None = None
    pembeli_nama: str
    pembeli_npwp_nik: str | None = None
    pembeli_alamat: str | None = None
    pembeli_desa_kel: str | None = None
    pembeli_kec: str | None = None
    objek_alamat: str | None = None
    jenis_nomor_hak: str | None = None
    objek_desa_kel: str | None = None
    objek_kec: str | None = None
    luas_tanah_m2: float
    luas_bangunan_m2: float
    nop: str | None = None
    njop_tanah: float
    njop_bangunan: float
    total_njop: float
    nilai_pengalihan: float
    ntpn: str | None = None
    tgl_penyetoran: str | None = None
    jumlah_setoran: float
    keterangan: str | None = None
    tax_ratio_pct: float | None = None
    flag_below_njop: bool
    flag_missing_ntpn: bool
    flag_tax_rate_mismatch: bool
    flag_out_of_period: bool
    has_anomaly: bool


class AuditLogOut(BaseModel):
    id: int
    user_id: int
    user_name: str
    user_role: UserRole
    action: str
    target_type: str
    target_id: str
    summary: str
    ip_address: str
    created_at: str


class PreviewUploadResponse(BaseModel):
    batch: ReportBatchOut
    previewRows: list[dict[str, Any]]


class BootstrapResponse(BaseModel):
    user: UserOut
    template: MappingTemplateOut
    sections: list[SectionOut]
    users: list[UserOut]
    ppats: list[PPATOut]
    assignment_history: list[PPATAssignmentHistoryOut]
    batches: list[ReportBatchOut]
    transactions: list[TransactionOut]
    audit_logs: list[AuditLogOut]
