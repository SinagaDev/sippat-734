import { browser } from '$app/environment';
import { env } from '$env/dynamic/public';
import {
	buildRawTemplateWorkbookBlob,
	computeSha256Hex,
	DEFAULT_MAPPING_TEMPLATE,
	exportTransactionsToCsv,
	exportTransactionsToXlsx,
	extractRowsWithMapping,
	JENIS_TRANSAKSI_LABELS,
	parseExcelWorkbook,
	triggerDownload
} from '$lib/excel-engine';
import { colIndexToLetter, MONTH_SHORT_ID, monthLabel, periodLabel } from '$lib/format';
import { createInitialSeedDatabase, type SeedDatabase } from '$lib/seed-data';
import type {
	ARRecord,
	AuditLogEntry,
	BreakdownItem,
	CanonicalFieldKey,
	ColumnMappingEntry,
	ComplianceRow,
	DashboardFilter,
	DashboardSummary,
	MappingTemplate,
	MonthlyTrendPoint,
	PPATAssignmentHistory,
	PPATRecord,
	PPATStatus,
	PPATTransaction,
	ReportBatch,
	Section,
	SectionType,
	SectionKey,
	TransactionListResponse,
	UserAccount,
	UserRole,
	WPRecord
} from '$lib/types';

const STORAGE_KEY_DB = 'sippat734_db_v1';
const STORAGE_KEY_USER = 'sippat734_session_user_v1';
const STORAGE_KEY_TEMPLATE = 'sippat734_template_v1';

interface StagingExtras {
	grid: unknown[][];
	transactions: Omit<
		PPATTransaction,
		'id' | 'batch_id' | 'ppat_id' | 'section_id' | 'section_name' | 'version_no' | 'is_active_version'
	>[];
}

// Keep uploaded raw file blobs & staging grids in memory
const rawFileBlobs = new Map<number, Blob>();
const stagingStore = new Map<number, StagingExtras>();

function loadPersistedDb(): SeedDatabase {
	const fallback = createInitialSeedDatabase();
	if (!browser) return fallback;
	try {
		const raw = localStorage.getItem(STORAGE_KEY_DB);
		if (!raw) return fallback;
		const parsed = JSON.parse(raw) as SeedDatabase;
		if (!Array.isArray(parsed.batches) || !Array.isArray(parsed.transactions)) {
			return fallback;
		}
		for (const section of fallback.sections.filter((s) => s.section_type === 'PENGAWASAN')) {
			if (!parsed.sections.some((s) => s.code.toUpperCase() === section.code || s.name.trim().toLowerCase() === section.name.toLowerCase())) {
				parsed.sections.push({ ...section, id: Math.max(0, ...parsed.sections.map((s) => s.id)) + 1 });
			}
		}
		return parsed;
	} catch {
		return fallback;
	}
}

function loadPersistedTemplate(): MappingTemplate {
	if (!browser) return structuredClone(DEFAULT_MAPPING_TEMPLATE);
	try {
		const raw = localStorage.getItem(STORAGE_KEY_TEMPLATE);
		if (!raw) return structuredClone(DEFAULT_MAPPING_TEMPLATE);
		return JSON.parse(raw) as MappingTemplate;
	} catch {
		return structuredClone(DEFAULT_MAPPING_TEMPLATE);
	}
}

function loadPersistedSession(users: UserAccount[]): UserAccount | null {
	if (!browser) return null;
	try {
		const raw = localStorage.getItem(STORAGE_KEY_USER);
		if (!raw) return null;
		const id = Number(raw);
		return users.find((u) => u.id === id && u.is_active) ?? null;
	} catch {
		return null;
	}
}

function emptyDb(): SeedDatabase {
	return {
		sections: [],
		users: [],
		passwords: {},
		ppats: [],
		assignment_history: [],
		batches: [],
		transactions: [],
		audit_logs: []
	};
}

class AppService {
	readonly isLiveApi = (env.PUBLIC_API_MODE ?? 'mock') === 'live';
	readonly apiBase = env.PUBLIC_API_BASE_URL ?? '/api/v1';

	db = $state<SeedDatabase>((env.PUBLIC_API_MODE ?? 'mock') === 'live' ? emptyDb() : loadPersistedDb());
	template = $state<MappingTemplate>(
		(env.PUBLIC_API_MODE ?? 'mock') === 'live'
			? structuredClone(DEFAULT_MAPPING_TEMPLATE)
			: loadPersistedTemplate()
	);
	currentUser = $state<UserAccount | null>(null);
	globalSearch = $state<string>('');
	initialized = $state<boolean>(false);
	toast = $state<{ message: string; tone: 'success' | 'error' } | null>(null);
	private toastTimer: ReturnType<typeof setTimeout> | null = null;

	showToast(message: string, tone: 'success' | 'error' = 'success'): void {
		this.toast = { message, tone };
		if (this.toastTimer) clearTimeout(this.toastTimer);
		this.toastTimer = setTimeout(() => {
			this.toast = null;
			this.toastTimer = null;
		}, 5000);
	}

	clearToast(): void {
		if (this.toastTimer) clearTimeout(this.toastTimer);
		this.toastTimer = null;
		this.toast = null;
	}

	private filenameFromDisposition(header: string | null, fallback: string): string {
		if (!header) return fallback;
		const utf8Match = header.match(/filename\*=UTF-8''([^;]+)/i);
		if (utf8Match?.[1]) {
			try {
				return decodeURIComponent(utf8Match[1].trim());
			} catch {
				return utf8Match[1].trim();
			}
		}
		const plainMatch = header.match(/filename="?([^";]+)"?/i);
		return plainMatch?.[1]?.trim() || fallback;
	}

	private async downloadViaFetch(
		path: string,
		fallbackName: string
	): Promise<{ filename: string; exportCount: number | null }> {
		const res = await fetch(`${this.apiBase}${path}`, { credentials: 'include' });
		if (!res.ok) {
			let msg = `Unduhan gagal (${res.status})`;
			try {
				const errBody = await res.json();
				if (errBody?.detail) msg = String(errBody.detail);
			} catch {
				// ignore non-json error body
			}
			if (res.status === 401) {
				this.currentUser = null;
			}
			throw new Error(msg);
		}
		const blob = await res.blob();
		const fname = this.filenameFromDisposition(res.headers.get('content-disposition'), fallbackName);
		const rawCount = res.headers.get('x-export-count');
		const exportCount = rawCount !== null && /^\d+$/.test(rawCount) ? Number(rawCount) : null;
		triggerDownload(blob, fname);
		return { filename: fname, exportCount };
	}

	constructor() {
		if (browser) {
			if (this.isLiveApi) {
				this.hydrateFromBackend().finally(() => {
					this.initialized = true;
				});
			} else {
				this.currentUser = loadPersistedSession(this.db.users);
				this.initialized = true;
			}
		}
	}

	private async apiJson<T>(path: string, init?: RequestInit): Promise<T> {
		const res = await fetch(`${this.apiBase}${path}`, {
			credentials: 'include',
			...init
		});
		if (!res.ok) {
			let msg = `Permintaan gagal (${res.status})`;
			try {
				const errBody = await res.json();
				if (errBody?.detail) msg = String(errBody.detail);
			} catch {
				// fallback status text
			}
			if (res.status === 401) {
				this.currentUser = null;
			}
			throw new Error(msg);
		}
		return (await res.json()) as T;
	}

	async hydrateFromBackend(throwOnError = false): Promise<void> {
		try {
			const data = await this.apiJson<{
				user: UserAccount;
				template: MappingTemplate;
				sections: Section[];
				users: UserAccount[];
				ppats: PPATRecord[];
				assignment_history: PPATAssignmentHistory[];
				batches: ReportBatch[];
				transactions: PPATTransaction[];
				audit_logs: AuditLogEntry[];
			}>('/bootstrap');
			this.currentUser = data.user;
			this.template = data.template;
			this.db = {
				sections: data.sections,
				users: data.users,
				passwords: {},
				ppats: data.ppats,
				assignment_history: data.assignment_history,
				batches: data.batches,
				transactions: data.transactions,
				audit_logs: data.audit_logs
			};
		} catch (err) {
			this.currentUser = null;
			this.db = emptyDb();
			if (throwOnError) {
				throw err instanceof Error
					? err
					: new Error('Gagal memuat data sesi dari server.');
			}
		}
	}

	private persist(): void {
		if (!browser) return;
		try {
			localStorage.setItem(STORAGE_KEY_DB, JSON.stringify(this.db));
			localStorage.setItem(STORAGE_KEY_TEMPLATE, JSON.stringify(this.template));
		} catch {
			// shortcut: localStorage ~5MB quota on large repeat uploads, live FastAPI mode stores in PostgreSQL/MySQL
		}
	}

	private requireAuth(allowedRoles?: UserRole[]): UserAccount {
		const u = this.currentUser;
		if (!u) {
			throw new Error('401 Sesi berakhir. Silakan login kembali.');
		}
		if (allowedRoles && !allowedRoles.includes(u.role)) {
			throw new Error(`403 Akses ditolak untuk peran ${u.role}.`);
		}
		return u;
	}

	private recordAudit(action: string, targetType: string, targetId: string, summary: string): void {
		const u = this.currentUser;
		if (!u) return;
		const nextId = (this.db.audit_logs[0]?.id ?? 0) + this.db.audit_logs.length + 1;
		const entry: AuditLogEntry = {
			id: nextId,
			user_id: u.id,
			user_name: u.full_name,
			user_role: u.role,
			action,
			target_type: targetType,
			target_id: targetId,
			summary,
			ip_address: '10.73.4.100',
			created_at: new Date().toISOString()
		};
		this.db.audit_logs = [entry, ...this.db.audit_logs];
	}

	private recomputePpatMetrics(): void {
		for (const p of this.db.ppats) {
			const sec = this.db.sections.find((s) => s.id === p.assigned_section_id);
			p.assigned_section_name = sec ? sec.name : null;
			const activeBatches = this.db.batches.filter(
				(b) => b.ppat_id === p.id && b.is_active_version && b.status === 'COMMITTED'
			);
			const activeTxs = this.db.transactions.filter((t) => t.ppat_id === p.id && t.is_active_version);
			p.active_batches_count = activeBatches.length;
			p.total_akta_ytd = activeTxs.length;
			p.total_nilai_ytd = activeTxs.reduce((acc, t) => acc + t.nilai_pengalihan, 0);
			const latest = [...activeBatches].sort(
				(a, b) => b.period_year * 100 + b.period_month - (a.period_year * 100 + a.period_month)
			)[0];
			p.last_reported_period = latest
				? `${latest.period_year}-${String(latest.period_month).padStart(2, '0')}`
				: null;
		}
	}

	defaultLandingPath(role?: UserRole): string {
		const r = role ?? this.currentUser?.role;
		if (r === 'PELAYANAN') return '/pelayanan';
		if (r === 'PENGAWASAN') return '/pengawasan';
		if (r === 'PKD') return '/pkd';
		return '/login';
	}

	resetDemoData(): void {
		rawFileBlobs.clear();
		stagingStore.clear();
		this.db = createInitialSeedDatabase();
		this.template = structuredClone(DEFAULT_MAPPING_TEMPLATE);
		if (this.currentUser) {
			this.currentUser = this.db.users.find((u) => u.id === this.currentUser?.id) ?? null;
		}
		this.persist();
	}

	// ==================== AUTH (/api/v1/auth/*) ====================
	async login(username: string, password: string): Promise<UserAccount> {
		if (this.isLiveApi) {
			const user = await this.apiJson<UserAccount>('/auth/login', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ username, password })
			});
			this.currentUser = user;
			await this.hydrateFromBackend(true);
			return user;
		}

		const clean = username.trim().toLowerCase();
		const user = this.db.users.find((u) => u.username.toLowerCase() === clean);
		const expected = this.db.passwords[clean];
		if (!user || !expected || expected !== password) {
			throw new Error('Username atau kata sandi salah.');
		}
		if (!user.is_active) {
			throw new Error('Akun pegawai sedang dinonaktifkan oleh administrator PKD.');
		}
		user.last_login_at = new Date().toISOString();
		this.currentUser = { ...user };
		if (browser) {
			localStorage.setItem(STORAGE_KEY_USER, String(user.id));
		}
		this.recordAudit('LOGIN', 'USER', String(user.id), `Login berhasil sebagai ${user.role}`);
		this.persist();
		return this.currentUser;
	}

	quickSwitchRole(username: string): UserAccount {
		const user = this.db.users.find((u) => u.username === username && u.is_active);
		if (!user) throw new Error('Akun demo tidak ditemukan.');
		user.last_login_at = new Date().toISOString();
		this.currentUser = { ...user };
		if (browser) {
			localStorage.setItem(STORAGE_KEY_USER, String(user.id));
		}
		this.persist();
		return this.currentUser;
	}

	async logout(): Promise<void> {
		if (this.isLiveApi) {
			await fetch(`${this.apiBase}/auth/logout`, { method: 'POST', credentials: 'include' }).catch(
				() => null
			);
			this.db = emptyDb();
		} else if (this.currentUser) {
			this.recordAudit('LOGOUT', 'USER', String(this.currentUser.id), 'Keluar dari sesi aplikasi');
			this.persist();
		}
		this.currentUser = null;
		if (browser) {
			localStorage.removeItem(STORAGE_KEY_USER);
		}
	}

	// ==================== UPLOADS (/api/v1/uploads/*) ====================
	async previewExcelUpload(file: File): Promise<{
		batch: ReportBatch;
		previewRows: StagingExtras['transactions'];
	}> {
		const user = this.requireAuth(['PELAYANAN', 'PKD']);
		if (this.isLiveApi) {
			const form = new FormData();
			form.append('file', file);
			const res = await this.apiJson<{
				batch: ReportBatch;
				previewRows: StagingExtras['transactions'];
			}>('/uploads/preview', { method: 'POST', body: form });
			await this.hydrateFromBackend();
			return res;
		}
		const ext = file.name.split('.').pop()?.toLowerCase() ?? '';
		if (!['xlsx', 'xlsm'].includes(ext)) {
			throw new Error('Format berkas ditolak. Hanya mendukung file Excel .xlsx atau .xlsm.');
		}
		if (file.size > 25 * 1024 * 1024) {
			throw new Error('Ukuran berkas melebihi batas maksimum 25 MB.');
		}

		const buffer = await file.arrayBuffer();
		const sha256 = await computeSha256Hex(buffer);
		const parsed = await parseExcelWorkbook(buffer, this.template);

		const existingPpat = this.db.ppats.find((p) => p.nik_notaris === parsed.raw_nik_notaris) ?? null;
		const existingPeriodBatches = this.db.batches.filter(
			(b) =>
				b.status === 'COMMITTED' &&
				b.nik_notaris === parsed.raw_nik_notaris &&
				b.period_year === parsed.period_year &&
				b.period_month === parsed.period_month
		);
		const activePrior = existingPeriodBatches.find((b) => b.is_active_version) ?? existingPeriodBatches[0] ?? null;
		const dupHashBatch =
			existingPeriodBatches.find((b) => b.file_sha256 === sha256) ??
			this.db.batches.find((b) => b.status === 'COMMITTED' && b.file_sha256 === sha256) ??
			null;

		const batchId = Math.max(200, ...this.db.batches.map((b) => b.id)) + 1;
		const errors = parsed.issues.filter((i) => i.severity === 'ERROR').length;
		const warnings = parsed.issues.filter((i) => i.severity === 'WARNING').length;

		const batch: ReportBatch = {
			id: batchId,
			ppat_id: existingPpat?.id ?? null,
			nik_notaris: parsed.raw_nik_notaris,
			nama_notaris: existingPpat?.nama_notaris || parsed.raw_nama_notaris || 'PPAT Baru',
			is_new_ppat: !existingPpat,
			assigned_section_id: existingPpat?.assigned_section_id ?? null,
			assigned_section_name: existingPpat?.assigned_section_name ?? null,
			period_year: parsed.period_year,
			period_month: parsed.period_month,
			version_no: 1,
			is_active_version: false,
			replaces_batch_id: activePrior?.id ?? null,
			duplicate_sha256_batch_id: dupHashBatch?.id ?? null,
			original_filename: file.name,
			file_size_bytes: file.size,
			file_sha256: sha256,
			status: 'STAGING',
			mapping_mode: parsed.mapping_mode,
			sheet_name: parsed.sheet_name,
			data_start_row: parsed.data_start_row,
			column_mappings: parsed.column_mappings,
			available_columns: parsed.available_columns,
			issues: parsed.issues,
			total_rows: parsed.transactions.length,
			valid_rows: errors === 0 ? parsed.transactions.length : Math.max(0, parsed.transactions.length - errors),
			warning_count: warnings,
			error_count: errors,
			anomaly_below_njop: parsed.transactions.filter((t) => t.flag_below_njop).length,
			anomaly_missing_ntpn: parsed.transactions.filter((t) => t.flag_missing_ntpn).length,
			anomaly_tax_mismatch: parsed.transactions.filter((t) => t.flag_tax_rate_mismatch).length,
			anomaly_out_of_period: parsed.transactions.filter((t) => t.flag_out_of_period).length,
			total_nilai_pengalihan: parsed.transactions.reduce((acc, t) => acc + t.nilai_pengalihan, 0),
			total_njop: parsed.transactions.reduce((acc, t) => acc + t.total_njop, 0),
			total_setoran: parsed.transactions.reduce((acc, t) => acc + t.jumlah_setoran, 0),
			uploaded_by: user.id,
			uploaded_by_name: user.full_name,
			uploaded_at: new Date().toISOString(),
			committed_at: null
		};

		rawFileBlobs.set(batchId, new Blob([buffer], { type: file.type || 'application/octet-stream' }));
		stagingStore.set(batchId, {
			grid: parsed.grid,
			transactions: parsed.transactions
		});
		this.db.batches = [batch, ...this.db.batches];
		this.recordAudit(
			'UPLOAD_PREVIEW',
			'REPORT_BATCH',
			String(batchId),
			`Unggah & validasi staging "${file.name}" (${batch.total_rows} baris, SHA-256 ${sha256.slice(0, 10)})`
		);
		this.persist();
		return { batch, previewRows: parsed.transactions };
	}

	async remapStagingBatch(
		batchId: number,
		updates: {
			nik_notaris?: string;
			nama_notaris?: string;
			period_month?: number;
			period_year?: number;
			column_overrides?: Record<string, number | null>;
		}
	): Promise<{ batch: ReportBatch; previewRows: StagingExtras['transactions'] }> {
		this.requireAuth(['PELAYANAN', 'PKD']);
		if (this.isLiveApi) {
			const res = await this.apiJson<{
				batch: ReportBatch;
				previewRows: StagingExtras['transactions'];
			}>(`/uploads/${batchId}/remap`, {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify(updates)
			});
			await this.hydrateFromBackend();
			return res;
		}
		const batch = this.db.batches.find((b) => b.id === batchId && b.status === 'STAGING');
		const staging = stagingStore.get(batchId);
		if (!batch || !staging) {
			throw new Error('Data staging tidak ditemukan atau sudah dipublikasikan.');
		}

		if (updates.nik_notaris !== undefined) batch.nik_notaris = updates.nik_notaris.trim();
		if (updates.nama_notaris !== undefined) batch.nama_notaris = updates.nama_notaris.trim();
		if (updates.period_month !== undefined) batch.period_month = updates.period_month;
		if (updates.period_year !== undefined) batch.period_year = updates.period_year;

		if (updates.column_overrides) {
			batch.mapping_mode = 'MANUAL_REMAP';
			batch.column_mappings = batch.column_mappings.map((entry): ColumnMappingEntry => {
				if (!(entry.canonical_key in updates.column_overrides!)) return entry;
				const nextCol = updates.column_overrides![entry.canonical_key] ?? null;
				if (nextCol === null) {
					return {
						...entry,
						excel_col_index: null,
						excel_col_letter: null,
						excel_header_raw: null,
						confidence: 0,
						match_mode: 'UNMAPPED'
					};
				}
				const avail = batch.available_columns.find((c) => c.col_index === nextCol);
				return {
					...entry,
					excel_col_index: nextCol,
					excel_col_letter: colIndexToLetter(nextCol),
					excel_header_raw: avail?.header_text ?? `Kolom ${colIndexToLetter(nextCol)}`,
					confidence: 100,
					match_mode: 'MANUAL'
				};
			});
		}

		const existingPpat = this.db.ppats.find((p) => p.nik_notaris === batch.nik_notaris) ?? null;
		batch.ppat_id = existingPpat?.id ?? null;
		batch.is_new_ppat = !existingPpat;
		batch.assigned_section_id = existingPpat?.assigned_section_id ?? null;
		batch.assigned_section_name = existingPpat?.assigned_section_name ?? null;

		const existingPeriodBatches = this.db.batches.filter(
			(b) =>
				b.status === 'COMMITTED' &&
				b.nik_notaris === batch.nik_notaris &&
				b.period_year === batch.period_year &&
				b.period_month === batch.period_month
		);
		const activePrior = existingPeriodBatches.find((b) => b.is_active_version) ?? existingPeriodBatches[0] ?? null;
		batch.version_no = 1;
		batch.replaces_batch_id = activePrior?.id ?? null;

		const extracted = extractRowsWithMapping({
			grid: staging.grid,
			data_start_row: batch.data_start_row,
			column_mappings: batch.column_mappings,
			nama_notaris: batch.nama_notaris,
			nik_notaris: batch.nik_notaris,
			period_month: batch.period_month,
			period_year: batch.period_year,
			template: this.template
		});

		staging.transactions = extracted.transactions;
		const errors = extracted.issues.filter((i) => i.severity === 'ERROR').length;
		const warnings = extracted.issues.filter((i) => i.severity === 'WARNING').length;

		batch.issues = extracted.issues;
		batch.total_rows = extracted.transactions.length;
		batch.valid_rows = errors === 0 ? extracted.transactions.length : Math.max(0, extracted.transactions.length - errors);
		batch.error_count = errors;
		batch.warning_count = warnings;
		batch.anomaly_below_njop = extracted.transactions.filter((t) => t.flag_below_njop).length;
		batch.anomaly_missing_ntpn = extracted.transactions.filter((t) => t.flag_missing_ntpn).length;
		batch.anomaly_tax_mismatch = extracted.transactions.filter((t) => t.flag_tax_rate_mismatch).length;
		batch.anomaly_out_of_period = extracted.transactions.filter((t) => t.flag_out_of_period).length;
		batch.total_nilai_pengalihan = extracted.transactions.reduce((acc, t) => acc + t.nilai_pengalihan, 0);
		batch.total_njop = extracted.transactions.reduce((acc, t) => acc + t.total_njop, 0);
		batch.total_setoran = extracted.transactions.reduce((acc, t) => acc + t.jumlah_setoran, 0);

		this.persist();
		return { batch, previewRows: extracted.transactions };
	}

	async commitStagingBatch(batchId: number): Promise<ReportBatch> {
		this.requireAuth(['PELAYANAN', 'PKD']);
		if (this.isLiveApi) {
			const committed = await this.apiJson<ReportBatch>(`/uploads/${batchId}/commit`, {
				method: 'POST'
			});
			await this.hydrateFromBackend();
			return committed;
		}
		const batch = this.db.batches.find((b) => b.id === batchId && b.status === 'STAGING');
		const staging = stagingStore.get(batchId);
		if (!batch || !staging) {
			throw new Error('Batch staging tidak ditemukan.');
		}
		if (batch.error_count > 0) {
			throw new Error('Masih terdapat blocking error. Perbaiki pemetaan atau file Excel sebelum menyimpan.');
		}

		// 1. Auto-create Master PPAT as UNASSIGNED if NIK Notaris does not exist
		let ppat = this.db.ppats.find((p) => p.nik_notaris === batch.nik_notaris) ?? null;
		if (!ppat) {
			const nextPpatId = Math.max(0, ...this.db.ppats.map((p) => p.id)) + 1;
			ppat = {
				id: nextPpatId,
				nik_notaris: batch.nik_notaris,
				nama_notaris: batch.nama_notaris || `PPAT ${batch.nik_notaris}`,
				wilayah_kerja: 'Belum ditentukan (otomatis dari unggahan)',
				assigned_section_id: null,
				assigned_section_name: null,
				status: 'UNASSIGNED',
				auto_created: true,
				active_batches_count: 0,
				total_akta_ytd: 0,
				total_nilai_ytd: 0,
				last_reported_period: null,
				updated_at: new Date().toISOString()
			};
			this.db.ppats = [ppat, ...this.db.ppats];
		}

		// 2. Replace existing report for the same (ppat_id, year, month)
		const priorBatches = this.db.batches.filter(
			(b) =>
				b.id !== batch.id &&
				b.status === 'COMMITTED' &&
				b.ppat_id === ppat!.id &&
				b.period_year === batch.period_year &&
				b.period_month === batch.period_month
		);
		const replaced = priorBatches.length > 0;
		const priorIds = new Set(priorBatches.map((b) => b.id));
		if (replaced) {
			for (const pid of priorIds) {
				rawFileBlobs.delete(pid);
			}
			this.db.batches = this.db.batches.filter((b) => !priorIds.has(b.id));
			this.db.transactions = this.db.transactions.filter((tx) => !priorIds.has(tx.batch_id));
		}

		// 3. Finalize batch & insert transactions atomically
		batch.ppat_id = ppat.id;
		batch.nama_notaris = ppat.nama_notaris;
		batch.assigned_section_id = ppat.assigned_section_id;
		batch.assigned_section_name = ppat.assigned_section_name;
		batch.version_no = 1;
		batch.replaces_batch_id = null;
		batch.is_active_version = true;
		batch.status = 'COMMITTED';
		batch.committed_at = new Date().toISOString();

		let nextTxId = Math.max(1000, ...this.db.transactions.map((t) => t.id)) + 1;
		const committedRows: PPATTransaction[] = staging.transactions.map((r) => ({
			...r,
			id: nextTxId++,
			batch_id: batch.id,
			ppat_id: ppat!.id,
			ppat_nama: ppat!.nama_notaris,
			ppat_nik: ppat!.nik_notaris,
			section_id: ppat!.assigned_section_id,
			section_name: ppat!.assigned_section_name,
			version_no: 1,
			is_active_version: true
		}));

		this.db.transactions = [...committedRows, ...this.db.transactions];
		stagingStore.delete(batchId);
		this.recomputePpatMetrics();

		this.recordAudit(
			'UPLOAD_COMMIT',
			'REPORT_BATCH',
			String(batch.id),
			`Publikasi laporan ${monthLabel(batch.period_month)} ${batch.period_year} — ${ppat.nama_notaris} (${batch.total_rows} akta)${replaced ? ' [menggantikan laporan sebelumnya]' : ''}${batch.is_new_ppat ? ' [PPAT Baru -> Belum Di-assign]' : ''}`
		);
		this.persist();
		return batch;
	}

	async cancelStagingBatch(batchId: number): Promise<void> {
		this.requireAuth(['PELAYANAN', 'PKD']);
		if (this.isLiveApi) {
			await this.apiJson(`/uploads/${batchId}/cancel`, { method: 'DELETE' });
			await this.hydrateFromBackend();
			return;
		}
		const batch = this.db.batches.find((b) => b.id === batchId && b.status === 'STAGING');
		if (!batch) return;
		batch.status = 'CANCELLED';
		stagingStore.delete(batchId);
		rawFileBlobs.delete(batchId);
		this.recordAudit(
			'UPLOAD_CANCEL',
			'REPORT_BATCH',
			String(batchId),
			`Membatalkan staging unggahan "${batch.original_filename}"`
		);
		this.persist();
	}

	listUploads(): ReportBatch[] {
		const user = this.requireAuth(['PELAYANAN', 'PKD']);
		const list = this.db.batches.filter((b) => b.status !== 'CANCELLED');
		if (user.role === 'PELAYANAN') {
			return list.filter((b) => b.uploaded_by === user.id);
		}
		return list;
	}

	// ==================== SCOPED ANALYTICS & TRANSACTIONS ====================
	private resolveEffectiveSectionFilter(requested: SectionKey[] = []): SectionKey[] {
		const user = this.requireAuth(['PENGAWASAN', 'PKD']);
		if (user.role === 'PENGAWASAN') {
			if (!user.section_id || requested.some((id) => id !== user.section_id)) {
				throw new Error('403 Akses terbatas pada Seksi Pengawasan Anda.');
			}
			return [user.section_id];
		}
		return requested;
	}

	getScopedPpats(sectionFilter?: SectionKey[]): PPATRecord[] {
		const scope = this.resolveEffectiveSectionFilter(sectionFilter);
		return this.db.ppats.filter((p) => !scope.length || scope.includes(p.assigned_section_id ?? 'UNASSIGNED'));
	}

	private filterActiveTransactions(filter: DashboardFilter): PPATTransaction[] {
		const effSection = this.resolveEffectiveSectionFilter(filter.section_ids);
		const q = (filter.search ?? '').trim().toLowerCase();
		const effMonths = filter.months?.length ? filter.months : filter.month ? [filter.month] : [];
		const effPpats = filter.ppat_ids?.length ? filter.ppat_ids : filter.ppat_id ? [filter.ppat_id] : [];
		const effJenis = filter.jenis_codes?.length
			? filter.jenis_codes
			: filter.jenis_transaksi_code
				? [filter.jenis_transaksi_code]
				: [];
		const effKecs = filter.objek_kecs?.length ? filter.objek_kecs : filter.objek_kec ? [filter.objek_kec] : [];
		const effKels = filter.objek_desa_kels?.length
			? filter.objek_desa_kels
			: filter.objek_desa_kel
				? [filter.objek_desa_kel]
				: [];
		const effAnoms = filter.anomaly_types?.length
			? filter.anomaly_types
			: filter.anomaly_type
				? [filter.anomaly_type]
				: [];

		return this.db.transactions.filter((t) => {
			if (!t.is_active_version) return false;
			if (t.period_year !== filter.year) return false;
			if (effMonths.length && !effMonths.includes(t.period_month)) return false;

			if (effSection.length && !effSection.includes(t.section_id ?? 'UNASSIGNED')) return false;

			if (effPpats.length && !effPpats.includes(t.ppat_id)) return false;
			if (effJenis.length && !effJenis.includes(t.jenis_transaksi_code)) return false;
			if (effKecs.length && (!t.objek_kec || !effKecs.includes(t.objek_kec))) return false;
			if (effKels.length && (!t.objek_desa_kel || !effKels.includes(t.objek_desa_kel))) return false;

			if (effAnoms.length) {
				const matched = effAnoms.some((a) => {
					if (a === 'ALL_ANOMALY') return t.has_anomaly;
					if (a === 'BELOW_NJOP') return t.flag_below_njop;
					if (a === 'MISSING_NTPN') return t.flag_missing_ntpn;
					if (a === 'TAX_MISMATCH') return t.flag_tax_rate_mismatch;
					if (a === 'OUT_OF_PERIOD') return t.flag_out_of_period;
					if (a === 'CLEAN') return !t.has_anomaly;
					return false;
				});
				if (!matched) return false;
			}

			if (filter.date_from && t.tgl_akta < filter.date_from) return false;
			if (filter.date_to && t.tgl_akta > filter.date_to) return false;
			if (filter.min_nilai !== null && filter.min_nilai !== undefined && t.nilai_pengalihan < filter.min_nilai) return false;
			if (filter.max_nilai !== null && filter.max_nilai !== undefined && t.nilai_pengalihan > filter.max_nilai) return false;
			if (filter.tx_ids?.length && !filter.tx_ids.includes(t.id)) return false;

			if (q) {
				const hay = `${t.no_akta} ${t.ppat_nama} ${t.ppat_nik} ${t.penjual_nama} ${t.pembeli_nama} ${t.nop ?? ''} ${t.ntpn ?? ''} ${t.objek_kec ?? ''}`.toLowerCase();
				if (!hay.includes(q)) return false;
			}
			return true;
		});
	}

	getDashboardSummary(filter: DashboardFilter): DashboardSummary {
		const effSection = this.resolveEffectiveSectionFilter(filter.section_ids);
		const effMonths = filter.months?.length ? filter.months : filter.month ? [filter.month] : [];
		const rows = this.filterActiveTransactions(filter);
		const scopedPpats = this.getScopedPpats(filter.section_ids).filter((p) => p.status !== 'INACTIVE' && (!filter.ppat_id || p.id === filter.ppat_id));

		const reportedPpatIds = new Set(
			this.db.batches
				.filter(
					(b) =>
						b.status === 'COMMITTED' &&
						b.is_active_version &&
						b.period_year === filter.year &&
						(!effMonths.length || effMonths.includes(b.period_month)) &&
						scopedPpats.some((p) => p.id === b.ppat_id)
				)
				.map((b) => b.ppat_id)
		);

		let priorAkta: number | null = null;
		let priorNilai: number | null = null;
		let priorSetoran: number | null = null;
		const singleMonth = effMonths.length === 1 ? effMonths[0] : null;
		if (singleMonth) {
			const priorRows = this.filterActiveTransactions({
				...filter,
				year: singleMonth === 1 ? filter.year - 1 : filter.year,
				month: singleMonth === 1 ? 12 : singleMonth - 1,
				months: undefined
			});
			priorAkta = priorRows.length;
			priorNilai = priorRows.reduce((a, r) => a + r.nilai_pengalihan, 0);
			priorSetoran = priorRows.reduce((a, r) => a + r.jumlah_setoran, 0);
		}

		const totalNilai = rows.reduce((a, r) => a + r.nilai_pengalihan, 0);
		const totalNjop = rows.reduce((a, r) => a + r.total_njop, 0);
		const totalSetoran = rows.reduce((a, r) => a + r.jumlah_setoran, 0);
		const belowNjop = rows.filter((r) => r.flag_below_njop).length;
		const missingNtpn = rows.filter((r) => r.flag_missing_ntpn).length;
		const taxMismatch = rows.filter((r) => r.flag_tax_rate_mismatch).length;
		const outOfPeriod = rows.filter((r) => r.flag_out_of_period).length;
		const totalAnomalies = rows.filter((r) => r.has_anomaly).length;
		const unassignedCount = this.db.ppats.filter((p) => p.status === 'UNASSIGNED').length;

		const scopeLabel = effSection.map((id) => id === 'UNASSIGNED' ? 'PPAT tanpa seksi' :
			this.db.sections.find((s) => s.id === id)?.name ?? 'Seksi Pengawasan'
		).join(', ') || 'Seluruh Seksi KPP Pratama Batulicin';

		const periodText =
			!effMonths.length || effMonths.length === 12
				? `YTD ${filter.year}`
				: effMonths.length === 1
					? periodLabel(effMonths[0], filter.year)
					: (() => {
							const sm = [...effMonths].sort((a, b) => a - b);
							return `${MONTH_SHORT_ID[sm[0] - 1]}–${MONTH_SHORT_ID[sm[sm.length - 1] - 1]} ${filter.year}`;
						})();

		const missingPpatCount = Math.max(0, scopedPpats.length - reportedPpatIds.size);
		let finding = `${totalAnomalies} akta memiliki indikasi anomali (${belowNjop} di bawah NJOP, ${missingNtpn} tanpa NTPN).`;
		if (!scopedPpats.length) {
			finding = 'Belum ada PPAT aktif pada seksi yang dipilih.';
		} else if (missingPpatCount > 0) {
			finding = `${missingPpatCount} dari ${scopedPpats.length} PPAT belum menyampaikan laporan ${periodText}; ${totalAnomalies} akta perlu peninjauan pajak.`;
		} else if (totalAnomalies === 0) {
			finding = `Seluruh ${scopedPpats.length} PPAT telah melapor dan tidak ditemukan indikasi anomali pada periode terpilih.`;
		}

		const latestBatch = this.db.batches.find((b) => b.status === 'COMMITTED');

		return {
			scope_label: scopeLabel,
			period_label: periodText,
			total_akta: rows.length,
			total_nilai_pengalihan: totalNilai,
			total_njop: totalNjop,
			total_setoran: totalSetoran,
			ppat_total_scoped: scopedPpats.length,
			ppat_reported_scoped: reportedPpatIds.size,
			ppat_unassigned_count: unassignedCount,
			total_anomalies: totalAnomalies,
			anomaly_below_njop: belowNjop,
			anomaly_missing_ntpn: missingNtpn,
			anomaly_tax_mismatch: taxMismatch,
			anomaly_out_of_period: outOfPeriod,
			prior_period_akta: priorAkta,
			prior_period_nilai: priorNilai,
			prior_period_setoran: priorSetoran,
			finding_headline: finding,
			last_updated_at: latestBatch?.committed_at ?? '2026-12-28T09:00:00+08:00'
		};
	}

	getMonthlyTrends(filter: DashboardFilter): MonthlyTrendPoint[] {
		const yearRows = this.filterActiveTransactions({ ...filter, month: null, months: undefined });
		return MONTH_SHORT_ID.map((short, idx) => {
			const m = idx + 1;
			const mRows = yearRows.filter((r) => r.period_month === m);
			return {
				month: m,
				month_short: short,
				akta_count: mRows.length,
				nilai_pengalihan: mRows.reduce((a, r) => a + r.nilai_pengalihan, 0),
				total_njop: mRows.reduce((a, r) => a + r.total_njop, 0),
				total_setoran: mRows.reduce((a, r) => a + r.jumlah_setoran, 0),
				anomaly_count: mRows.filter((r) => r.has_anomaly).length
			};
		});
	}

	getBreakdowns(filter: DashboardFilter): {
		byJenis: BreakdownItem[];
		byKecamatan: BreakdownItem[];
		byPpat: BreakdownItem[];
		bySection: BreakdownItem[];
		distinctKecamatan: string[];
		distinctKelurahan: string[];
	} {
		const rows = this.filterActiveTransactions(filter);
		const totalNilaiAll = rows.reduce((a, r) => a + r.nilai_pengalihan, 0) || 1;

		const aggregate = (
			keyFn: (r: PPATTransaction) => string,
			labelFn: (r: PPATTransaction) => string,
			subFn?: (r: PPATTransaction) => string | undefined
		): BreakdownItem[] => {
			const map = new Map<string, BreakdownItem>();
			for (const r of rows) {
				const k = keyFn(r);
				const cur = map.get(k) ?? {
					key: k,
					label: labelFn(r),
					sublabel: subFn ? subFn(r) : undefined,
					akta_count: 0,
					nilai_pengalihan: 0,
					total_njop: 0,
					total_setoran: 0,
					anomaly_count: 0,
					share_pct: 0
				};
				cur.akta_count += 1;
				cur.nilai_pengalihan += r.nilai_pengalihan;
				cur.total_njop += r.total_njop;
				cur.total_setoran += r.jumlah_setoran;
				if (r.has_anomaly) cur.anomaly_count += 1;
				map.set(k, cur);
			}
			const list = Array.from(map.values()).sort((a, b) => b.nilai_pengalihan - a.nilai_pengalihan);
			for (const item of list) {
				item.share_pct = Number(((item.nilai_pengalihan / totalNilaiAll) * 100).toFixed(1));
			}
			return list;
		};

		const allScopedForKec = this.filterActiveTransactions({ ...filter, objek_kec: null, objek_kecs: undefined });
		const distinctKecamatan = Array.from(
			new Set(allScopedForKec.map((r) => r.objek_kec).filter((k): k is string => Boolean(k)))
		).sort();
		const allScopedForKel = this.filterActiveTransactions({
			...filter,
			objek_desa_kel: null,
			objek_desa_kels: undefined
		});
		const distinctKelurahan = Array.from(
			new Set(allScopedForKel.map((r) => r.objek_desa_kel).filter((k): k is string => Boolean(k)))
		).sort();

		return {
			byJenis: aggregate(
				(r) => r.jenis_transaksi_code,
				(r) => JENIS_TRANSAKSI_LABELS[r.jenis_transaksi_code]
			),
			byKecamatan: aggregate(
				(r) => r.objek_kec ?? 'Tidak disebutkan',
				(r) => r.objek_kec ?? 'Tidak disebutkan'
			),
			byPpat: aggregate(
				(r) => String(r.ppat_id),
				(r) => r.ppat_nama,
				(r) => r.section_name ?? 'Belum Di-assign'
			),
			bySection: aggregate(
				(r) => String(r.section_id ?? 'UNASSIGNED'),
				(r) => r.section_name ?? 'Belum Di-assign'
			),
			distinctKecamatan,
			distinctKelurahan
		};
	}

	getComplianceMatrix(year: number, sectionFilter?: SectionKey[], ppatId?: number | null): ComplianceRow[] {
		const ppats = this.getScopedPpats(sectionFilter).filter((p) => p.status !== 'INACTIVE' && (!ppatId || p.id === ppatId));
		return ppats.map((p) => {
			let reported = 0;
			let totalNilai = 0;
			let totalSetoran = 0;
			const months = Array.from({ length: 12 }, (_, idx) => {
				const m = idx + 1;
				const activeBatch =
					this.db.batches.find(
						(b) =>
							b.status === 'COMMITTED' &&
							b.is_active_version &&
							b.ppat_id === p.id &&
							b.period_year === year &&
							b.period_month === m
					) ?? null;

				if (!activeBatch) {
					return {
						month: m,
						status: 'MISSING' as const,
						batch_id: null,
						version_no: null,
						akta_count: 0,
						anomaly_count: 0,
						nilai_pengalihan: 0,
						total_setoran: 0
					};
				}
				reported += 1;
				const bNilai = Number(activeBatch.total_nilai_pengalihan || 0);
				const bSetoran = Number(activeBatch.total_setoran || 0);
				totalNilai += bNilai;
				totalSetoran += bSetoran;
				const anomCount =
					activeBatch.anomaly_below_njop +
					activeBatch.anomaly_missing_ntpn +
					activeBatch.anomaly_tax_mismatch +
					activeBatch.anomaly_out_of_period;
				return {
					month: m,
					status: 'REPORTED' as const,
					batch_id: activeBatch.id,
					version_no: 1,
					akta_count: activeBatch.total_rows,
					anomaly_count: anomCount,
					nilai_pengalihan: bNilai,
					total_setoran: bSetoran
				};
			});

			return {
				ppat_id: p.id,
				nik_notaris: p.nik_notaris,
				nama_notaris: p.nama_notaris,
				section_name: p.assigned_section_name,
				reported_months: reported,
				total_nilai_pengalihan: totalNilai,
				total_setoran: totalSetoran,
				months
			};
		});
	}

	private buildDashboardQueryParams(filter: DashboardFilter): URLSearchParams {
		const params = new URLSearchParams({ year: String(filter.year) });
		if (filter.months?.length) params.set('months', filter.months.join(','));
		else if (filter.month) params.set('month', String(filter.month));
		if (filter.section_ids?.length) params.set('section_id', filter.section_ids.join(','));
		if (filter.ppat_ids?.length) params.set('ppat_ids', filter.ppat_ids.join(','));
		else if (filter.ppat_id) params.set('ppat_id', String(filter.ppat_id));
		if (filter.ar_ids?.length) params.set('ar_ids', filter.ar_ids.join(','));
		if (filter.jenis_codes?.length) params.set('jenis_codes', filter.jenis_codes.join(','));
		else if (filter.jenis_transaksi_code) params.set('jenis_transaksi_code', filter.jenis_transaksi_code);
		if (filter.objek_kecs?.length) params.set('objek_kecs', filter.objek_kecs.join(','));
		else if (filter.objek_kec) params.set('objek_kec', filter.objek_kec);
		if (filter.objek_desa_kels?.length) params.set('objek_desa_kels', filter.objek_desa_kels.join(','));
		else if (filter.objek_desa_kel) params.set('objek_desa_kel', filter.objek_desa_kel);
		if (filter.anomaly_types?.length) params.set('anomaly_types', filter.anomaly_types.join(','));
		else if (filter.anomaly_type) params.set('anomaly_type', filter.anomaly_type);
		if (filter.date_from) params.set('date_from', filter.date_from);
		if (filter.date_to) params.set('date_to', filter.date_to);
		if (filter.min_nilai !== null && filter.min_nilai !== undefined) params.set('min_nilai', String(filter.min_nilai));
		if (filter.max_nilai !== null && filter.max_nilai !== undefined) params.set('max_nilai', String(filter.max_nilai));
		if (filter.tx_ids?.length) params.set('tx_ids', filter.tx_ids.join(','));
		if (filter.search?.trim()) params.set('search', filter.search.trim());
		return params;
	}

	async fetchCompliance(
		year: number,
		sectionIds: SectionKey[] = [],
		ppatIds: number[] = []
	): Promise<ComplianceRow[]> {
		if (!this.isLiveApi) {
			return this.getComplianceMatrix(year, sectionIds).filter(
				(r) => ppatIds.length === 0 || ppatIds.includes(r.ppat_id)
			);
		}
		this.requireAuth(['PENGAWASAN', 'PKD']);
		const params = new URLSearchParams({ year: String(year) });
		if (sectionIds.length) params.set('section_id', sectionIds.join(','));
		if (ppatIds.length) params.set('ppat_ids', ppatIds.join(','));
		return this.apiJson<ComplianceRow[]>(`/dashboard/compliance?${params.toString()}`);
	}

	async requestJson<T>(path: string, init?: RequestInit): Promise<T> {
		return this.apiJson<T>(path, init);
	}

	letterPdfUrl(batchId: number): string {
		return `${this.apiBase}/batches/${batchId}/letter-pdf`;
	}

	async lookupNikName(nik: string): Promise<{ found: boolean; source: 'PPAT' | 'WP' | null; nama: string | null; section_name: string | null }> {
		if (!this.isLiveApi) return { found: false, source: null, nama: null, section_name: null };
		this.requireAuth(['PELAYANAN', 'PKD']);
		const params = new URLSearchParams({ nik: nik.trim() });
		return this.apiJson(`/uploads/lookup-nik?${params.toString()}`);
	}

	async uploadLetterPdf(batchId: number, file: File): Promise<ReportBatch> {
		this.requireAuth(['PELAYANAN', 'PKD']);
		const form = new FormData();
		form.append('file', file);
		const updated = await this.apiJson<ReportBatch>(`/uploads/${batchId}/letter-pdf`, {
			method: 'POST',
			body: form
		});
		await this.hydrateFromBackend();
		return updated;
	}

	async uploadPdfOnly(payload: {
		file: File;
		nama_notaris: string;
		nik_notaris?: string;
		period_year: number;
		period_month: number;
		manual_jenis_counts?: Record<string, number>;
	}): Promise<ReportBatch> {
		this.requireAuth(['PELAYANAN', 'PKD']);
		const form = new FormData();
		form.append('file', payload.file);
		form.append('nama_notaris', payload.nama_notaris);
		form.append('nik_notaris', payload.nik_notaris ?? '');
		form.append('period_year', String(payload.period_year));
		form.append('period_month', String(payload.period_month));
		form.append('manual_jenis_counts', JSON.stringify(payload.manual_jenis_counts ?? {}));
		const created = await this.apiJson<ReportBatch>('/uploads/pdf-only', {
			method: 'POST',
			body: form
		});
		await this.hydrateFromBackend();
		return created;
	}

	async uploadBatchExcel(batchId: number, file: File): Promise<ReportBatch> {
		this.requireAuth(['PKD']);
		const form = new FormData();
		form.append('file', file);
		const updated = await this.apiJson<ReportBatch>(`/uploads/${batchId}/excel`, {
			method: 'POST',
			body: form
		});
		await this.hydrateFromBackend();
		return updated;
	}

	async deleteLetterPdf(batchId: number): Promise<void> {
		this.requireAuth(['PELAYANAN', 'PKD']);
		await this.apiJson(`/uploads/${batchId}/letter-pdf`, { method: 'DELETE' });
		await this.hydrateFromBackend();
	}

	async updateBatch(
		batchId: number,
		patch: {
			ppat_id?: number;
			period_year?: number;
			period_month?: number;
			nama_notaris?: string;
			nik_notaris?: string;
			manual_jenis_counts?: Record<string, number>;
		}
	): Promise<ReportBatch> {
		this.requireAuth(['PKD']);
		const updated = await this.apiJson<ReportBatch>(`/batches/${batchId}`, {
			method: 'PATCH',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify(patch)
		});
		await this.hydrateFromBackend();
		return updated;
	}

	async deleteBatch(batchId: number): Promise<void> {
		this.requireAuth(['PKD']);
		await this.apiJson(`/batches/${batchId}`, { method: 'DELETE' });
		await this.hydrateFromBackend();
	}

	async updateTransaction(txId: number, patch: Record<string, unknown>): Promise<PPATTransaction> {
		this.requireAuth(['PENGAWASAN', 'PKD']);
		return this.apiJson<PPATTransaction>(`/transactions/${txId}`, {
			method: 'PATCH',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify(patch)
		});
	}

	async fetchArList(): Promise<ARRecord[]> {
		if (!this.isLiveApi) return [];
		this.requireAuth(['PENGAWASAN', 'PKD']);
		return this.apiJson<ARRecord[]>('/admin/ar');
	}

	async saveAr(payload: { id?: number; nip?: string | null; nama: string; section_id: number | null; user_id?: number | null; is_active: boolean }): Promise<ARRecord> {
		this.requireAuth(['PKD']);
		const path = payload.id ? `/admin/ar/${payload.id}` : '/admin/ar';
		const method = payload.id ? 'PATCH' : 'POST';
		return this.apiJson<ARRecord>(path, {
			method,
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify(payload)
		});
	}

	async importArFile(file: File): Promise<{ created: number; updated: number; skipped?: number }> {
		this.requireAuth(['PKD']);
		const form = new FormData();
		form.append('file', file);
		return this.apiJson('/admin/ar/import', { method: 'POST', body: form });
	}

	async deleteAr(arId: number): Promise<void> {
		this.requireAuth(['PKD']);
		await this.apiJson(`/admin/ar/${arId}`, { method: 'DELETE' });
		await this.hydrateFromBackend();
	}

	async fetchWpList(opts: { search?: string; section_id?: string; ar_id?: string; page?: number; page_size?: number } = {}): Promise<{ items: WPRecord[]; total: number; page: number; page_size: number }> {
		if (!this.isLiveApi) return { items: [], total: 0, page: 1, page_size: 50 };
		this.requireAuth(['PENGAWASAN', 'PKD']);
		const params = new URLSearchParams({
			page: String(opts.page ?? 1),
			page_size: String(opts.page_size ?? 50)
		});
		if (opts.search?.trim()) params.set('search', opts.search.trim());
		if (opts.section_id) params.set('section_id', opts.section_id);
		if (opts.ar_id) params.set('ar_id', opts.ar_id);
		return this.apiJson(`/admin/wp?${params.toString()}`);
	}

	async saveWp(payload: {
		id?: number;
		npwp_nik?: string;
		npwp16?: string | null;
		nik?: string | null;
		nama_wp: string;
		alamat?: string | null;
		kelurahan?: string | null;
		kecamatan?: string | null;
		kabupaten?: string | null;
		status_wp?: string | null;
		jenis_wp?: string | null;
		assigned_section_id?: number | null;
		assigned_ar_id?: number | null;
	}): Promise<WPRecord> {
		this.requireAuth(['PKD']);
		const path = payload.id ? `/admin/wp/${payload.id}` : '/admin/wp';
		const method = payload.id ? 'PATCH' : 'POST';
		return this.apiJson<WPRecord>(path, {
			method,
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify(payload)
		});
	}

	async bulkAssignWp(wp_ids: number[], assigned_section_id: number | null, assigned_ar_id: number | null): Promise<void> {
		this.requireAuth(['PKD']);
		await this.apiJson('/admin/wp/bulk-assign', {
			method: 'POST',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify({ wp_ids, assigned_section_id, assigned_ar_id })
		});
	}

	async importWpFile(file: File): Promise<{ created: number; updated: number; ars_created?: number }> {
		this.requireAuth(['PKD']);
		const form = new FormData();
		form.append('file', file);
		return this.apiJson('/admin/wp/import', { method: 'POST', body: form });
	}

	async deleteWp(wpId: number): Promise<void> {
		this.requireAuth(['PKD']);
		await this.apiJson(`/admin/wp/${wpId}`, { method: 'DELETE' });
	}

	async fetchDashboardSummary(filter: DashboardFilter): Promise<DashboardSummary> {
		if (!this.isLiveApi) return this.getDashboardSummary(filter);
		this.requireAuth(['PENGAWASAN', 'PKD']);
		const params = this.buildDashboardQueryParams(filter);
		return this.apiJson<DashboardSummary>(`/dashboard/summary?${params.toString()}`);
	}

	async fetchMonthlyTrends(filter: DashboardFilter): Promise<MonthlyTrendPoint[]> {
		if (!this.isLiveApi) return this.getMonthlyTrends(filter);
		this.requireAuth(['PENGAWASAN', 'PKD']);
		const params = this.buildDashboardQueryParams({ ...filter, month: null, months: undefined });
		return this.apiJson<MonthlyTrendPoint[]>(`/dashboard/trends?${params.toString()}`);
	}

	async fetchBreakdowns(filter: DashboardFilter): Promise<{
		byJenis: BreakdownItem[];
		byKecamatan: BreakdownItem[];
		byPpat: BreakdownItem[];
		bySection: BreakdownItem[];
		distinctKecamatan: string[];
		distinctKelurahan: string[];
	}> {
		if (!this.isLiveApi) return this.getBreakdowns(filter);
		this.requireAuth(['PENGAWASAN', 'PKD']);
		const params = this.buildDashboardQueryParams(filter);
		const res = await this.apiJson<{
			byJenis: BreakdownItem[];
			byKecamatan: BreakdownItem[];
			byPpat: BreakdownItem[];
			bySection: BreakdownItem[];
			distinctKecamatan?: string[];
			distinctKelurahan?: string[];
		}>(`/dashboard/breakdown?${params.toString()}`);
		return {
			...res,
			distinctKecamatan:
				res.distinctKecamatan ??
				res.byKecamatan
					.map((k) => k.label)
					.filter((k) => k !== 'Tidak disebutkan')
					.sort(),
			distinctKelurahan: res.distinctKelurahan ?? []
		};
	}

	async fetchTransactions(
		filter: DashboardFilter,
		opts: {
			page: number;
			pageSize: number;
			sortBy?:
				| 'tgl_akta'
				| 'nilai_pengalihan'
				| 'total_njop'
				| 'jumlah_setoran'
				| 'no_akta'
				| 'ppat_nama'
				| 'status';
			sortDir?: 'asc' | 'desc';
		}
	): Promise<TransactionListResponse> {
		if (!this.isLiveApi) {
			const fallbackSort =
				opts.sortBy === 'ppat_nama' || opts.sortBy === 'status' ? 'tgl_akta' : opts.sortBy;
			return this.queryTransactions(filter, { ...opts, sortBy: fallbackSort });
		}
		this.requireAuth(['PENGAWASAN', 'PKD']);
		const params = this.buildDashboardQueryParams(filter);
		params.set('page', String(opts.page));
		params.set('page_size', String(Math.min(5000, Math.max(1, opts.pageSize))));
		if (opts.sortBy) params.set('sort_by', opts.sortBy);
		if (opts.sortDir) params.set('sort_dir', opts.sortDir);
		return this.apiJson<TransactionListResponse>(`/transactions?${params.toString()}`);
	}

	queryTransactions(
		filter: DashboardFilter,
		opts: {
			page: number;
			pageSize: number;
			sortBy?: 'tgl_akta' | 'nilai_pengalihan' | 'total_njop' | 'jumlah_setoran' | 'no_akta';
			sortDir?: 'asc' | 'desc';
		}
	): TransactionListResponse {
		const filtered = this.filterActiveTransactions(filter);
		const sortBy = opts.sortBy ?? 'tgl_akta';
		const dir = opts.sortDir === 'asc' ? 1 : -1;

		const sorted = [...filtered].sort((a, b) => {
			if (sortBy === 'nilai_pengalihan') return (a.nilai_pengalihan - b.nilai_pengalihan) * dir;
			if (sortBy === 'total_njop') return (a.total_njop - b.total_njop) * dir;
			if (sortBy === 'jumlah_setoran') return (a.jumlah_setoran - b.jumlah_setoran) * dir;
			if (sortBy === 'no_akta') return a.no_akta.localeCompare(b.no_akta) * dir;
			return a.tgl_akta.localeCompare(b.tgl_akta) * dir;
		});

		const start = (opts.page - 1) * opts.pageSize;
		return {
			items: sorted.slice(start, start + opts.pageSize),
			total: sorted.length,
			page: opts.page,
			page_size: opts.pageSize,
			sum_nilai_pengalihan: sorted.reduce((a, r) => a + r.nilai_pengalihan, 0),
			sum_total_njop: sorted.reduce((a, r) => a + r.total_njop, 0),
			sum_setoran: sorted.reduce((a, r) => a + r.jumlah_setoran, 0)
		};
	}

	async exportScopedTransactions(filter: DashboardFilter, format: 'xlsx' | 'csv'): Promise<number> {
		const user = this.requireAuth(['PENGAWASAN', 'PKD']);
		const scopeSlug =
			user.role === 'PENGAWASAN'
				? (user.section_name ?? 'Pengawasan').replace(/\s+/g, '_')
				: 'KPP734_Global';
		const periodSlug = filter.month
			? `${filter.year}_${String(filter.month).padStart(2, '0')}`
			: `${filter.year}`;
		const fallbackName = `Transaksi_PPAT_${scopeSlug}_${periodSlug}.${format}`;

		if (this.isLiveApi) {
			const params = this.buildDashboardQueryParams(filter);
			params.set('format', format);
			try {
				const { filename: fname, exportCount } = await this.downloadViaFetch(
					`/transactions/export?${params.toString()}`,
					fallbackName
				);
				const count = exportCount ?? 0;
				this.showToast(`Download selesai: ${fname} (${count} baris).`, 'success');
				return count;
			} catch (err) {
				const msg = err instanceof Error ? err.message : 'Gagal mengunduh berkas.';
				this.showToast(msg, 'error');
				throw err;
			}
		}

		const rows = this.filterActiveTransactions(filter);
		if (format === 'xlsx') {
			await exportTransactionsToXlsx(rows, fallbackName);
		} else {
			exportTransactionsToCsv(rows, fallbackName);
		}

		this.recordAudit(
			'DATA_EXPORT',
			'TRANSACTIONS',
			scopeSlug,
			`Ekspor ${rows.length} baris transaksi olahan ke ${fallbackName}`
		);
		this.persist();
		this.showToast(`Download selesai: ${fallbackName} (${rows.length} baris).`, 'success');
		return rows.length;
	}

	// ==================== PKD BATCH ARCHIVE & RAW SOFT COPY ====================
	listAllBatchesForPkd(opts?: {
		sectionFilter?: SectionKey[];
		search?: string;
	}): ReportBatch[] {
		this.requireAuth(['PKD']);
		const q = (opts?.search ?? '').trim().toLowerCase();
		return this.db.batches.filter((b) => {
			if (b.status !== 'COMMITTED') return false;
			if (!b.is_active_version) return false;
			if (opts?.sectionFilter?.length && !opts.sectionFilter.includes(b.assigned_section_id ?? 'UNASSIGNED')) return false;
			if (q) {
				const hay = `${b.nama_notaris} ${b.nik_notaris} ${b.original_filename} ${b.file_sha256}`.toLowerCase();
				if (!hay.includes(q)) return false;
			}
			return true;
		});
	}

	async downloadComplianceExcel(
		year: number,
		sectionIds: SectionKey[] = [],
		ppatIds: number[] = []
	): Promise<string> {
		this.requireAuth(['PENGAWASAN', 'PKD']);
		const params = new URLSearchParams({ year: String(year) });
		if (sectionIds.length) params.set('section_id', sectionIds.join(','));
		if (ppatIds.length) params.set('ppat_ids', ppatIds.join(','));
		const { filename } = await this.downloadViaFetch(
			`/dashboard/compliance/export?${params.toString()}`,
			`Kepatuhan_Pelaporan_PPAT_${year}.xlsx`
		);
		this.showToast(`Download selesai: ${filename}`, 'success');
		return filename;
	}

	async changePassword(currentPassword: string, newPassword: string): Promise<void> {
		this.requireAuth(['PELAYANAN', 'PENGAWASAN', 'PKD']);
		await this.apiJson('/auth/change-password', {
			method: 'POST',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify({ current_password: currentPassword, new_password: newPassword })
		});
		this.showToast('Password berhasil diperbarui.', 'success');
	}

	async downloadAdminTemplate(kind: 'ar' | 'wp'): Promise<string> {
		this.requireAuth(['PKD']);
		const fallback = kind === 'ar' ? 'Contoh_Import_Master_AR.xlsx' : 'Contoh_Import_Master_WP.xlsx';
		const { filename } = await this.downloadViaFetch(`/admin/${kind}/template`, fallback);
		return filename;
	}

	async downloadAdminExport(
		kind: 'ar' | 'wp',
		opts: { search?: string; section_id?: string; ar_id?: string } = {}
	): Promise<string> {
		this.requireAuth(['PKD']);
		const params = new URLSearchParams();
		if (opts.search?.trim()) params.set('search', opts.search.trim());
		if (opts.section_id) params.set('section_id', opts.section_id);
		if (opts.ar_id) params.set('ar_id', opts.ar_id);
		const qs = params.toString();
		const fallback = kind === 'ar' ? 'Master_File_AR.xlsx' : 'Master_File_WP.xlsx';
		const { filename } = await this.downloadViaFetch(
			`/admin/${kind}/export${qs ? `?${qs}` : ''}`,
			fallback
		);
		this.showToast(`Download selesai: ${filename}`, 'success');
		return filename;
	}

	async downloadRawSoftCopy(batchId: number): Promise<string> {
		this.requireAuth(['PKD']);
		const batch = this.db.batches.find((b) => b.id === batchId && b.status === 'COMMITTED');
		if (this.isLiveApi) {
			try {
				const { filename: fname } = await this.downloadViaFetch(
					`/batches/${batchId}/raw-download`,
					batch?.original_filename ?? `Laporan_PPAT_${batchId}.xlsx`
				);
				this.showToast(`Download selesai: ${fname}`, 'success');
				return fname;
			} catch (err) {
				const msg = err instanceof Error ? err.message : 'Gagal mengunduh berkas asli.';
				this.showToast(msg, 'error');
				throw err;
			}
		}
		if (!batch) {
			throw new Error('Arsip batch tidak ditemukan.');
		}

		let blob = rawFileBlobs.get(batch.id);
		if (!blob) {
			const batchRows = this.db.transactions
				.filter((t) => t.batch_id === batch.id)
				.sort((a, b) => a.row_no - b.row_no);
			blob = await buildRawTemplateWorkbookBlob({
				nama_notaris: batch.nama_notaris,
				nik_notaris: batch.nik_notaris,
				period_month: batch.period_month,
				period_year: batch.period_year,
				rows: batchRows
			});
		}

		triggerDownload(blob, batch.original_filename);
		this.recordAudit(
			'RAW_DOWNLOAD',
			'REPORT_BATCH',
			String(batch.id),
			`Unduh raw soft copy Excel "${batch.original_filename}" (SHA-256 ${batch.file_sha256.slice(0, 10)})`
		);
		this.persist();
		this.showToast(`Download selesai: ${batch.original_filename}`, 'success');
		return batch.original_filename;
	}

	// ==================== MASTER PPAT & ASSIGNMENT (/api/v1/ppat/*) ====================
	async createPpat(input: {
		nik_notaris: string;
		nama_notaris: string;
		wilayah_kerja: string;
		kabupaten?: string | null;
		assigned_section_id: number | null;
		assigned_ar_id?: number | null;
	}): Promise<PPATRecord> {
		const user = this.requireAuth(['PKD']);
		if (this.isLiveApi) {
			const created = await this.apiJson<PPATRecord>('/ppat', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify(input)
			});
			await this.hydrateFromBackend();
			return created;
		}
		const cleanNik = input.nik_notaris.trim().replace(/\s+/g, '');
		if (!/^\d{16}$/.test(cleanNik)) {
			throw new Error('NIK Notaris wajib terdiri dari tepat 16 digit angka.');
		}
		if (this.db.ppats.some((p) => p.nik_notaris === cleanNik)) {
			throw new Error(`NIK Notaris ${cleanNik} sudah terdaftar di Master Data PPAT.`);
		}
		if (!input.nama_notaris.trim()) {
			throw new Error('Nama PPAT/Notaris wajib diisi.');
		}

		const sec = this.db.sections.find(
			(s) => s.id === input.assigned_section_id && s.section_type === 'PENGAWASAN'
		);
		const nextId = Math.max(0, ...this.db.ppats.map((p) => p.id)) + 1;
		const record: PPATRecord = {
			id: nextId,
			nik_notaris: cleanNik,
			nama_notaris: input.nama_notaris.trim(),
			wilayah_kerja: input.wilayah_kerja.trim() || 'Kab. Tanah Bumbu / Kotabaru',
			assigned_section_id: sec?.id ?? null,
			assigned_section_name: sec?.name ?? null,
			status: sec ? 'ASSIGNED' : 'UNASSIGNED',
			auto_created: false,
			active_batches_count: 0,
			total_akta_ytd: 0,
			total_nilai_ytd: 0,
			last_reported_period: null,
			updated_at: new Date().toISOString()
		};
		this.db.ppats = [record, ...this.db.ppats];

		if (sec) {
			this.db.assignment_history = [
				{
					id: Math.max(0, ...this.db.assignment_history.map((h) => h.id)) + 1,
					ppat_id: record.id,
					from_section_id: null,
					from_section_name: null,
					to_section_id: sec.id,
					to_section_name: sec.name,
					assigned_by_name: user.full_name,
					reason: 'Pendaftaran Master PPAT baru oleh Seksi PKD',
					assigned_at: new Date().toISOString()
				},
				...this.db.assignment_history
			];
		}

		this.recordAudit(
			'PPAT_CREATE',
			'PPAT_MASTER',
			String(record.id),
			`Tambah Master PPAT "${record.nama_notaris}" (NIK ${record.nik_notaris})`
		);
		this.persist();
		return record;
	}

	async updatePpat(
		ppatId: number,
		patch: { nama_notaris?: string; wilayah_kerja?: string; kabupaten?: string | null; assigned_ar_id?: number | null; status?: PPATStatus }
	): Promise<PPATRecord> {
		const user = this.requireAuth(['PKD']);
		if (this.isLiveApi) {
			const updated = await this.apiJson<PPATRecord>(`/ppat/${ppatId}`, {
				method: 'PATCH',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify(patch)
			});
			await this.hydrateFromBackend();
			return updated;
		}
		const ppat = this.db.ppats.find((p) => p.id === ppatId);
		if (!ppat) throw new Error('Data PPAT tidak ditemukan.');
		if (patch.status === 'ASSIGNED' && ppat.assigned_section_id === null) {
			throw new Error(
				'Pilih Seksi Pengawasan terlebih dahulu melalui menu Tugaskan Seksi sebelum mengaktifkan status ASSIGNED.'
			);
		}
		if (patch.nama_notaris !== undefined && patch.nama_notaris.trim()) {
			ppat.nama_notaris = patch.nama_notaris.trim();
			for (const b of this.db.batches) {
				if (b.ppat_id === ppat.id) b.nama_notaris = ppat.nama_notaris;
			}
			for (const t of this.db.transactions) {
				if (t.ppat_id === ppat.id) t.ppat_nama = ppat.nama_notaris;
			}
		}
		if (patch.wilayah_kerja !== undefined) ppat.wilayah_kerja = patch.wilayah_kerja.trim();
		if (patch.status !== undefined) {
			if (patch.status === 'UNASSIGNED' && ppat.assigned_section_id !== null) {
				const prevId = ppat.assigned_section_id;
				const prevName = ppat.assigned_section_name;
				ppat.assigned_section_id = null;
				ppat.assigned_section_name = null;
				for (const b of this.db.batches) {
					if (b.ppat_id === ppat.id) {
						b.assigned_section_id = null;
						b.assigned_section_name = null;
					}
				}
				for (const t of this.db.transactions) {
					if (t.ppat_id === ppat.id) {
						t.section_id = null;
						t.section_name = null;
					}
				}
				this.db.assignment_history = [
					{
						id: Math.max(0, ...this.db.assignment_history.map((h) => h.id)) + 1,
						ppat_id: ppat.id,
						from_section_id: prevId,
						from_section_name: prevName,
						to_section_id: null,
						to_section_name: null,
						assigned_by_name: user.full_name,
						reason: 'Status diubah ke Belum Ditugaskan oleh Seksi PKD',
						assigned_at: new Date().toISOString()
					},
					...this.db.assignment_history
				];
			}
			ppat.status = patch.status;
		}
		ppat.updated_at = new Date().toISOString();

		this.recordAudit(
			'PPAT_UPDATE',
			'PPAT_MASTER',
			String(ppat.id),
			`Perbarui Master PPAT "${ppat.nama_notaris}" (${ppat.status})`
		);
		this.persist();
		return ppat;
	}

	async assignPpatsToSection(
		ppatIds: number[],
		sectionId: number | null,
		reason: string,
		opts?: { assigned_ar_id?: number | null; kabupaten?: string | null }
	): Promise<void> {
		const user = this.requireAuth(['PKD']);
		if (this.isLiveApi) {
			const body: Record<string, unknown> = { ppat_ids: ppatIds, section_id: sectionId, reason };
			if (opts && 'assigned_ar_id' in opts) body.assigned_ar_id = opts.assigned_ar_id;
			if (opts && 'kabupaten' in opts) body.kabupaten = opts.kabupaten;
			await this.apiJson('/ppat/bulk-assign', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify(body)
			});
			await this.hydrateFromBackend();
			return;
		}
		const targetSec =
			sectionId !== null
				? this.db.sections.find((s) => s.id === sectionId && s.section_type === 'PENGAWASAN') ?? null
				: null;
		if (sectionId !== null && !targetSec) {
			throw new Error('Seksi Pengawasan tujuan tidak valid.');
		}

		for (const id of ppatIds) {
			const ppat = this.db.ppats.find((p) => p.id === id);
			if (!ppat) continue;
			const prevId = ppat.assigned_section_id;
			const prevName = ppat.assigned_section_name;
			const expectedStatus: PPATStatus = targetSec ? 'ASSIGNED' : 'UNASSIGNED';
			if (
				prevId === (targetSec?.id ?? null) &&
				(ppat.status === 'INACTIVE' || ppat.status === expectedStatus)
			) {
				continue;
			}

			ppat.assigned_section_id = targetSec?.id ?? null;
			ppat.assigned_section_name = targetSec?.name ?? null;
			if (ppat.status !== 'INACTIVE') {
				ppat.status = expectedStatus;
			}
			ppat.updated_at = new Date().toISOString();

			// Synchronize existing batches & transactions so scoped Seksi Pengawasan sees updated jurisdiction immediately
			for (const b of this.db.batches) {
				if (b.ppat_id === ppat.id) {
					b.assigned_section_id = ppat.assigned_section_id;
					b.assigned_section_name = ppat.assigned_section_name;
				}
			}
			for (const t of this.db.transactions) {
				if (t.ppat_id === ppat.id) {
					t.section_id = ppat.assigned_section_id;
					t.section_name = ppat.assigned_section_name;
				}
			}

			this.db.assignment_history = [
				{
					id: Math.max(0, ...this.db.assignment_history.map((h) => h.id)) + 1,
					ppat_id: ppat.id,
					from_section_id: prevId,
					from_section_name: prevName,
					to_section_id: targetSec?.id ?? null,
					to_section_name: targetSec?.name ?? null,
					assigned_by_name: user.full_name,
					reason: reason.trim() || 'Penugasan wilayah pengawasan oleh Seksi PKD',
					assigned_at: new Date().toISOString()
				},
				...this.db.assignment_history
			];

			this.recordAudit(
				'PPAT_ASSIGN',
				'PPAT_MASTER',
				String(ppat.id),
				`Penugasan "${ppat.nama_notaris}" dari ${prevName ?? 'Belum Di-assign'} ke ${targetSec?.name ?? 'Belum Di-assign'}`
			);
		}
		this.persist();
	}

	getPpatHistory(ppatId: number): PPATAssignmentHistory[] {
		this.requireAuth(['PKD']);
		return this.db.assignment_history.filter((h) => h.ppat_id === ppatId);
	}

	// ==================== ADMIN SECTIONS, USERS, TEMPLATES & AUDIT ====================
	async saveSection(input: { id?: number; code: string; name: string; section_type: SectionType; is_active: boolean }): Promise<void> {
		this.requireAuth(['PKD']);
		if (this.isLiveApi) {
			const path = input.id ? `/admin/sections/${input.id}` : '/admin/sections';
			await this.apiJson(path, {
				method: input.id ? 'PATCH' : 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify(input)
			});
			await this.hydrateFromBackend();
			return;
		}
		const code = input.code.trim().toUpperCase().replace(/\s+/g, '_');
		if (!code || !input.name.trim()) throw new Error('Kode dan nama seksi wajib diisi.');

		if (input.id) {
			const sec = this.db.sections.find((s) => s.id === input.id);
			if (!sec) throw new Error('Seksi tidak ditemukan.');
			sec.code = code;
			sec.name = input.name.trim();
			sec.section_type = input.section_type;
			sec.is_active = input.is_active;
			sec.updated_at = new Date().toISOString();
			this.recomputePpatMetrics();
			this.recordAudit('SECTION_UPDATE', 'SECTION', String(sec.id), `Perbarui seksi "${sec.name}"`);
		} else {
			if (this.db.sections.some((s) => s.code === code)) {
				throw new Error(`Kode seksi ${code} sudah digunakan.`);
			}
			const nextId = Math.max(0, ...this.db.sections.map((s) => s.id)) + 1;
			this.db.sections = [
				...this.db.sections,
				{
					id: nextId,
					code,
					name: input.name.trim(),
					section_type: input.section_type,
					is_active: input.is_active,
					updated_at: new Date().toISOString()
				}
			];
			this.recordAudit('SECTION_CREATE', 'SECTION', String(nextId), `Tambah seksi baru "${input.name.trim()}"`);
		}
		this.persist();
	}

	async saveUser(input: {
		id?: number;
		username: string;
		full_name: string;
		nip: string;
		role: UserRole;
		section_id: number | null;
		password?: string;
		is_active: boolean;
	}): Promise<UserAccount | undefined> {
		this.requireAuth(['PKD']);
		if (this.isLiveApi) {
			const path = input.id ? `/admin/users/${input.id}` : '/admin/users';
			const saved = await this.apiJson<UserAccount>(path, {
				method: input.id ? 'PATCH' : 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify(input)
			});
			await this.hydrateFromBackend();
			return saved;
		}
		const uname = input.username.trim().toLowerCase();
		if (!uname || !input.full_name.trim()) {
			throw new Error('Username dan nama lengkap pegawai wajib diisi.');
		}
		if (input.role === 'PENGAWASAN' && !input.section_id) {
			throw new Error('Pegawai berperan PENGAWASAN wajib ditempatkan pada salah satu Seksi Pengawasan.');
		}
		const sec = this.db.sections.find((s) => s.id === input.section_id) ?? null;

		if (input.id) {
			const u = this.db.users.find((x) => x.id === input.id);
			if (!u) throw new Error('Akun pegawai tidak ditemukan.');
			u.full_name = input.full_name.trim();
			u.nip = input.nip.trim() || null;
			u.role = input.role;
			u.section_id = sec?.id ?? null;
			u.section_name = sec?.name ?? null;
			u.is_active = input.is_active;
			if (input.password && input.password.trim()) {
				this.db.passwords[u.username] = input.password.trim();
			}
			this.recordAudit('USER_UPDATE', 'USER', String(u.id), `Perbarui akun pegawai "${u.username}" (${u.role})`);
		} else {
			if (this.db.users.some((x) => x.username === uname)) {
				throw new Error(`Username "${uname}" sudah terdaftar.`);
			}
			if (!input.password || input.password.trim().length < 6) {
				throw new Error('Kata sandi akun baru minimal 6 karakter.');
			}
			const nextId = Math.max(0, ...this.db.users.map((x) => x.id)) + 1;
			this.db.users = [
				...this.db.users,
				{
					id: nextId,
					username: uname,
					full_name: input.full_name.trim(),
					nip: input.nip.trim() || null,
					role: input.role,
					section_id: sec?.id ?? null,
					section_name: sec?.name ?? null,
					is_active: input.is_active,
					last_login_at: null
				}
			];
			this.db.passwords[uname] = input.password.trim();
			this.recordAudit('USER_CREATE', 'USER', String(nextId), `Buat akun pegawai "${uname}" (${input.role})`);
		}
		this.persist();
	}

	async deleteUser(userId: number): Promise<void> {
		const me = this.requireAuth(['PKD']);
		if (this.isLiveApi) {
			await this.apiJson(`/admin/users/${userId}`, { method: 'DELETE' });
			await this.hydrateFromBackend();
			return;
		}
		if (userId === me.id) {
			throw new Error('Tidak dapat menghapus akun yang sedang digunakan login.');
		}
		const target = this.db.users.find((u) => u.id === userId);
		if (!target) throw new Error('Akun pegawai tidak ditemukan.');
		const activePkd = this.db.users.filter((u) => u.role === 'PKD' && u.is_active).length;
		if (target.role === 'PKD' && target.is_active && activePkd <= 1) {
			throw new Error('Tidak dapat menghapus satu-satunya administrator PKD aktif.');
		}
		const hasHistory =
			this.db.batches.some((b) => b.uploaded_by === userId) ||
			this.db.audit_logs.some((a) => a.user_id === userId);
		if (hasHistory) {
			throw new Error(
				`Akun "${target.username}" sudah memiliki riwayat aktivitas/audit sehingga tidak dapat dihapus permanen. Gunakan Nonaktifkan akun untuk memblokir akses masuk.`
			);
		}
		this.db.users = this.db.users.filter((u) => u.id !== userId);
		delete this.db.passwords[target.username];
		this.recordAudit('USER_DELETE', 'USER', String(userId), `Hapus permanen akun pegawai "${target.username}" (${target.role})`);
		this.persist();
	}

	async updateMappingTemplate(patch: Partial<MappingTemplate>): Promise<void> {
		const user = this.requireAuth(['PKD']);
		if (this.isLiveApi) {
			await this.apiJson('/admin/mapping-templates', {
				method: 'PUT',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify(patch)
			});
			await this.hydrateFromBackend();
			return;
		}
		this.template = {
			...this.template,
			...patch,
			updated_by_name: user.full_name,
			updated_at: new Date().toISOString()
		};
		this.recordAudit(
			'TEMPLATE_UPDATE',
			'MAPPING_TEMPLATE',
			String(this.template.id),
			`Perbarui konfigurasi pemetaan Excel & parameter anomali PPh (${this.template.pph_rate_pct}% ± ${this.template.pph_tolerance_pct}%)`
		);
		this.persist();
	}
}

export const appService = new AppService();
