import type * as XLSXTypes from 'xlsx';
import { colIndexToLetter, monthLabel, parseMonthInput } from './format.ts';

type XLSXModule = typeof XLSXTypes;
let xlsxPromise: Promise<XLSXModule> | null = null;
function loadXlsx(): Promise<XLSXModule> {
	return (xlsxPromise ??= import('xlsx'));
}
import type {
	AvailableExcelColumn,
	CanonicalFieldKey,
	ColumnMappingEntry,
	JenisTransaksiCode,
	MappingMode,
	MappingTemplate,
	PPATTransaction,
	ValidationIssue
} from './types.ts';

export interface CanonicalFieldSpec {
	key: CanonicalFieldKey;
	petunjuk_no: string;
	default_col: number;
	label: string;
	required: boolean;
}

export const CANONICAL_FIELDS: CanonicalFieldSpec[] = [
	{ key: 'row_no', petunjuk_no: '(5)', default_col: 0, label: 'No. urut', required: true },
	{ key: 'no_akta', petunjuk_no: '(6)', default_col: 1, label: 'Akta > No. akta', required: true },
	{ key: 'tgl_akta', petunjuk_no: '(7)', default_col: 2, label: 'Akta > Tanggal akta', required: true },
	{ key: 'jenis_transaksi', petunjuk_no: '(8)', default_col: 3, label: 'Jenis transaksi', required: true },
	{ key: 'penjual_nama', petunjuk_no: '(9)', default_col: 4, label: 'Penjual > Nama', required: true },
	{ key: 'penjual_npwp_nik', petunjuk_no: '(10)', default_col: 5, label: 'Penjual > NPWP/NIK', required: false },
	{ key: 'penjual_alamat', petunjuk_no: '(11)', default_col: 6, label: 'Penjual > Alamat', required: false },
	{ key: 'penjual_desa_kel', petunjuk_no: '(12)', default_col: 7, label: 'Penjual > Desa/Kel', required: false },
	{ key: 'penjual_kec', petunjuk_no: '(13)', default_col: 8, label: 'Penjual > Kecamatan', required: false },
	{ key: 'pembeli_nama', petunjuk_no: '(14)', default_col: 9, label: 'Pembeli > Nama', required: true },
	{ key: 'pembeli_npwp_nik', petunjuk_no: '(15)', default_col: 10, label: 'Pembeli > NPWP/NIK', required: false },
	{ key: 'pembeli_alamat', petunjuk_no: '(16)', default_col: 11, label: 'Pembeli > Alamat', required: false },
	{ key: 'pembeli_desa_kel', petunjuk_no: '(17)', default_col: 12, label: 'Pembeli > Desa/Kel', required: false },
	{ key: 'pembeli_kec', petunjuk_no: '(18)', default_col: 13, label: 'Pembeli > Kecamatan', required: false },
	{ key: 'jenis_nomor_hak', petunjuk_no: '(19)', default_col: 14, label: 'Jenis dan Nomor Hak', required: false },
	{ key: 'objek_alamat', petunjuk_no: '(20)', default_col: 15, label: 'Alamat tanah/bangunan', required: false },
	{ key: 'objek_desa_kel', petunjuk_no: '(21)', default_col: 16, label: 'Desa/Kel tanah/bangunan', required: false },
	{ key: 'objek_kec', petunjuk_no: '(22)', default_col: 17, label: 'Kecamatan tanah/bangunan', required: false },
	{ key: 'luas_tanah_m2', petunjuk_no: '(23)', default_col: 18, label: 'Luas > Tanah (m²)', required: false },
	{ key: 'luas_bangunan_m2', petunjuk_no: '(24)', default_col: 19, label: 'Luas > Bangunan (m²)', required: false },
	{ key: 'nop', petunjuk_no: '(25)', default_col: 20, label: 'NOP', required: false },
	{ key: 'njop_tanah', petunjuk_no: '(26)', default_col: 21, label: 'NJOP > Tanah (Rp)', required: false },
	{ key: 'njop_bangunan', petunjuk_no: '(27)', default_col: 22, label: 'NJOP > Bangunan (Rp)', required: false },
	{ key: 'nilai_pengalihan', petunjuk_no: '(28)', default_col: 23, label: 'Nilai pengalihan (Rp)', required: true },
	{ key: 'ntpn', petunjuk_no: '(29)', default_col: 24, label: 'Bukti setoran > NTPN', required: false },
	{ key: 'tgl_penyetoran', petunjuk_no: '(30)', default_col: 25, label: 'Bukti setoran > Tgl setor', required: false },
	{ key: 'jumlah_setoran', petunjuk_no: '(31)', default_col: 26, label: 'Bukti setoran > Jumlah (Rp)', required: false },
	{ key: 'keterangan', petunjuk_no: '(32)', default_col: 27, label: 'Keterangan', required: false }
];

export const DEFAULT_MAPPING_TEMPLATE: MappingTemplate = {
	id: 1,
	name: 'Template Baku PMK 261/PMK.03/2016 (KPP 734)',
	sheet_name: 'Format',
	header_row_index: 5,
	data_start_row: 8,
	pph_rate_pct: 2.5,
	pph_tolerance_pct: 0.05,
	ntpn_exempt_codes: ['APHT', 'WARIS'],
	aliases: {
		row_no: ['no.', 'no', '(5)', 'nomor urut'],
		no_akta: ['akta no. akta', 'no. akta', 'nomor akta', '(6)'],
		tgl_akta: ['akta tgl akta', 'tgl akta', 'tanggal akta', '(7)'],
		jenis_transaksi: ['jenis transaksi', 'jenis peralihan', '(8)'],
		penjual_nama: ['identitas penjual nama', 'nama penjual', 'pihak mengalihkan nama', '(9)'],
		penjual_npwp_nik: ['identitas penjual npwp/nik', 'npwp/nik penjual', 'nik penjual', '(10)'],
		penjual_alamat: ['identitas penjual alamat', 'alamat penjual', '(11)'],
		penjual_desa_kel: ['identitas penjual desa/kel', 'desa penjual', '(12)'],
		penjual_kec: ['identitas penjual kec', 'kecamatan penjual', '(13)'],
		pembeli_nama: ['identitas pembeli nama', 'nama pembeli', 'pihak menerima nama', '(14)'],
		pembeli_npwp_nik: ['identitas pembeli npwp/nik', 'npwp/nik pembeli', 'nik pembeli', '(15)'],
		pembeli_alamat: ['identitas pembeli alamat', 'alamat pembeli', '(16)'],
		pembeli_desa_kel: ['identitas pembeli desa/kel', 'desa pembeli', '(17)'],
		pembeli_kec: ['identitas pembeli kec', 'kecamatan pembeli', '(18)'],
		jenis_nomor_hak: ['jenis dan nomor hak', 'jenis & nomor hak', 'jenis nomor hak', 'nomor hak', 'jenis hak', '(19)'],
		objek_alamat: ['alamat tanah/bangunan', 'letak tanah dan bangunan', 'alamat objek', '(20)'],
		objek_desa_kel: ['desa/kel tanah bangunan', 'desa objek', 'kelurahan tanah', '(21)'],
		objek_kec: ['kec tanah bangunan', 'kecamatan tanah bangunan', 'kecamatan objek', '(22)'],
		luas_tanah_m2: ['luas tanah', 'luas tanah m2', '(23)'],
		luas_bangunan_m2: ['luas bangunan', 'luas bangunan m2', '(24)'],
		nop: ['nop', 'nomor objek pajak', '(25)'],
		njop_tanah: ['njop tanah', '(26)'],
		njop_bangunan: ['njop bangunan', '(27)'],
		nilai_pengalihan: ['nilai pengalihan', 'harga transaksi', 'nilai transaksi', '(28)'],
		ntpn: ['bukti penyetoran ntpn', 'ntpn', 'nomor transaksi penerimaan negara', '(29)'],
		tgl_penyetoran: ['bukti penyetoran tgl penyetoran', 'tgl penyetoran', 'tanggal setor', '(30)'],
		jumlah_setoran: ['bukti penyetoran jumlah', 'jumlah setoran', 'pph dibayar', '(31)'],
		keterangan: ['ket', 'keterangan', '(32)']
	},
	updated_by_name: 'Admin PKD',
	updated_at: '2026-12-01T08:30:00+08:00'
};

export const JENIS_TRANSAKSI_LABELS: Record<JenisTransaksiCode, string> = {
	PENJUALAN: 'Penjualan',
	TUKAR_MENUKAR: 'Tukar menukar',
	PELEPASAN_HAK: 'Pelepasan hak',
	PENYERAHAN_HAK: 'Penyerahan hak',
	LELANG: 'Lelang',
	HIBAH: 'Hibah',
	WARIS: 'Waris',
	APHT: 'APHT',
	SEWA: 'Sewa',
	PENGALIHAN_SAHAM: 'Pengalihan saham',
	LAINNYA: 'Cara lain (PMK 261/2016)'
};

export function normalizeJenisTransaksi(raw: string): JenisTransaksiCode {
	const s = raw.trim().toLowerCase();
	if (s.includes('apht') || s.includes('hak tanggungan')) return 'APHT';
	if (s.includes('jual') || s.includes('penjualan') || s.includes('ajb')) return 'PENJUALAN';
	if (s.includes('tukar')) return 'TUKAR_MENUKAR';
	if (s.includes('pelepasan')) return 'PELEPASAN_HAK';
	if (s.includes('penyerahan')) return 'PENYERAHAN_HAK';
	if (s.includes('lelang')) return 'LELANG';
	if (s.includes('hibah')) return 'HIBAH';
	if (s.includes('waris')) return 'WARIS';
	if (s.includes('sewa')) return 'SEWA';
	if (s.includes('saham')) return 'PENGALIHAN_SAHAM';
	return 'LAINNYA';
}

// Pure-TS SHA-256 fallback so plain HTTP Windows intranet origins without crypto.subtle still compute real SHA-256
function sha256Fallback(bytes: Uint8Array): string {
	const K = new Uint32Array([
		0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
		0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
		0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
		0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
		0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
		0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
		0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
		0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
	]);
	const rotr = (x: number, n: number) => (x >>> n) | (x << (32 - n));
	let h0 = 0x6a09e667,
		h1 = 0xbb67ae85,
		h2 = 0x3c6ef372,
		h3 = 0xa54ff53a,
		h4 = 0x510e527f,
		h5 = 0x9b05688c,
		h6 = 0x1f83d9ab,
		h7 = 0x5be0cd19;

	const bitLen = bytes.length * 8;
	const padLen = ((bytes.length + 9 + 63) & ~63);
	const padded = new Uint8Array(padLen);
	padded.set(bytes);
	padded[bytes.length] = 0x80;
	const view = new DataView(padded.buffer);
	view.setUint32(padLen - 8, Math.floor(bitLen / 0x100000000), false);
	view.setUint32(padLen - 4, bitLen >>> 0, false);

	const w = new Uint32Array(64);
	for (let i = 0; i < padLen; i += 64) {
		for (let j = 0; j < 16; j++) w[j] = view.getUint32(i + j * 4, false);
		for (let j = 16; j < 64; j++) {
			const s0 = rotr(w[j - 15], 7) ^ rotr(w[j - 15], 18) ^ (w[j - 15] >>> 3);
			const s1 = rotr(w[j - 2], 17) ^ rotr(w[j - 2], 19) ^ (w[j - 2] >>> 10);
			w[j] = (w[j - 16] + s0 + w[j - 7] + s1) >>> 0;
		}
		let a = h0,
			b = h1,
			c = h2,
			d = h3,
			e = h4,
			f = h5,
			g = h6,
			h = h7;
		for (let j = 0; j < 64; j++) {
			const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
			const ch = (e & f) ^ (~e & g);
			const temp1 = (h + S1 + ch + K[j] + w[j]) >>> 0;
			const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
			const maj = (a & b) ^ (a & c) ^ (b & c);
			const temp2 = (S0 + maj) >>> 0;
			h = g;
			g = f;
			f = e;
			e = (d + temp1) >>> 0;
			d = c;
			c = b;
			b = a;
			a = (temp1 + temp2) >>> 0;
		}
		h0 = (h0 + a) >>> 0;
		h1 = (h1 + b) >>> 0;
		h2 = (h2 + c) >>> 0;
		h3 = (h3 + d) >>> 0;
		h4 = (h4 + e) >>> 0;
		h5 = (h5 + f) >>> 0;
		h6 = (h6 + g) >>> 0;
		h7 = (h7 + h) >>> 0;
	}
	return [h0, h1, h2, h3, h4, h5, h6, h7].map((v) => v.toString(16).padStart(8, '0')).join('');
}

export async function computeSha256Hex(buffer: ArrayBuffer): Promise<string> {
	if (typeof globalThis.crypto !== 'undefined' && globalThis.crypto.subtle) {
		const digest = await globalThis.crypto.subtle.digest('SHA-256', buffer);
		return Array.from(new Uint8Array(digest))
			.map((b) => b.toString(16).padStart(2, '0'))
			.join('');
	}
	return sha256Fallback(new Uint8Array(buffer));
}

function diceSimilarity(a: string, b: string): number {
	const s1 = a.toLowerCase().replace(/[^a-z0-9]/g, '');
	const s2 = b.toLowerCase().replace(/[^a-z0-9]/g, '');
	if (!s1 || !s2) return 0;
	if (s1 === s2) return 100;
	if (s1.length < 2 || s2.length < 2) return s1 === s2 ? 100 : 0;
	const bigrams = new Map<string, number>();
	for (let i = 0; i < s1.length - 1; i++) {
		const bg = s1.slice(i, i + 2);
		bigrams.set(bg, (bigrams.get(bg) ?? 0) + 1);
	}
	let overlap = 0;
	for (let i = 0; i < s2.length - 1; i++) {
		const bg = s2.slice(i, i + 2);
		const count = bigrams.get(bg) ?? 0;
		if (count > 0) {
			bigrams.set(bg, count - 1);
			overlap++;
		}
	}
	return Math.round(((2 * overlap) / (s1.length - 1 + (s2.length - 1))) * 100);
}

export function cleanTaxId(raw: unknown, pad16 = false): string | null {
	if (raw === null || raw === undefined) return null;
	let s = String(raw).trim().replace(/^['"`]+/, '').replace(/[\s.-]/g, '');
	if (!s) return null;
	if (/^\d+$/.test(s) && pad16 && s.length === 15) {
		s = '0' + s;
	}
	return s;
}

export function parseNumberID(raw: unknown): number | null {
	if (raw === null || raw === undefined || raw === '') return null;
	if (typeof raw === 'number') return Number.isFinite(raw) ? raw : null;
	let s = String(raw)
		.trim()
		.replace(/^[Rr][Pp]\.?\s*/, '')
		.replace(/\s+/g, '');
	if (!s || s === '-' || s === '—') return null;
	if (s.includes('.') && s.includes(',')) {
		if (s.lastIndexOf(',') > s.lastIndexOf('.')) {
			s = s.replace(/\./g, '').replace(',', '.');
		} else {
			s = s.replace(/,/g, '');
		}
	} else if (/^\d{1,3}(\.\d{3})+$/.test(s)) {
		s = s.replace(/\./g, '');
	} else if (s.includes(',') && !s.includes('.')) {
		s = s.replace(',', '.');
	}
	const num = Number(s);
	return Number.isFinite(num) ? num : null;
}

function formatValidIsoDate(year: number, month: number, day: number): string | null {
	if (!Number.isInteger(year) || !Number.isInteger(month) || !Number.isInteger(day)) return null;
	if (year < 1900 || year > 2100 || month < 1 || month > 12 || day < 1 || day > 31) return null;
	const dt = new Date(Date.UTC(year, month - 1, day));
	if (
		dt.getUTCFullYear() !== year ||
		dt.getUTCMonth() + 1 !== month ||
		dt.getUTCDate() !== day
	) {
		return null;
	}
	return `${String(year).padStart(4, '0')}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
}

export function sanitizeSpreadsheetText(raw: unknown): string {
	if (raw === null || raw === undefined) return '';
	const s = String(raw);
	const trimmed = s.replace(/^[\s\t\r\n]+/, '');
	if (trimmed && ['=', '+', '-', '@'].includes(trimmed[0])) {
		return `'${s}`;
	}
	return s;
}

export function parseDateISO(raw: unknown): string | null {
	if (raw === null || raw === undefined || raw === '') return null;
	if (raw instanceof Date && !Number.isNaN(raw.getTime())) {
		return formatValidIsoDate(raw.getFullYear(), raw.getMonth() + 1, raw.getDate());
	}
	if (typeof raw === 'number' && Number.isFinite(raw) && raw > 20000 && raw < 80000) {
		const utcMs = Math.round((raw - 25569) * 86400 * 1000);
		const dt = new Date(utcMs);
		if (!Number.isNaN(dt.getTime())) {
			return formatValidIsoDate(dt.getUTCFullYear(), dt.getUTCMonth() + 1, dt.getUTCDate());
		}
	}
	const s = String(raw).trim();
	if (!s) return null;
	const isoMatch = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})(?:\s|$|T)/);
	if (isoMatch) {
		return formatValidIsoDate(Number(isoMatch[1]), Number(isoMatch[2]), Number(isoMatch[3]));
	}
	const dmyMatch = s.match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/);
	if (dmyMatch) {
		return formatValidIsoDate(Number(dmyMatch[3]), Number(dmyMatch[2]), Number(dmyMatch[1]));
	}
	const namedMatch = s.match(/^(\d{1,2})[\s/.-]+([A-Za-z]+)[\s/.-]+(\d{4})$/);
	if (namedMatch) {
		const m = parseMonthInput(namedMatch[2]);
		if (m) {
			return formatValidIsoDate(Number(namedMatch[3]), m, Number(namedMatch[1]));
		}
	}
	return null;
}

export interface ParsedExcelResult {
	sheet_name: string;
	data_start_row: number;
	raw_nama_notaris: string;
	raw_nik_notaris: string;
	period_month: number;
	period_year: number;
	mapping_mode: MappingMode;
	column_mappings: ColumnMappingEntry[];
	available_columns: AvailableExcelColumn[];
	grid: unknown[][];
	transactions: Omit<PPATTransaction, 'id' | 'batch_id' | 'ppat_id' | 'section_id' | 'section_name' | 'version_no' | 'is_active_version'>[];
	issues: ValidationIssue[];
}

function buildResolvedGrid(XLSX: XLSXModule, ws: XLSXTypes.WorkSheet): unknown[][] {
	const rows = XLSX.utils.sheet_to_json<unknown[]>(ws, {
		header: 1,
		raw: true,
		defval: null
	});
	const merges = ws['!merges'] ?? [];
	for (const m of merges) {
		if (m.s.r > 12) continue;
		const val = rows[m.s.r]?.[m.s.c] ?? null;
		if (val === null) continue;
		for (let r = m.s.r; r <= Math.min(m.e.r, 12); r++) {
			if (!rows[r]) rows[r] = [];
			for (let c = m.s.c; c <= Math.min(m.e.c, 45); c++) {
				if (rows[r][c] === null || rows[r][c] === undefined) {
					rows[r][c] = val;
				}
			}
		}
	}
	return rows;
}

function detectMetadata(grid: unknown[][]): {
	nama_notaris: string;
	nik_notaris: string;
	period_month: number;
	period_year: number;
} {
	let nama = '';
	let nik = '';
	let month: number | null = null;
	let year: number | null = null;

	for (let r = 0; r < Math.min(6, grid.length); r++) {
		const row = grid[r] ?? [];
		for (let c = 0; c < Math.min(12, row.length); c++) {
			const cell = row[c];
			if (cell === null || cell === undefined) continue;
			const label = String(cell).trim().toUpperCase();
			const findNextValue = (startCol: number, stopWords: string[]) => {
				for (let k = startCol; k < Math.min(startCol + 5, row.length); k++) {
					const v = row[k];
					if (v === null || v === undefined) continue;
					const vs = String(v).trim();
					if (!vs || vs.toUpperCase() === label) continue;
					if (stopWords.some((w) => vs.toUpperCase().includes(w))) break;
					return v;
				}
				return null;
			};

			if (!nama && label.includes('NAMA NOTARIS')) {
				const v = findNextValue(c + 1, ['NIK', 'BULAN']);
				if (v !== null) nama = String(v).trim();
			} else if (!nik && label.includes('NIK NOTARIS')) {
				const v = findNextValue(c + 1, ['NAMA', 'BULAN']);
				if (v !== null) nik = cleanTaxId(v, true) ?? '';
			} else if (!month && label.includes('BULAN LAPORAN')) {
				const v = findNextValue(c + 1, ['TAHUN']);
				month = parseMonthInput(v);
			} else if (!year && label.includes('TAHUN LAPORAN')) {
				const v = findNextValue(c + 1, ['BULAN']);
				const yn = Number(String(v ?? '').trim());
				if (Number.isInteger(yn) && yn >= 2000 && yn <= 2100) year = yn;
			}
		}
	}

	const now = new Date();
	return {
		nama_notaris: nama,
		nik_notaris: nik,
		period_month: month ?? now.getMonth() + 1,
		period_year: year ?? now.getFullYear()
	};
}

export function extractRowsWithMapping(params: {
	grid: unknown[][];
	data_start_row: number; // 1-based Excel row
	column_mappings: ColumnMappingEntry[];
	nama_notaris: string;
	nik_notaris: string;
	period_month: number;
	period_year: number;
	template: MappingTemplate;
}): Pick<ParsedExcelResult, 'transactions' | 'issues'> {
	const {
		grid,
		data_start_row,
		column_mappings,
		nama_notaris,
		nik_notaris,
		period_month,
		period_year,
		template
	} = params;

	const colOf = new Map<string, number>();
	for (const m of column_mappings) {
		if (m.excel_col_index !== null) {
			colOf.set(m.canonical_key, m.excel_col_index);
		}
	}

	const issues: ValidationIssue[] = [];

	if (!nik_notaris.trim()) {
		issues.push({
			row_no: 0,
			excel_row: 2,
			field: 'nik_notaris',
			severity: 'ERROR',
			code: 'MISSING_NIK_NOTARIS',
			message: 'NIK Notaris pada header laporan kosong.'
		});
	} else if (!/^\d{16}$/.test(nik_notaris.trim())) {
		issues.push({
			row_no: 0,
			excel_row: 2,
			field: 'nik_notaris',
			severity: 'ERROR',
			code: 'INVALID_NIK_NOTARIS',
			message: `NIK Notaris "${nik_notaris.trim()}" tidak valid (${nik_notaris.trim().length} karakter). Wajib tepat 16 digit angka — perbaiki di kolom NIK Notaris sebelum menyimpan.`
		});
	}

	for (const m of column_mappings) {
		if (m.required && m.excel_col_index === null) {
			issues.push({
				row_no: 0,
				excel_row: template.header_row_index,
				field: m.canonical_key,
				severity: 'ERROR',
				code: 'UNMAPPED_REQUIRED_COLUMN',
				message: `Kolom wajib "${m.label}" ${m.petunjuk_no} belum terpetakan.`
			});
		}
	}

	const transactions: ParsedExcelResult['transactions'] = [];
	const startIdx = Math.max(0, data_start_row - 1);

	const getCell = (row: unknown[], key: CanonicalFieldKey): unknown => {
		const idx = colOf.get(key);
		if (idx === undefined) return null;
		return row[idx] ?? null;
	};

	for (let r = startIdx; r < grid.length; r++) {
		const row = grid[r] ?? [];
		const excelRow = r + 1;
		const rawNo = getCell(row, 'row_no');
		const rawNoAkta = getCell(row, 'no_akta');
		const rawPenjual = getCell(row, 'penjual_nama');
		const rawPembeli = getCell(row, 'pembeli_nama');
		const rawNilai = getCell(row, 'nilai_pengalihan');

		// Ignore empty trailing rows (e.g. R208-R258 in sample workbook)
		const hasAnyBusinessContent = [rawNoAkta, rawPenjual, rawPembeli, rawNilai].some(
			(v) => v !== null && v !== undefined && String(v).trim() !== ''
		);
		if (!hasAnyBusinessContent) continue;

		const rowNoNum = parseNumberID(rawNo);
		const rowNo = rowNoNum !== null ? Math.round(rowNoNum) : transactions.length + 1;
		const noAkta = String(rawNoAkta ?? '').trim();
		const tglAkta = parseDateISO(getCell(row, 'tgl_akta'));
		const jenisRaw = String(getCell(row, 'jenis_transaksi') ?? '').trim();
		const jenisCode = normalizeJenisTransaksi(jenisRaw);
		const penjualNama = String(rawPenjual ?? '').trim();
		const pembeliNama = String(rawPembeli ?? '').trim();
		const nilaiPengalihan = parseNumberID(rawNilai);

		if (!noAkta) {
			issues.push({
				row_no: rowNo,
				excel_row: excelRow,
				field: 'no_akta',
				severity: 'ERROR',
				code: 'MISSING_NO_AKTA',
				message: `Baris ${excelRow}: Nomor akta wajib diisi.`
			});
		}
		if (!tglAkta) {
			issues.push({
				row_no: rowNo,
				excel_row: excelRow,
				field: 'tgl_akta',
				severity: 'ERROR',
				code: 'INVALID_TGL_AKTA',
				message: `Baris ${excelRow}: Tanggal akta kosong atau format tidak dikenali.`
			});
		}
		if (!jenisRaw) {
			issues.push({
				row_no: rowNo,
				excel_row: excelRow,
				field: 'jenis_transaksi',
				severity: 'ERROR',
				code: 'MISSING_JENIS',
				message: `Baris ${excelRow}: Jenis transaksi wajib diisi.`
			});
		}
		if (!penjualNama) {
			issues.push({
				row_no: rowNo,
				excel_row: excelRow,
				field: 'penjual_nama',
				severity: 'ERROR',
				code: 'MISSING_PENJUAL',
				message: `Baris ${excelRow}: Nama pihak penjual/pengalih wajib diisi.`
			});
		}
		if (!pembeliNama) {
			issues.push({
				row_no: rowNo,
				excel_row: excelRow,
				field: 'pembeli_nama',
				severity: 'ERROR',
				code: 'MISSING_PEMBELI',
				message: `Baris ${excelRow}: Nama pihak pembeli/penerima wajib diisi.`
			});
		}
		if (nilaiPengalihan === null || nilaiPengalihan < 0) {
			issues.push({
				row_no: rowNo,
				excel_row: excelRow,
				field: 'nilai_pengalihan',
				severity: 'ERROR',
				code: 'INVALID_NILAI_PENGALIHAN',
				message: `Baris ${excelRow}: Nilai pengalihan wajib berupa angka >= 0.`
			});
		}

		const njopTanah = parseNumberID(getCell(row, 'njop_tanah')) ?? 0;
		const njopBangunan = parseNumberID(getCell(row, 'njop_bangunan')) ?? 0;
		const totalNjop = njopTanah + njopBangunan;
		const safeNilai = Math.max(0, nilaiPengalihan ?? 0);
		const ntpnRaw = getCell(row, 'ntpn');
		const ntpn = ntpnRaw !== null && String(ntpnRaw).trim() !== '' ? String(ntpnRaw).trim().toUpperCase() : null;
		const jumlahSetoran = parseNumberID(getCell(row, 'jumlah_setoran')) ?? 0;
		const tglPenyetoran = parseDateISO(getCell(row, 'tgl_penyetoran'));

		const flagBelowNjop = totalNjop > 0 && safeNilai < totalNjop;
		const flagMissingNtpn = !ntpn && !template.ntpn_exempt_codes.includes(jenisCode);
		const taxRatioPct =
			jumlahSetoran > 0 && safeNilai > 0 ? Number(((jumlahSetoran / safeNilai) * 100).toFixed(4)) : null;
		const flagTaxMismatch =
			taxRatioPct !== null &&
			Math.abs(taxRatioPct - template.pph_rate_pct) > template.pph_tolerance_pct;

		let flagOutOfPeriod = false;
		if (tglAkta) {
			const [yStr, mStr] = tglAkta.split('-');
			if (Number(yStr) !== period_year || Number(mStr) !== period_month) {
				flagOutOfPeriod = true;
			}
		}

		if (flagBelowNjop) {
			issues.push({
				row_no: rowNo,
				excel_row: excelRow,
				field: 'nilai_pengalihan',
				severity: 'WARNING',
				code: 'ANOMALY_BELOW_NJOP',
				message: `Akta ${noAkta || rowNo}: Nilai pengalihan di bawah total NJOP.`
			});
		}
		if (flagMissingNtpn) {
			issues.push({
				row_no: rowNo,
				excel_row: excelRow,
				field: 'ntpn',
				severity: 'WARNING',
				code: 'ANOMALY_MISSING_NTPN',
				message: `Akta ${noAkta || rowNo}: Transaksi ${jenisRaw} belum mencantumkan NTPN.`
			});
		}
		if (flagTaxMismatch && taxRatioPct !== null) {
			issues.push({
				row_no: rowNo,
				excel_row: excelRow,
				field: 'jumlah_setoran',
				severity: 'WARNING',
				code: 'ANOMALY_TAX_RATE',
				message: `Akta ${noAkta || rowNo}: Rasio setoran ${taxRatioPct.toFixed(2)}% berbeda dari referensi ${template.pph_rate_pct}%.`
			});
		}
		if (flagOutOfPeriod) {
			issues.push({
				row_no: rowNo,
				excel_row: excelRow,
				field: 'tgl_akta',
				severity: 'WARNING',
				code: 'ANOMALY_OUT_OF_PERIOD',
				message: `Akta ${noAkta || rowNo}: Tanggal akta (${tglAkta}) di luar periode ${monthLabel(period_month)} ${period_year}.`
			});
		}

		const strOrNull = (key: CanonicalFieldKey): string | null => {
			const v = getCell(row, key);
			if (v === null || v === undefined) return null;
			const s = String(v).trim();
			return s || null;
		};

		transactions.push({
			ppat_nama: nama_notaris || 'PPAT Tanpa Nama',
			ppat_nik: nik_notaris,
			period_year,
			period_month,
			row_no: rowNo,
			no_akta: noAkta,
			tgl_akta: tglAkta ?? `${period_year}-${String(period_month).padStart(2, '0')}-01`,
			jenis_transaksi: jenisRaw || JENIS_TRANSAKSI_LABELS[jenisCode],
			jenis_transaksi_code: jenisCode,
			penjual_nama: penjualNama,
			penjual_npwp_nik: cleanTaxId(getCell(row, 'penjual_npwp_nik')),
			penjual_alamat: strOrNull('penjual_alamat'),
			penjual_desa_kel: strOrNull('penjual_desa_kel'),
			penjual_kec: strOrNull('penjual_kec'),
			pembeli_nama: pembeliNama,
			pembeli_npwp_nik: cleanTaxId(getCell(row, 'pembeli_npwp_nik')),
			pembeli_alamat: strOrNull('pembeli_alamat'),
			pembeli_desa_kel: strOrNull('pembeli_desa_kel'),
			pembeli_kec: strOrNull('pembeli_kec'),
			jenis_nomor_hak: strOrNull('jenis_nomor_hak'),
			objek_alamat: strOrNull('objek_alamat'),
			objek_desa_kel: strOrNull('objek_desa_kel'),
			objek_kec: strOrNull('objek_kec'),
			luas_tanah_m2: parseNumberID(getCell(row, 'luas_tanah_m2')) ?? 0,
			luas_bangunan_m2: parseNumberID(getCell(row, 'luas_bangunan_m2')) ?? 0,
			nop: strOrNull('nop'),
			njop_tanah: njopTanah,
			njop_bangunan: njopBangunan,
			total_njop: totalNjop,
			nilai_pengalihan: safeNilai,
			ntpn,
			tgl_penyetoran: tglPenyetoran,
			jumlah_setoran: jumlahSetoran,
			keterangan: strOrNull('keterangan'),
			tax_ratio_pct: taxRatioPct,
			flag_below_njop: flagBelowNjop,
			flag_missing_ntpn: flagMissingNtpn,
			flag_tax_rate_mismatch: flagTaxMismatch,
			flag_out_of_period: flagOutOfPeriod,
			has_anomaly: flagBelowNjop || flagMissingNtpn || flagTaxMismatch || flagOutOfPeriod
		});
	}

	if (transactions.length === 0) {
		issues.push({
			row_no: 0,
			excel_row: data_start_row,
			field: 'row_no',
			severity: 'ERROR',
			code: 'EMPTY_DATASET',
			message: 'Tidak ditemukan baris transaksi akta pada lembar kerja ini.'
		});
	}

	return { transactions, issues };
}

export async function parseExcelWorkbook(
	buffer: ArrayBuffer,
	template: MappingTemplate
): Promise<ParsedExcelResult> {
	const XLSX = await loadXlsx();
	const wb = XLSX.read(buffer, { type: 'array', cellDates: true });
	const sheetName = wb.SheetNames.includes(template.sheet_name)
		? template.sheet_name
		: wb.SheetNames[0];
	const ws = wb.Sheets[sheetName];
	const grid = buildResolvedGrid(XLSX, ws);
	const meta = detectMetadata(grid);

	// Detect header rows: check if Row 7 (index 6) contains "(5)".."(31)" as in Laporan_PPAT_200_Contoh.xlsx
	const row5 = grid[4] ?? [];
	const row6 = grid[5] ?? [];
	const row7 = grid[6] ?? [];

	const isStandard28 =
		String(row7[0] ?? '').trim() === '(5)' &&
		String(row7[1] ?? '').trim() === '(6)' &&
		String(row7[27] ?? '').trim() === '(32)';
	const col14Hdr = `${String(row5[14] ?? '')} ${String(row6[14] ?? '')}`.toUpperCase();
	const isLegacy27 =
		!isStandard28 &&
		String(row7[0] ?? '').trim() === '(5)' &&
		String(row7[1] ?? '').trim() === '(6)' &&
		String(row7[26] ?? '').trim() === '(31)' &&
		!col14Hdr.includes('HAK');
	const isStandardIndexRow = isStandard28 || isLegacy27;

	const cfgStart = Math.max(2, Number(template.data_start_row) || 8);
	let headerTopIdx = 4;
	let headerSubIdx = 5;
	let dataStartRow = cfgStart;

	if (!isStandardIndexRow) {
		// Search rows 0..14 for header row containing NO. AKTA / JENIS TRANSAKSI / NILAI PENGALIHAN
		for (let r = 0; r < Math.min(14, grid.length); r++) {
			const joined = (grid[r] ?? []).map((v) => String(v ?? '').toUpperCase()).join(' | ');
			if (
				(joined.includes('AKTA') && joined.includes('TRANSAKSI')) ||
				(joined.includes('PENJUAL') && joined.includes('PEMBELI'))
			) {
				headerTopIdx = r;
				const nextJoined = (grid[r + 1] ?? []).map((v) => String(v ?? '').toUpperCase()).join(' | ');
				headerSubIdx = nextJoined.includes('NAMA') || nextJoined.includes('NTPN') ? r + 1 : r;
				const maybeIndexRow = String(grid[headerSubIdx + 1]?.[0] ?? '').trim();
				const autoStart = maybeIndexRow.startsWith('(') ? headerSubIdx + 3 : headerSubIdx + 2;
				dataStartRow = cfgStart !== 8 ? Math.max(autoStart, cfgStart) : autoStart;
				break;
			}
		}
	}

	const maxCols = Math.min(
		40,
		Math.max(
			(grid[headerTopIdx] ?? []).length,
			(grid[headerSubIdx] ?? []).length,
			(grid[dataStartRow - 1] ?? []).length
		)
	);

	const available_columns: AvailableExcelColumn[] = [];
	for (let c = 0; c < maxCols; c++) {
		const topText = String((isStandardIndexRow ? row5 : grid[headerTopIdx])?.[c] ?? '').trim();
		const subText = String((isStandardIndexRow ? row6 : grid[headerSubIdx])?.[c] ?? '').trim();
		const idxMarker = isStandardIndexRow ? String(row7[c] ?? '').trim() : '';
		const combined =
			topText && subText && topText.toUpperCase() !== subText.toUpperCase()
				? `${topText} > ${subText}`
				: topText || subText || idxMarker;
		const sampleCell = grid[dataStartRow - 1]?.[c];
		if (!combined && (sampleCell === null || sampleCell === undefined || String(sampleCell).trim() === '')) {
			continue;
		}
		available_columns.push({
			col_index: c,
			col_letter: colIndexToLetter(c),
			header_text: combined || `Kolom ${colIndexToLetter(c)}`,
			sample_value:
				sampleCell instanceof Date
					? parseDateISO(sampleCell) ?? ''
					: sampleCell !== null && sampleCell !== undefined
						? String(sampleCell).slice(0, 36)
						: ''
		});
	}

	const usedCols = new Set<number>();
	const column_mappings: ColumnMappingEntry[] = [];
	let allExact = isStandardIndexRow;

	for (const spec of CANONICAL_FIELDS) {
		if (isLegacy27) {
			if (spec.key === 'jenis_nomor_hak') {
				column_mappings.push({
					canonical_key: spec.key,
					petunjuk_no: spec.petunjuk_no,
					label: spec.label,
					required: spec.required,
					excel_col_index: null,
					excel_col_letter: null,
					excel_header_raw: null,
					confidence: 0,
					match_mode: 'UNMAPPED'
				});
				continue;
			}
			const legCol = spec.default_col < 14 ? spec.default_col : spec.default_col - 1;
			const avail = available_columns.find((a) => a.col_index === legCol);
			usedCols.add(legCol);
			column_mappings.push({
				canonical_key: spec.key,
				petunjuk_no: `(${legCol + 5})`,
				label: spec.label,
				required: spec.required,
				excel_col_index: legCol,
				excel_col_letter: colIndexToLetter(legCol),
				excel_header_raw: avail?.header_text ?? spec.label,
				confidence: 100,
				match_mode: 'EXACT'
			});
			continue;
		}
		if (isStandard28 && String(row7[spec.default_col] ?? '').trim() === spec.petunjuk_no) {
			const avail = available_columns.find((a) => a.col_index === spec.default_col);
			usedCols.add(spec.default_col);
			column_mappings.push({
				canonical_key: spec.key,
				petunjuk_no: spec.petunjuk_no,
				label: spec.label,
				required: spec.required,
				excel_col_index: spec.default_col,
				excel_col_letter: colIndexToLetter(spec.default_col),
				excel_header_raw: avail?.header_text ?? spec.label,
				confidence: 100,
				match_mode: 'EXACT'
			});
			continue;
		}

		allExact = false;
		const aliases = template.aliases[spec.key] ?? [spec.label];
		let bestCol: AvailableExcelColumn | null = null;
		let bestScore = 0;

		for (const avail of available_columns) {
			if (usedCols.has(avail.col_index)) continue;
			const normalizedHeader = avail.header_text.toLowerCase().replace(/>/g, ' ').replace(/\s+/g, ' ').trim();
			for (const alias of aliases) {
				const normAlias = alias.toLowerCase().trim();
				const score =
					normalizedHeader === normAlias
						? 100
						: diceSimilarity(normalizedHeader, normAlias);
				if (score > bestScore) {
					bestScore = score;
					bestCol = avail;
				}
			}
		}

		if (bestCol && bestScore >= 76) {
			usedCols.add(bestCol.col_index);
			column_mappings.push({
				canonical_key: spec.key,
				petunjuk_no: spec.petunjuk_no,
				label: spec.label,
				required: spec.required,
				excel_col_index: bestCol.col_index,
				excel_col_letter: bestCol.col_letter,
				excel_header_raw: bestCol.header_text,
				confidence: bestScore,
				match_mode: bestScore === 100 ? 'EXACT' : 'FUZZY'
			});
		} else {
			column_mappings.push({
				canonical_key: spec.key,
				petunjuk_no: spec.petunjuk_no,
				label: spec.label,
				required: spec.required,
				excel_col_index: null,
				excel_col_letter: null,
				excel_header_raw: null,
				confidence: 0,
				match_mode: 'UNMAPPED'
			});
		}
	}

	const mapping_mode: MappingMode = allExact ? 'EXACT_TEMPLATE' : 'FUZZY_AUTO';

	const extracted = extractRowsWithMapping({
		grid,
		data_start_row: dataStartRow,
		column_mappings,
		nama_notaris: meta.nama_notaris,
		nik_notaris: meta.nik_notaris,
		period_month: meta.period_month,
		period_year: meta.period_year,
		template
	});

	return {
		sheet_name: sheetName,
		data_start_row: dataStartRow,
		raw_nama_notaris: meta.nama_notaris,
		raw_nik_notaris: meta.nik_notaris,
		period_month: meta.period_month,
		period_year: meta.period_year,
		mapping_mode,
		column_mappings,
		available_columns,
		grid,
		transactions: extracted.transactions,
		issues: extracted.issues
	};
}

export function exportTransactionsToCsv(rows: PPATTransaction[], filename: string): void {
	const headers = [
		'Periode',
		'NIK Notaris',
		'Nama PPAT',
		'Seksi Pengawasan',
		'No. Urut',
		'No. Akta',
		'Tgl Akta',
		'Jenis Transaksi',
		'Nama Penjual',
		'NPWP/NIK Penjual',
		'Nama Pembeli',
		'NPWP/NIK Pembeli',
		'Alamat Objek',
		'Desa/Kel Objek',
		'Kecamatan Objek',
		'Luas Tanah (m2)',
		'Luas Bangunan (m2)',
		'NOP',
		'NJOP Tanah (Rp)',
		'NJOP Bangunan (Rp)',
		'Total NJOP (Rp)',
		'Nilai Pengalihan (Rp)',
		'NTPN',
		'Tgl Penyetoran',
		'Jumlah Setoran (Rp)',
		'Rasio PPh (%)',
		'Anomali'
	];

	const esc = (v: unknown) => {
		const s = typeof v === 'number' ? String(v) : sanitizeSpreadsheetText(v);
		return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
	};

	const lines = [headers.join(',')];
	for (const r of rows) {
		const flags: string[] = [];
		if (r.flag_below_njop) flags.push('< NJOP');
		if (r.flag_missing_ntpn) flags.push('Tanpa NTPN');
		if (r.flag_tax_rate_mismatch) flags.push('Tarif PPh != 2.5%');
		if (r.flag_out_of_period) flags.push('Luar Periode');

		lines.push(
			[
				`${r.period_year}-${String(r.period_month).padStart(2, '0')}`,
				`'${r.ppat_nik}`,
				r.ppat_nama,
				r.section_name ?? 'Belum Di-assign',
				r.row_no,
				r.no_akta,
				r.tgl_akta,
				r.jenis_transaksi,
				r.penjual_nama,
				r.penjual_npwp_nik ?? '',
				r.pembeli_nama,
				r.pembeli_npwp_nik ?? '',
				r.objek_alamat ?? '',
				r.objek_desa_kel ?? '',
				r.objek_kec ?? '',
				r.luas_tanah_m2,
				r.luas_bangunan_m2,
				r.nop ?? '',
				r.njop_tanah,
				r.njop_bangunan,
				r.total_njop,
				r.nilai_pengalihan,
				r.ntpn ?? '',
				r.tgl_penyetoran ?? '',
				r.jumlah_setoran,
				r.tax_ratio_pct ?? '',
				flags.join('; ') || 'Normal'
			]
				.map(esc)
				.join(',')
		);
	}

	const blob = new Blob(['\uFEFF' + lines.join('\n')], { type: 'text/csv;charset=utf-8' });
	triggerDownload(blob, filename);
}

export function makeExcelSheetTitle(rawName: string, usedLower: Set<string>): string {
	const cleaned = (rawName || '')
		.replace(/[:\\/?*[\]\x00-\x1f]/g, ' ')
		.replace(/\s+/g, ' ')
		.trim()
		.replace(/^'+|'+$/g, '') || 'PPAT';
	const base = cleaned.slice(0, 31).replace(/[\s']+$/g, '') || 'PPAT';
	let candidate = base;
	let seq = 2;
	while (usedLower.has(candidate.toLowerCase())) {
		const suffix = ` (${seq})`;
		const prefix = base.slice(0, 31 - suffix.length).replace(/[\s']+$/g, '') || 'PPAT';
		candidate = `${prefix}${suffix}`;
		seq++;
	}
	usedLower.add(candidate.toLowerCase());
	return candidate;
}

function buildPmkSheetAoa(params: {
	nama_notaris: string;
	nik_notaris: string;
	period_month: number | null;
	period_year: number;
	rows: PPATTransaction[];
	renumberRows?: boolean;
}): unknown[][] {
	const bulanText = params.period_month ? monthLabel(params.period_month) : 'Semua Bulan';
	const aoa: unknown[][] = [
		['NAMA NOTARIS', null, params.nama_notaris],
		['NIK NOTARIS', null, params.nik_notaris],
		['BULAN LAPORAN', null, bulanText, null, 'TAHUN LAPORAN', params.period_year],
		[],
		[
			'NO.',
			'AKTA',
			null,
			'JENIS TRANSAKSI',
			'IDENTITAS PENJUAL',
			null,
			null,
			null,
			null,
			'IDENTITAS PEMBELI',
			null,
			null,
			null,
			null,
			'ALAMAT TANAH/BANGUNAN',
			'DESA/KEL TANAH BANGUNAN',
			'KEC TANAH BANGUNAN',
			'LUAS',
			null,
			'NOP',
			'NJOP',
			null,
			'NILAI PENGALIHAN',
			'BUKTI PENYETORAN',
			null,
			null,
			'KET'
		],
		[
			null,
			'NO. AKTA',
			'TGL AKTA',
			null,
			'NAMA',
			'NPWP/NIK',
			'ALAMAT',
			'DESA/KEL',
			'KEC',
			'NAMA',
			'NPWP/NIK',
			'ALAMAT',
			'DESA/KEL',
			'KEC',
			null,
			null,
			null,
			'TANAH',
			'BANGUNAN',
			null,
			'TANAH',
			'BANGUNAN',
			null,
			'NTPN',
			'TGL PENYETORAN',
			'JUMLAH',
			null
		],
		[
			'(5)',
			'(6)',
			'(7)',
			'(8)',
			'(9)',
			'(10)',
			'(11)',
			'(12)',
			'(13)',
			'(14)',
			'(15)',
			'(16)',
			'(17)',
			'(18)',
			'(19)',
			'(20)',
			'(21)',
			'(22)',
			'(23)',
			'(24)',
			'(25)',
			'(26)',
			'(27)',
			'(28)',
			'(29)',
			'(30)',
			'(31)'
		]
	];

	params.rows.forEach((r, idx) => {
		aoa.push([
			params.renumberRows ? idx + 1 : r.row_no,
			sanitizeSpreadsheetText(r.no_akta),
			sanitizeSpreadsheetText(r.tgl_akta),
			sanitizeSpreadsheetText(r.jenis_transaksi),
			sanitizeSpreadsheetText(r.penjual_nama),
			sanitizeSpreadsheetText(r.penjual_npwp_nik),
			sanitizeSpreadsheetText(r.penjual_alamat),
			sanitizeSpreadsheetText(r.penjual_desa_kel),
			sanitizeSpreadsheetText(r.penjual_kec),
			sanitizeSpreadsheetText(r.pembeli_nama),
			sanitizeSpreadsheetText(r.pembeli_npwp_nik),
			sanitizeSpreadsheetText(r.pembeli_alamat),
			sanitizeSpreadsheetText(r.pembeli_desa_kel),
			sanitizeSpreadsheetText(r.pembeli_kec),
			sanitizeSpreadsheetText(r.objek_alamat),
			sanitizeSpreadsheetText(r.objek_desa_kel),
			sanitizeSpreadsheetText(r.objek_kec),
			r.luas_tanah_m2,
			r.luas_bangunan_m2,
			sanitizeSpreadsheetText(r.nop),
			r.njop_tanah,
			r.njop_bangunan,
			r.nilai_pengalihan,
			sanitizeSpreadsheetText(r.ntpn),
			sanitizeSpreadsheetText(r.tgl_penyetoran),
			r.jumlah_setoran,
			sanitizeSpreadsheetText(r.keterangan)
		]);
	});
	return aoa;
}

export async function exportTransactionsToXlsx(
	rows: PPATTransaction[],
	filename: string
): Promise<void> {
	const XLSX = await loadXlsx();
	const wb = XLSX.utils.book_new();
	const months = new Set(rows.map((r) => r.period_month));
	const years = new Set(rows.map((r) => r.period_year));
	const periodMonth = months.size === 1 ? rows[0].period_month : null;
	const periodYear = years.size === 1 ? rows[0].period_year : new Date().getFullYear();

	const byPpat = new Map<number, PPATTransaction[]>();
	for (const r of rows) {
		const bucket = byPpat.get(r.ppat_id);
		if (bucket) bucket.push(r);
		else byPpat.set(r.ppat_id, [r]);
	}

	if (byPpat.size === 0) {
		const ws = XLSX.utils.aoa_to_sheet(
			buildPmkSheetAoa({
				nama_notaris: '-',
				nik_notaris: '-',
				period_month: periodMonth,
				period_year: periodYear,
				rows: [],
				renumberRows: true
			})
		);
		XLSX.utils.book_append_sheet(wb, ws, 'Format');
	} else {
		const usedTitles = new Set<string>();
		for (const pid of [...byPpat.keys()].sort((a, b) => a - b)) {
			const ppatRows = byPpat.get(pid)!;
			const first = ppatRows[0];
			const ws = XLSX.utils.aoa_to_sheet(
				buildPmkSheetAoa({
					nama_notaris: first.ppat_nama,
					nik_notaris: first.ppat_nik,
					period_month: periodMonth,
					period_year: periodYear,
					rows: ppatRows,
					renumberRows: true
				})
			);
			const sheetTitle = makeExcelSheetTitle(first.ppat_nama, usedTitles);
			XLSX.utils.book_append_sheet(wb, ws, sheetTitle);
		}
	}

	const out = XLSX.write(wb, { bookType: 'xlsx', type: 'array' });
	const blob = new Blob([out], {
		type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
	});
	triggerDownload(blob, filename);
}

export async function buildRawTemplateWorkbookBlob(params: {
	nama_notaris: string;
	nik_notaris: string;
	period_month: number;
	period_year: number;
	rows: PPATTransaction[];
}): Promise<Blob> {
	const XLSX = await loadXlsx();
	const ws = XLSX.utils.aoa_to_sheet(buildPmkSheetAoa(params));
	const wb = XLSX.utils.book_new();
	XLSX.utils.book_append_sheet(wb, ws, 'Format');
	const out = XLSX.write(wb, { bookType: 'xlsx', type: 'array' });
	return new Blob([out], {
		type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
	});
}

export function triggerDownload(blob: Blob, filename: string): void {
	const url = URL.createObjectURL(blob);
	const a = document.createElement('a');
	a.href = url;
	a.download = filename;
	document.body.appendChild(a);
	a.click();
	a.remove();
	setTimeout(() => URL.revokeObjectURL(url), 1000);
}
