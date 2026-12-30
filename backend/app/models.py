from datetime import datetime, timezone
import json

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class JSONText(TypeDecorator):
    """Store JSON as LONGTEXT on MySQL/MariaDB (and Text on SQLite) for MariaDB < 10.2 compatibility."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name in ("mysql", "mariadb"):
            return dialect.type_descriptor(LONGTEXT())
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value, _dialect):
        if value is None:
            return None
        return json.dumps(value, ensure_ascii=False)

    def process_result_value(self, value, _dialect):
        if value is None or isinstance(value, (list, dict)):
            return value
        return json.loads(value)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Section(Base):
    __tablename__ = "sections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    section_type: Mapped[str] = mapped_column(String(20), nullable=False)  # PELAYANAN | PENGAWASAN | PKD
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    nip: Mapped[str | None] = mapped_column(String(30), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # PELAYANAN | PENGAWASAN | PKD
    section_id: Mapped[int | None] = mapped_column(ForeignKey("sections.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    section: Mapped[Section | None] = relationship("Section")


class ARMaster(Base):
    __tablename__ = "ar_master"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nip: Mapped[str | None] = mapped_column(String(30), unique=True, nullable=True, index=True)
    nama: Mapped[str] = mapped_column(String(150), nullable=False)
    section_id: Mapped[int | None] = mapped_column(ForeignKey("sections.id"), nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    section: Mapped[Section | None] = relationship("Section")
    user: Mapped[User | None] = relationship("User")


class WPMaster(Base):
    __tablename__ = "wp_master"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    npwp_nik: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    npwp16: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    nik: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    nama_wp: Mapped[str] = mapped_column(String(200), nullable=False)
    alamat: Mapped[str | None] = mapped_column(Text, nullable=True)
    kelurahan: Mapped[str | None] = mapped_column(String(120), nullable=True)
    kecamatan: Mapped[str | None] = mapped_column(String(120), nullable=True)
    kabupaten: Mapped[str | None] = mapped_column(String(60), nullable=True)
    status_wp: Mapped[str | None] = mapped_column(String(40), nullable=True)
    jenis_wp: Mapped[str | None] = mapped_column(String(40), nullable=True)
    nip_ar_raw: Mapped[str | None] = mapped_column(String(30), nullable=True)
    nama_ar_raw: Mapped[str | None] = mapped_column(String(150), nullable=True)
    assigned_section_id: Mapped[int | None] = mapped_column(ForeignKey("sections.id"), nullable=True, index=True)
    assigned_ar_id: Mapped[int | None] = mapped_column(ForeignKey("ar_master.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    assigned_section: Mapped[Section | None] = relationship("Section")
    assigned_ar: Mapped[ARMaster | None] = relationship("ARMaster")


class PPATMaster(Base):
    __tablename__ = "ppat_master"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nik_notaris: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    nama_notaris: Mapped[str] = mapped_column(String(200), nullable=False)
    wilayah_kerja: Mapped[str] = mapped_column(String(200), default="Kab. Tanah Bumbu / Kotabaru", nullable=False)
    kabupaten: Mapped[str | None] = mapped_column(String(60), nullable=True)
    assigned_section_id: Mapped[int | None] = mapped_column(ForeignKey("sections.id"), nullable=True, index=True)
    assigned_ar_id: Mapped[int | None] = mapped_column(ForeignKey("ar_master.id"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="UNASSIGNED", nullable=False)  # UNASSIGNED | ASSIGNED | INACTIVE
    auto_created: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    assigned_section: Mapped[Section | None] = relationship("Section")
    assigned_ar: Mapped[ARMaster | None] = relationship("ARMaster")


class PPATAssignmentHistory(Base):
    __tablename__ = "ppat_assignment_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ppat_id: Mapped[int] = mapped_column(ForeignKey("ppat_master.id", ondelete="CASCADE"), nullable=False, index=True)
    from_section_id: Mapped[int | None] = mapped_column(ForeignKey("sections.id"), nullable=True)
    to_section_id: Mapped[int | None] = mapped_column(ForeignKey("sections.id"), nullable=True)
    assigned_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    from_section: Mapped[Section | None] = relationship("Section", foreign_keys=[from_section_id])
    to_section: Mapped[Section | None] = relationship("Section", foreign_keys=[to_section_id])
    assigner: Mapped[User] = relationship("User")


class MappingTemplate(Base):
    __tablename__ = "mapping_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    sheet_name: Mapped[str] = mapped_column(String(80), default="Format", nullable=False)
    header_row_index: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    data_start_row: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    pph_rate_pct: Mapped[float] = mapped_column(Numeric(6, 3), default=2.5, nullable=False)
    pph_tolerance_pct: Mapped[float] = mapped_column(Numeric(6, 3), default=0.05, nullable=False)
    ntpn_exempt_codes_json: Mapped[list] = mapped_column(JSONText, default=lambda: ["APHT", "WARIS"], nullable=False)
    column_map_json: Mapped[dict] = mapped_column(JSONText, default=dict, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    updater: Mapped[User | None] = relationship("User")


class ReportBatch(Base):
    __tablename__ = "report_batches"
    __table_args__ = (
        UniqueConstraint("ppat_id", "period_year", "period_month", "version_no", name="uq_batch_ppat_period_ver"),
        Index("ix_batch_period_active", "ppat_id", "period_year", "period_month", "is_active_version"),
        Index("ix_batch_uploaded_at", "uploaded_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ppat_id: Mapped[int | None] = mapped_column(ForeignKey("ppat_master.id"), nullable=True, index=True)
    period_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    period_month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active_version: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    replaces_batch_id: Mapped[int | None] = mapped_column(ForeignKey("report_batches.id"), nullable=True)
    duplicate_sha256_batch_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    letter_pdf_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    letter_pdf_stored_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    letter_pdf_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    letter_pdf_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    manual_jenis_counts_json: Mapped[dict | None] = mapped_column(JSONText, nullable=True)

    status: Mapped[str] = mapped_column(String(20), default="STAGING", nullable=False)  # STAGING | COMMITTED | CANCELLED | FAILED
    mapping_mode: Mapped[str] = mapped_column(String(24), default="EXACT_TEMPLATE", nullable=False)
    sheet_name: Mapped[str] = mapped_column(String(80), default="Format", nullable=False)
    data_start_row: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    mapping_snapshot_json: Mapped[list] = mapped_column(JSONText, default=list, nullable=False)
    available_columns_json: Mapped[list] = mapped_column(JSONText, default=list, nullable=False)
    issues_json: Mapped[list] = mapped_column(JSONText, default=list, nullable=False)

    raw_nama_notaris: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    raw_nik_notaris: Mapped[str] = mapped_column(String(30), default="", nullable=False)
    is_new_ppat: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    total_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    valid_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    warning_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    anomaly_below_njop: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    anomaly_missing_ntpn: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    anomaly_tax_mismatch: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    anomaly_out_of_period: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    total_nilai_pengalihan: Mapped[float] = mapped_column(Numeric(20, 2), default=0, nullable=False)
    total_njop: Mapped[float] = mapped_column(Numeric(20, 2), default=0, nullable=False)
    total_setoran: Mapped[float] = mapped_column(Numeric(20, 2), default=0, nullable=False)

    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    ppat: Mapped[PPATMaster | None] = relationship("PPATMaster")
    uploader: Mapped[User] = relationship("User")


class PPATTransaction(Base):
    __tablename__ = "ppat_transactions"
    __table_args__ = (
        Index("ix_tx_active_period", "is_active_version", "period_year", "period_month"),
        Index("ix_tx_ppat_active_period", "ppat_id", "is_active_version", "period_year", "period_month"),
        Index("ix_tx_tgl_akta", "tgl_akta"),
        Index("ix_tx_has_anomaly", "has_anomaly"),
        Index("ix_tx_jenis", "jenis_transaksi_code"),
        Index("ix_tx_objek_kec", "objek_kec"),
        Index("ix_tx_ntpn", "ntpn"),
        Index("ix_tx_nop", "nop"),
        Index("ix_tx_anomalies", "flag_below_njop", "flag_missing_ntpn", "flag_tax_rate_mismatch"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("report_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    ppat_id: Mapped[int] = mapped_column(ForeignKey("ppat_master.id"), nullable=False, index=True)
    period_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    period_month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active_version: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    row_no: Mapped[int] = mapped_column(Integer, nullable=False)
    no_akta: Mapped[str] = mapped_column(String(100), nullable=False)
    tgl_akta: Mapped[str] = mapped_column(String(10), nullable=False)  # ISO YYYY-MM-DD
    jenis_transaksi: Mapped[str] = mapped_column(String(100), nullable=False)
    jenis_transaksi_code: Mapped[str] = mapped_column(String(30), nullable=False)

    penjual_nama: Mapped[str] = mapped_column(String(255), nullable=False)
    penjual_npwp_nik: Mapped[str | None] = mapped_column(String(32), nullable=True)
    penjual_alamat: Mapped[str | None] = mapped_column(Text, nullable=True)
    penjual_desa_kel: Mapped[str | None] = mapped_column(String(120), nullable=True)
    penjual_kec: Mapped[str | None] = mapped_column(String(120), nullable=True)

    pembeli_nama: Mapped[str] = mapped_column(String(255), nullable=False)
    pembeli_npwp_nik: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pembeli_alamat: Mapped[str | None] = mapped_column(Text, nullable=True)
    pembeli_desa_kel: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pembeli_kec: Mapped[str | None] = mapped_column(String(120), nullable=True)

    objek_alamat: Mapped[str | None] = mapped_column(Text, nullable=True)
    jenis_nomor_hak: Mapped[str | None] = mapped_column(String(160), nullable=True)
    objek_desa_kel: Mapped[str | None] = mapped_column(String(120), nullable=True)
    objek_kec: Mapped[str | None] = mapped_column(String(120), nullable=True)
    luas_tanah_m2: Mapped[float] = mapped_column(Numeric(14, 2), default=0, nullable=False)
    luas_bangunan_m2: Mapped[float] = mapped_column(Numeric(14, 2), default=0, nullable=False)
    nop: Mapped[str | None] = mapped_column(String(40), nullable=True)
    njop_tanah: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    njop_bangunan: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    total_njop: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    nilai_pengalihan: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)

    ntpn: Mapped[str | None] = mapped_column(String(40), nullable=True)
    tgl_penyetoran: Mapped[str | None] = mapped_column(String(10), nullable=True)
    jumlah_setoran: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    keterangan: Mapped[str | None] = mapped_column(Text, nullable=True)

    tax_ratio_pct: Mapped[float | None] = mapped_column(Numeric(8, 4), nullable=True)
    flag_below_njop: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    flag_missing_ntpn: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    flag_tax_rate_mismatch: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    flag_out_of_period: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_anomaly: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    ppat: Mapped[PPATMaster] = relationship("PPATMaster")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    user_role: Mapped[str] = mapped_column(String(20), nullable=False)
    action: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(50), nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    ip_address: Mapped[str] = mapped_column(String(45), default="127.0.0.1", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    user: Mapped[User] = relationship("User")
