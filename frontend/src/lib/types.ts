export type UserRole = 'PELAYANAN' | 'PENGAWASAN' | 'PKD';
export type SectionType = 'PELAYANAN' | 'PENGAWASAN' | 'PKD';
export type PPATStatus = 'UNASSIGNED' | 'ASSIGNED' | 'INACTIVE';
export type BatchStatus = 'STAGING' | 'COMMITTED' | 'CANCELLED' | 'FAILED';
export type MappingMode = 'EXACT_TEMPLATE' | 'FUZZY_AUTO' | 'MANUAL_REMAP' | 'PDF_ONLY';
export type ColumnMatchMode = 'EXACT' | 'FUZZY' | 'MANUAL' | 'UNMAPPED';

export type CanonicalFieldKey =
	| 'row_no'
	| 'no_akta'
	| 'tgl_akta'
	| 'jenis_transaksi'
	| 'penjual_nama'
	| 'penjual_npwp_nik'
	| 'penjual_alamat'
	| 'penjual_desa_kel'
	| 'penjual_kec'
	| 'pembeli_nama'
	| 'pembeli_npwp_nik'
	| 'pembeli_alamat'
	| 'pembeli_desa_kel'
	| 'pembeli_kec'
	| 'jenis_nomor_hak'
	| 'objek_alamat'
	| 'objek_desa_kel'
	| 'objek_kec'
	| 'luas_tanah_m2'
	| 'luas_bangunan_m2'
	| 'nop'
	| 'njop_tanah'
	| 'njop_bangunan'
	| 'nilai_pengalihan'
	| 'ntpn'
	| 'tgl_penyetoran'
	| 'jumlah_setoran'
	| 'keterangan';

export type JenisTransaksiCode =
	| 'PENJUALAN'
	| 'TUKAR_MENUKAR'
	| 'PELEPASAN_HAK'
	| 'PENYERAHAN_HAK'
	| 'LELANG'
	| 'HIBAH'
	| 'WARIS'
	| 'APHT'
	| 'SEWA'
	| 'PENGALIHAN_SAHAM'
	| 'LAINNYA';

export interface Section {
	id: number;
	code: string;
	name: string;
	section_type: SectionType;
	is_active: boolean;
	updated_at: string;
}

export interface UserAccount {
	id: number;
	username: string;
	full_name: string;
	nip: string | null;
	role: UserRole;
	section_id: number | null;
	section_name: string | null;
	is_active: boolean;
	last_login_at: string | null;
}

export interface ARRecord {
	id: number;
	nip: string | null;
	nama: string;
	section_id: number | null;
	section_name: string | null;
	user_id?: number | null;
	user_username?: string | null;
	user_full_name?: string | null;
	is_active: boolean;
	updated_at: string;
}

export interface WPRecord {
	id: number;
	npwp_nik: string;
	npwp16?: string | null;
	nik?: string | null;
	nama_wp: string;
	alamat: string | null;
	kelurahan?: string | null;
	kecamatan?: string | null;
	kabupaten: string | null;
	status_wp?: string | null;
	jenis_wp?: string | null;
	nip_ar_raw?: string | null;
	nama_ar_raw?: string | null;
	assigned_section_id: number | null;
	assigned_section_name: string | null;
	assigned_ar_id: number | null;
	assigned_ar_name: string | null;
	updated_at: string;
}

export interface PPATRecord {
	id: number;
	nik_notaris: string;
	nama_notaris: string;
	wilayah_kerja: string;
	kabupaten?: string | null;
	assigned_section_id: number | null;
	assigned_section_name: string | null;
	assigned_ar_id?: number | null;
	assigned_ar_name?: string | null;
	status: PPATStatus;
	auto_created: boolean;
	active_batches_count: number;
	total_akta_ytd: number;
	total_nilai_ytd: number;
	last_reported_period: string | null;
	updated_at: string;
}

export interface PPATAssignmentHistory {
	id: number;
	ppat_id: number;
	from_section_id: number | null;
	from_section_name: string | null;
	to_section_id: number | null;
	to_section_name: string | null;
	assigned_by_name: string;
	reason: string;
	assigned_at: string;
}

export interface ColumnMappingEntry {
	canonical_key: CanonicalFieldKey | (string & {});
	petunjuk_no: string;
	label: string;
	required: boolean;
	excel_col_index: number | null;
	excel_col_letter: string | null;
	excel_header_raw: string | null;
	confidence: number;
	match_mode: ColumnMatchMode;
}

export interface AvailableExcelColumn {
	col_index: number;
	col_letter: string;
	header_text: string;
	sample_value: string;
}

export interface ValidationIssue {
	row_no: number;
	excel_row: number;
	field: string;
	severity: 'ERROR' | 'WARNING';
	code: string;
	message: string;
}

export interface ReportBatch {
	id: number;
	ppat_id: number | null;
	nik_notaris: string;
	nama_notaris: string;
	is_new_ppat: boolean;
	assigned_section_id: number | null;
	assigned_section_name: string | null;
	period_year: number;
	period_month: number;
	version_no: number;
	is_active_version: boolean;
	replaces_batch_id: number | null;
	duplicate_sha256_batch_id: number | null;
	original_filename: string;
	has_excel?: boolean;
	file_size_bytes: number;
	file_sha256: string;
	letter_pdf_filename?: string | null;
	letter_pdf_size_bytes?: number | null;
	letter_pdf_sha256?: string | null;
	manual_jenis_counts?: Record<string, number>;
	status: BatchStatus;
	mapping_mode: MappingMode;
	sheet_name: string;
	data_start_row: number;
	column_mappings: ColumnMappingEntry[];
	available_columns: AvailableExcelColumn[];
	issues: ValidationIssue[];
	total_rows: number;
	valid_rows: number;
	warning_count: number;
	error_count: number;
	anomaly_below_njop: number;
	anomaly_missing_ntpn: number;
	anomaly_tax_mismatch: number;
	anomaly_out_of_period: number;
	total_nilai_pengalihan: number;
	total_njop: number;
	total_setoran: number;
	uploaded_by: number;
	uploaded_by_name: string;
	uploaded_at: string;
	committed_at: string | null;
}

export interface PPATTransaction {
	id: number;
	batch_id: number;
	ppat_id: number;
	ppat_nama: string;
	ppat_nik: string;
	section_id: number | null;
	section_name: string | null;
	period_year: number;
	period_month: number;
	version_no: number;
	is_active_version: boolean;
	row_no: number;
	no_akta: string;
	tgl_akta: string;
	jenis_transaksi: string;
	jenis_transaksi_code: JenisTransaksiCode;
	penjual_nama: string;
	penjual_npwp_nik: string | null;
	penjual_alamat: string | null;
	penjual_desa_kel: string | null;
	penjual_kec: string | null;
	pembeli_nama: string;
	pembeli_npwp_nik: string | null;
	pembeli_alamat: string | null;
	pembeli_desa_kel: string | null;
	pembeli_kec: string | null;
	objek_alamat: string | null;
	jenis_nomor_hak?: string | null;
	objek_desa_kel: string | null;
	objek_kec: string | null;
	luas_tanah_m2: number;
	luas_bangunan_m2: number;
	nop: string | null;
	njop_tanah: number;
	njop_bangunan: number;
	total_njop: number;
	nilai_pengalihan: number;
	ntpn: string | null;
	tgl_penyetoran: string | null;
	jumlah_setoran: number;
	keterangan: string | null;
	tax_ratio_pct: number | null;
	flag_below_njop: boolean;
	flag_missing_ntpn: boolean;
	flag_tax_rate_mismatch: boolean;
	flag_out_of_period: boolean;
	has_anomaly: boolean;
}

export interface MappingFieldDef {
	key: string;
	petunjuk_no: string;
	label: string;
	required: boolean;
	default_col: number;
	aliases: string[];
	is_custom?: boolean;
}

export interface MappingTemplate {
	id: number;
	name: string;
	sheet_name: string;
	header_row_index: number;
	data_start_row: number;
	pph_rate_pct: number;
	pph_tolerance_pct: number;
	ntpn_exempt_codes: JenisTransaksiCode[];
	aliases: Record<string, string[]>;
	fields?: MappingFieldDef[];
	updated_by_name: string;
	updated_at: string;
}

export interface AuditLogEntry {
	id: number;
	user_id: number;
	user_name: string;
	user_role: UserRole;
	action: string;
	target_type: string;
	target_id: string;
	summary: string;
	ip_address: string;
	created_at: string;
}

export type SectionKey = number | 'UNASSIGNED';

export interface MultiSelectOption<T extends string | number> {
	value: T;
	label: string;
	sublabel?: string;
}

export type AnomalyFilterType = 'ALL_ANOMALY' | 'BELOW_NJOP' | 'MISSING_NTPN' | 'TAX_MISMATCH' | 'OUT_OF_PERIOD' | 'CLEAN';

export interface DashboardFilter {
	year: number;
	month: number | null; // null = full year
	months?: number[];
	section_ids?: SectionKey[];
	ppat_id?: number | null;
	ppat_ids?: number[];
	ar_ids?: number[];
	jenis_transaksi_code?: JenisTransaksiCode | null;
	jenis_codes?: JenisTransaksiCode[];
	objek_kec?: string | null;
	objek_kecs?: string[];
	objek_desa_kel?: string | null;
	objek_desa_kels?: string[];
	anomaly_type?: AnomalyFilterType | null;
	anomaly_types?: AnomalyFilterType[];
	date_from?: string | null;
	date_to?: string | null;
	min_nilai?: number | null;
	max_nilai?: number | null;
	tx_ids?: number[];
	search?: string;
}

export interface DashboardSummary {
	scope_label: string;
	period_label: string;
	total_akta: number;
	total_nilai_pengalihan: number;
	total_njop: number;
	total_setoran: number;
	ppat_total_scoped: number;
	ppat_reported_scoped: number;
	ppat_unassigned_count: number;
	total_anomalies: number;
	anomaly_below_njop: number;
	anomaly_missing_ntpn: number;
	anomaly_tax_mismatch: number;
	anomaly_out_of_period: number;
	prior_period_akta: number | null;
	prior_period_nilai: number | null;
	prior_period_setoran: number | null;
	finding_headline: string;
	last_updated_at: string;
}

export interface MonthlyTrendPoint {
	month: number;
	month_short: string;
	akta_count: number;
	nilai_pengalihan: number;
	total_njop: number;
	total_setoran: number;
	anomaly_count: number;
}

export interface BreakdownItem {
	key: string;
	label: string;
	sublabel?: string;
	akta_count: number;
	nilai_pengalihan: number;
	total_njop: number;
	total_setoran: number;
	anomaly_count: number;
	share_pct: number;
}

export interface ComplianceMonthCell {
	month: number;
	status: 'REPORTED' | 'MISSING';
	batch_id: number | null;
	version_no: number | null;
	akta_count: number;
	anomaly_count: number;
	nilai_pengalihan?: number;
	total_setoran?: number;
}

export interface JenisBreakdownItem {
	code: string;
	label: string;
	count: number;
	nilai_pengalihan?: number;
	total_setoran?: number;
}

export interface ComplianceRow {
	ppat_id: number;
	nik_notaris: string;
	nama_notaris: string;
	section_name: string | null;
	ar_name?: string | null;
	kabupaten?: string | null;
	reported_months: number;
	total_akta_year?: number;
	total_nilai_pengalihan?: number;
	total_setoran?: number;
	jenis_breakdown?: JenisBreakdownItem[];
	months: ComplianceMonthCell[];
}

export interface TransactionListResponse {
	items: PPATTransaction[];
	total: number;
	page: number;
	page_size: number;
	sum_nilai_pengalihan: number;
	sum_total_njop: number;
	sum_setoran: number;
}
