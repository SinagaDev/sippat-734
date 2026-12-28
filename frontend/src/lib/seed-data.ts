import { CANONICAL_FIELDS, DEFAULT_MAPPING_TEMPLATE, JENIS_TRANSAKSI_LABELS } from './excel-engine.ts';
import { colIndexToLetter } from './format.ts';
import type {
	AuditLogEntry,
	ColumnMappingEntry,
	JenisTransaksiCode,
	PPATAssignmentHistory,
	PPATRecord,
	PPATTransaction,
	ReportBatch,
	Section,
	UserAccount
} from './types.ts';

export interface SeedDatabase {
	sections: Section[];
	users: UserAccount[];
	passwords: Record<string, string>;
	ppats: PPATRecord[];
	assignment_history: PPATAssignmentHistory[];
	batches: ReportBatch[];
	transactions: PPATTransaction[];
	audit_logs: AuditLogEntry[];
}

const STANDARD_MAPPINGS: ColumnMappingEntry[] = CANONICAL_FIELDS.map((spec) => ({
	canonical_key: spec.key,
	petunjuk_no: spec.petunjuk_no,
	label: spec.label,
	required: spec.required,
	excel_col_index: spec.default_col,
	excel_col_letter: colIndexToLetter(spec.default_col),
	excel_header_raw: spec.label,
	confidence: 100,
	match_mode: 'EXACT'
}));

const PENJUAL_POOL = [
	'H. Abdul Gani',
	'Hj. Norhalimah',
	'Syamsul Bahri',
	'Muhammad Ridwan',
	'PT Borneo Makmur Sejahtera',
	'Rusdiansyah',
	'Siti Aisyah',
	'M. Khairul Anwar',
	'Ahmad Zaini',
	'CV Tanah Bumbu Persada',
	'darham Syahbana',
	'Hj. Mariatul Qibtiyah',
	'Supriyadi',
	'H. Zainuddin Noor'
].map((n) => n.charAt(0).toUpperCase() + n.slice(1));

const PEMBELI_POOL = [
	'Arif Rahman Hakim',
	'Nurul Hidayah',
	'PT Kalimantan Prima Energi',
	'Bank Kalsel Cabang Batulicin',
	'PT Bank Rakyat Indonesia (Persero) Tbk',
	'Dedi Kurniawan',
	'Hj. Rahmiati',
	'M. Yusuf Effendi',
	'Wahyu Prasetyo',
	'Sri Wahyuni',
	'H. Kamaruddin',
	'Fitriani Hasanah'
];

interface LocationSeed {
	kec: string;
	desa: string;
	jalan: string;
	nop_prefix: string;
}

const LOCATIONS_BY_SECTION: Record<number, LocationSeed[]> = {
	2: [
		{ kec: 'Simpang Empat', desa: 'Bersujud', jalan: 'Jl. Transmigrasi Plajau', nop_prefix: '63.10.051.003' },
		{ kec: 'Simpang Empat', desa: 'Tungkaran Pangeran', jalan: 'Jl. Kodeco Km 4', nop_prefix: '63.10.051.005' },
		{ kec: 'Batulicin', desa: 'Batulicin', jalan: 'Jl. Raya Batulicin', nop_prefix: '63.10.050.002' },
		{ kec: 'Karang Bintang', desa: 'Manunggal', jalan: 'Jl. Poros Karang Bintang', nop_prefix: '63.10.052.001' }
	],
	3: [
		{ kec: 'Satui', desa: 'Sungai Danau', jalan: 'Jl. Provinsi Satui', nop_prefix: '63.10.030.004' },
		{ kec: 'Kusan Hilir', desa: 'Pagatan Kota', jalan: 'Jl. Hasanuddin Pagatan', nop_prefix: '63.10.020.007' },
		{ kec: 'Sungai Loban', desa: 'Sari Mulya', jalan: 'Jl. Sebamban Raya', nop_prefix: '63.10.040.002' }
	],
	4: [
		{ kec: 'Pulau Laut Utara', desa: 'Sebelimbingan', jalan: 'Jl. Veteran Dirgahayu', nop_prefix: '63.02.060.004' },
		{ kec: 'Pulau Laut Sigam', desa: 'Kotabaru Tengah', jalan: 'Jl. Pangeran Indra Kesuma', nop_prefix: '63.02.061.002' },
		{ kec: 'Kelumpang Hilir', desa: 'Serongga', jalan: 'Jl. Raya Serongga Km 12', nop_prefix: '63.02.180.001' }
	]
};

export function createInitialSeedDatabase(): SeedDatabase {
	const sections: Section[] = [
		{ id: 1, code: 'PELAYANAN', name: 'Seksi Pelayanan', section_type: 'PELAYANAN', is_active: true, updated_at: '2026-01-05T08:00:00+08:00' },
		{ id: 2, code: 'PENGAWASAN_1', name: 'Seksi Pengawasan I', section_type: 'PENGAWASAN', is_active: true, updated_at: '2026-01-05T08:00:00+08:00' },
		{ id: 3, code: 'PENGAWASAN_2', name: 'Seksi Pengawasan II', section_type: 'PENGAWASAN', is_active: true, updated_at: '2026-01-05T08:00:00+08:00' },
		{ id: 4, code: 'PENGAWASAN_3', name: 'Seksi Pengawasan III', section_type: 'PENGAWASAN', is_active: true, updated_at: '2026-01-05T08:00:00+08:00' },
		{ id: 5, code: 'PENGAWASAN_4', name: 'Seksi Pengawasan IV', section_type: 'PENGAWASAN', is_active: true, updated_at: '2026-01-05T08:00:00+08:00' },
		{ id: 7, code: 'PENGAWASAN_5', name: 'Seksi Pengawasan V', section_type: 'PENGAWASAN', is_active: true, updated_at: '2026-01-05T08:00:00+08:00' },
		{ id: 6, code: 'PKD', name: 'Seksi Penjaminan Kualitas Data', section_type: 'PKD', is_active: true, updated_at: '2026-01-05T08:00:00+08:00' }
	];

	const users: UserAccount[] = [
		{
			id: 1,
			username: 'pkd',
			full_name: 'Ahmad Rizky Pratama, S.Kom.',
			nip: '198706032010121001',
			role: 'PKD',
			section_id: 6,
			section_name: 'Seksi Penjaminan Kualitas Data',
			is_active: true,
			last_login_at: '2026-12-28T08:15:00+08:00'
		},
		{
			id: 2,
			username: 'pelayanan',
			full_name: 'Rina Marlina, A.Md.Pjk.',
			nip: '199405142016122001',
			role: 'PELAYANAN',
			section_id: 1,
			section_name: 'Seksi Pelayanan',
			is_active: true,
			last_login_at: '2026-12-28T08:42:00+08:00'
		},
		{
			id: 3,
			username: 'pengawasan1',
			full_name: 'Hendra Saputra, S.E.',
			nip: '198908212013101002',
			role: 'PENGAWASAN',
			section_id: 2,
			section_name: 'Seksi Pengawasan I',
			is_active: true,
			last_login_at: '2026-12-28T09:05:00+08:00'
		},
		{
			id: 4,
			username: 'pengawasan2',
			full_name: 'Muhammad Fauzan, S.Pn.',
			nip: '199103092015021004',
			role: 'PENGAWASAN',
			section_id: 3,
			section_name: 'Seksi Pengawasan II',
			is_active: true,
			last_login_at: '2026-12-27T16:20:00+08:00'
		},
		{
			id: 5,
			username: 'pengawasan3',
			full_name: 'Dewi Kartikasari, S.Ak.',
			nip: '199211172015022003',
			role: 'PENGAWASAN',
			section_id: 4,
			section_name: 'Seksi Pengawasan III',
			is_active: true,
			last_login_at: '2026-12-27T14:50:00+08:00'
		},
		{
			id: 6,
			username: 'pengawasan4',
			full_name: 'Akun Seksi Pengawasan IV',
			nip: null,
			role: 'PENGAWASAN',
			section_id: 5,
			section_name: 'Seksi Pengawasan IV',
			is_active: true,
			last_login_at: null
		},
		{
			id: 7,
			username: 'pengawasan5',
			full_name: 'Akun Seksi Pengawasan V',
			nip: null,
			role: 'PENGAWASAN',
			section_id: 7,
			section_name: 'Seksi Pengawasan V',
			is_active: true,
			last_login_at: null
		}
	];

	const passwords: Record<string, string> = {
		pkd: 'batulicin734',
		pelayanan: 'batulicin734',
		pengawasan1: 'batulicin734',
		pengawasan2: 'batulicin734',
		pengawasan3: 'batulicin734',
		pengawasan4: 'batulicin734',
		pengawasan5: 'batulicin734'
	};

	const ppats: PPATRecord[] = [
		{
			id: 1,
			nik_notaris: '6310011204780001',
			nama_notaris: 'Hj. Siti Rahmawati, S.H., M.Kn.',
			wilayah_kerja: 'Kab. Tanah Bumbu (Simpang Empat)',
			assigned_section_id: 2,
			assigned_section_name: 'Seksi Pengawasan I',
			status: 'ASSIGNED',
			auto_created: false,
			active_batches_count: 0,
			total_akta_ytd: 0,
			total_nilai_ytd: 0,
			last_reported_period: null,
			updated_at: '2026-12-10T09:10:00+08:00'
		},
		{
			id: 2,
			nik_notaris: '6310022508810003',
			nama_notaris: 'H. Bambang Suryono, S.H., M.Kn.',
			wilayah_kerja: 'Kab. Tanah Bumbu (Batulicin)',
			assigned_section_id: 2,
			assigned_section_name: 'Seksi Pengawasan I',
			status: 'ASSIGNED',
			auto_created: false,
			active_batches_count: 0,
			total_akta_ytd: 0,
			total_nilai_ytd: 0,
			last_reported_period: null,
			updated_at: '2026-12-09T11:30:00+08:00'
		},
		{
			id: 3,
			nik_notaris: '6310011906850002',
			nama_notaris: 'Nadia Kusumawardhani, S.H., M.Kn.',
			wilayah_kerja: 'Kab. Tanah Bumbu (Karang Bintang)',
			assigned_section_id: 2,
			assigned_section_name: 'Seksi Pengawasan I',
			status: 'ASSIGNED',
			auto_created: false,
			active_batches_count: 0,
			total_akta_ytd: 0,
			total_nilai_ytd: 0,
			last_reported_period: null,
			updated_at: '2026-11-12T10:00:00+08:00'
		},
		{
			id: 4,
			nik_notaris: '6310040811790004',
			nama_notaris: 'Irwan Setiawan, S.H., M.Kn.',
			wilayah_kerja: 'Kab. Tanah Bumbu (Satui)',
			assigned_section_id: 3,
			assigned_section_name: 'Seksi Pengawasan II',
			status: 'ASSIGNED',
			auto_created: false,
			active_batches_count: 0,
			total_akta_ytd: 0,
			total_nilai_ytd: 0,
			last_reported_period: null,
			updated_at: '2026-12-11T14:20:00+08:00'
		},
		{
			id: 5,
			nik_notaris: '6310031402830001',
			nama_notaris: 'Laila Nurjannah, S.H., M.Kn.',
			wilayah_kerja: 'Kab. Tanah Bumbu (Kusan Hilir)',
			assigned_section_id: 3,
			assigned_section_name: 'Seksi Pengawasan II',
			status: 'ASSIGNED',
			auto_created: false,
			active_batches_count: 0,
			total_akta_ytd: 0,
			total_nilai_ytd: 0,
			last_reported_period: null,
			updated_at: '2026-12-08T15:00:00+08:00'
		},
		{
			id: 6,
			nik_notaris: '6302062209800002',
			nama_notaris: 'Gusti Maulana, S.H., M.Kn.',
			wilayah_kerja: 'Kab. Kotabaru (Pulau Laut Utara)',
			assigned_section_id: 4,
			assigned_section_name: 'Seksi Pengawasan III',
			status: 'ASSIGNED',
			auto_created: false,
			active_batches_count: 0,
			total_akta_ytd: 0,
			total_nilai_ytd: 0,
			last_reported_period: null,
			updated_at: '2026-12-10T16:05:00+08:00'
		},
		{
			id: 7,
			nik_notaris: '6302010507840005',
			nama_notaris: 'Ratna Sari Dewi, S.H., M.Kn.',
			wilayah_kerja: 'Kab. Kotabaru (Kelumpang Hilir)',
			assigned_section_id: 4,
			assigned_section_name: 'Seksi Pengawasan III',
			status: 'ASSIGNED',
			auto_created: false,
			active_batches_count: 0,
			total_akta_ytd: 0,
			total_nilai_ytd: 0,
			last_reported_period: null,
			updated_at: '2026-11-14T09:40:00+08:00'
		},
		{
			id: 8,
			nik_notaris: '6310063001880002',
			nama_notaris: 'Fajar Hidayatullah, S.H., M.Kn.',
			wilayah_kerja: 'Belum ditentukan (otomatis dari unggahan)',
			assigned_section_id: null,
			assigned_section_name: null,
			status: 'UNASSIGNED',
			auto_created: true,
			active_batches_count: 0,
			total_akta_ytd: 0,
			total_nilai_ytd: 0,
			last_reported_period: null,
			updated_at: '2026-12-12T10:18:00+08:00'
		}
	];

	const assignment_history: PPATAssignmentHistory[] = [
		{
			id: 1,
			ppat_id: 1,
			from_section_id: null,
			from_section_name: null,
			to_section_id: 2,
			to_section_name: 'Seksi Pengawasan I',
			assigned_by_name: 'Ahmad Rizky Pratama, S.Kom.',
			reason: 'Penetapan wilayah kerja awal KPP Pratama Batulicin 2026',
			assigned_at: '2026-01-06T09:00:00+08:00'
		},
		{
			id: 2,
			ppat_id: 4,
			from_section_id: 2,
			from_section_name: 'Seksi Pengawasan I',
			to_section_id: 3,
			to_section_name: 'Seksi Pengawasan II',
			assigned_by_name: 'Ahmad Rizky Pratama, S.Kom.',
			reason: 'Penyesuaian pembagian wilayah Kecamatan Satui Semester II',
			assigned_at: '2026-07-02T10:30:00+08:00'
		}
	];

	const batches: ReportBatch[] = [];
	const transactions: PPATTransaction[] = [];
	let nextBatchId = 101;
	let nextTxId = 1001;

	const buildBatch = (opts: {
		ppat: PPATRecord;
		month: number;
		year: number;
		count: number;
		version_no: number;
		is_active_version: boolean;
		replaces_batch_id: number | null;
		seedOffset: number;
	}) => {
		const batchId = nextBatchId++;
		const locs = LOCATIONS_BY_SECTION[opts.ppat.assigned_section_id ?? 3] ?? LOCATIONS_BY_SECTION[2];
		const batchRows: PPATTransaction[] = [];

		for (let i = 0; i < opts.count; i++) {
			const idx = opts.seedOffset + i;
			const loc = locs[idx % locs.length];
			const day = String(((i * 3 + opts.month) % 26) + 2).padStart(2, '0');
			const mm = String(opts.month).padStart(2, '0');

			let jenisCode: JenisTransaksiCode = 'PENJUALAN';
			if (idx % 5 === 3) jenisCode = 'APHT';
			else if (idx % 11 === 7) jenisCode = 'HIBAH';
			else if (idx % 13 === 9) jenisCode = 'WARIS';

			const luasTanah = 96 + ((idx * 37) % 420);
			const luasBangunan = jenisCode === 'APHT' && idx % 2 === 0 ? 0 : 36 + ((idx * 19) % 140);
			const njopTanah = luasTanah * 450_000;
			const njopBangunan = luasBangunan * 1_250_000;
			const totalNjop = njopTanah + njopBangunan;

			// Controlled anomalies so audit badges & reconciliation views tell an honest fiscal story
			const isBelowNjop = opts.is_active_version && jenisCode === 'PENJUALAN' && idx % 9 === 4;
			const nilaiPengalihan = isBelowNjop
				? Math.round((totalNjop * 0.84) / 100_000) * 100_000
				: Math.round((totalNjop * (1.14 + (idx % 4) * 0.08)) / 100_000) * 100_000;

			const isExempt = DEFAULT_MAPPING_TEMPLATE.ntpn_exempt_codes.includes(jenisCode);
			const isMissingNtpn = opts.is_active_version && !isExempt && idx % 10 === 6;
			const isTaxMismatch = opts.is_active_version && !isExempt && !isMissingNtpn && idx % 12 === 8;

			const ntpn =
				isExempt || isMissingNtpn
					? null
					: `734${opts.year}${mm}${String(batchId)}${String(i + 1).padStart(3, '0')}K9`;

			const appliedRate = isTaxMismatch ? 0.015 : 0.025;
			const jumlahSetoran = ntpn ? Math.round(nilaiPengalihan * appliedRate) : 0;
			const taxRatioPct =
				jumlahSetoran > 0 && nilaiPengalihan > 0
					? Number(((jumlahSetoran / nilaiPengalihan) * 100).toFixed(4))
					: null;

			const isOutOfPeriod = opts.is_active_version && idx % 17 === 11 && opts.month > 1;
			const aktaMonth = isOutOfPeriod ? String(opts.month - 1).padStart(2, '0') : mm;
			const tglAkta = `${opts.year}-${aktaMonth}-${day}`;
			const tglPenyetoran = ntpn ? `${opts.year}-${mm}-${day}` : null;

			const pembeliNama =
				jenisCode === 'APHT'
					? idx % 2 === 0
						? 'Bank Kalsel Cabang Batulicin'
						: 'PT Bank Rakyat Indonesia (Persero) Tbk'
					: PEMBELI_POOL[idx % PEMBELI_POOL.length];

			const flagBelow = totalNjop > 0 && nilaiPengalihan < totalNjop;
			const flagMissing = !ntpn && !isExempt;
			const flagMismatch =
				taxRatioPct !== null &&
				Math.abs(taxRatioPct - DEFAULT_MAPPING_TEMPLATE.pph_rate_pct) >
					DEFAULT_MAPPING_TEMPLATE.pph_tolerance_pct;
			const flagPeriod = Number(aktaMonth) !== opts.month;

			const tx: PPATTransaction = {
				id: nextTxId++,
				batch_id: batchId,
				ppat_id: opts.ppat.id,
				ppat_nama: opts.ppat.nama_notaris,
				ppat_nik: opts.ppat.nik_notaris,
				section_id: opts.ppat.assigned_section_id,
				section_name: opts.ppat.assigned_section_name,
				period_year: opts.year,
				period_month: opts.month,
				version_no: opts.version_no,
				is_active_version: opts.is_active_version,
				row_no: i + 1,
				no_akta: `${110 + i}/${opts.ppat.id}/${mm}/${opts.year}`,
				tgl_akta: tglAkta,
				jenis_transaksi: JENIS_TRANSAKSI_LABELS[jenisCode],
				jenis_transaksi_code: jenisCode,
				penjual_nama: PENJUAL_POOL[idx % PENJUAL_POOL.length],
				penjual_npwp_nik: `63100${String(10000000000 + idx * 7919).slice(0, 11)}`,
				penjual_alamat: `${loc.jalan} No. ${12 + i}`,
				penjual_desa_kel: loc.desa,
				penjual_kec: loc.kec,
				pembeli_nama: pembeliNama,
				pembeli_npwp_nik: jenisCode === 'APHT' ? null : `63100${String(20000000000 + idx * 6151).slice(0, 11)}`,
				pembeli_alamat: `${loc.jalan} Blok B/${i + 3}`,
				pembeli_desa_kel: loc.desa,
				pembeli_kec: loc.kec,
				objek_alamat: `${loc.jalan} Kav. ${i + 1}`,
				objek_desa_kel: loc.desa,
				objek_kec: loc.kec,
				luas_tanah_m2: luasTanah,
				luas_bangunan_m2: luasBangunan,
				nop: `${loc.nop_prefix}.${String((idx % 28) + 1).padStart(3, '0')}-0${String(100 + i).slice(-3)}.0`,
				njop_tanah: njopTanah,
				njop_bangunan: njopBangunan,
				total_njop: totalNjop,
				nilai_pengalihan: nilaiPengalihan,
				ntpn,
				tgl_penyetoran: tglPenyetoran,
				jumlah_setoran: jumlahSetoran,
				keterangan: jenisCode === 'APHT' ? 'Hak Tanggungan Peringkat I' : null,
				tax_ratio_pct: taxRatioPct,
				flag_below_njop: flagBelow,
				flag_missing_ntpn: flagMissing,
				flag_tax_rate_mismatch: flagMismatch,
				flag_out_of_period: flagPeriod,
				has_anomaly: flagBelow || flagMissing || flagMismatch || flagPeriod
			};
			batchRows.push(tx);
			transactions.push(tx);
		}

		// Totals computed strictly from rows (taste-skill §2.1 rule)
		const sumNilai = batchRows.reduce((acc, r) => acc + r.nilai_pengalihan, 0);
		const sumNjop = batchRows.reduce((acc, r) => acc + r.total_njop, 0);
		const sumSetoran = batchRows.reduce((acc, r) => acc + r.jumlah_setoran, 0);
		const cBelow = batchRows.filter((r) => r.flag_below_njop).length;
		const cMissing = batchRows.filter((r) => r.flag_missing_ntpn).length;
		const cMismatch = batchRows.filter((r) => r.flag_tax_rate_mismatch).length;
		const cPeriod = batchRows.filter((r) => r.flag_out_of_period).length;
		const warnCount = cBelow + cMissing + cMismatch + cPeriod;

		const uploadMonth = opts.month === 12 ? 12 : opts.month + 1;
		const uploadDay = opts.version_no > 1 ? '11' : '07';
		const uploadedAt = `2026-${String(uploadMonth).padStart(2, '0')}-${uploadDay}T09:${String(10 + (batchId % 45)).padStart(2, '0')}:00+08:00`;
		const safeSlug = opts.ppat.nama_notaris
			.replace(/[^A-Za-z0-9]+/g, '_')
			.replace(/^_|_$/g, '')
			.slice(0, 26);

		const sha = `${batchId.toString(16).padStart(4, '0')}9e4c734b2a10f8d1c6e5a4902b7f${opts.month
			.toString(16)
			.padStart(2, '0')}${opts.version_no}d8c4a1e7b2093f561a2c8e4d90b12`.slice(0, 64);

		batches.push({
			id: batchId,
			ppat_id: opts.ppat.id,
			nik_notaris: opts.ppat.nik_notaris,
			nama_notaris: opts.ppat.nama_notaris,
			is_new_ppat: false,
			assigned_section_id: opts.ppat.assigned_section_id,
			assigned_section_name: opts.ppat.assigned_section_name,
			period_year: opts.year,
			period_month: opts.month,
			version_no: opts.version_no,
			is_active_version: opts.is_active_version,
			replaces_batch_id: opts.replaces_batch_id,
			duplicate_sha256_batch_id: null,
			original_filename: `Laporan_PPAT_${safeSlug}_${opts.year}_${String(opts.month).padStart(2, '0')}${opts.version_no > 1 ? `_rev${opts.version_no}` : ''}.xlsx`,
			file_size_bytes: 34_800 + opts.count * 410,
			file_sha256: sha,
			status: 'COMMITTED',
			mapping_mode: 'EXACT_TEMPLATE',
			sheet_name: 'Format',
			data_start_row: 8,
			column_mappings: STANDARD_MAPPINGS,
			available_columns: [],
			issues: [],
			total_rows: batchRows.length,
			valid_rows: batchRows.length,
			warning_count: warnCount,
			error_count: 0,
			anomaly_below_njop: cBelow,
			anomaly_missing_ntpn: cMissing,
			anomaly_tax_mismatch: cMismatch,
			anomaly_out_of_period: cPeriod,
			total_nilai_pengalihan: sumNilai,
			total_njop: sumNjop,
			total_setoran: sumSetoran,
			uploaded_by: 2,
			uploaded_by_name: 'Rina Marlina, A.Md.Pjk.',
			uploaded_at: uploadedAt,
			committed_at: uploadedAt
		});

		return batchId;
	};

	// Populate Jan–Nov 2026 reports with realistic compliance patterns:
	// - PPAT 1 (Pengawasan I): Jan..Nov complete
	// - PPAT 2 (Pengawasan I): Jul..Nov complete
	// - PPAT 3 (Pengawasan I): Aug..Oct reported, Nov MISSING (belum lapor!)
	// - PPAT 4 (Pengawasan II): Jun..Nov complete
	// - PPAT 5 (Pengawasan II): Aug..Nov complete
	// - PPAT 6 (Pengawasan III): Jul..Nov complete
	// - PPAT 7 (Pengawasan III): Sep..Oct reported, Nov MISSING
	// - PPAT 8 (UNASSIGNED): Nov reported (auto-created from Pelayanan upload, waiting for PKD assignment)
	const schedule: Array<{ ppatIdx: number; months: number[]; baseCount: number }> = [
		{ ppatIdx: 0, months: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], baseCount: 7 },
		{ ppatIdx: 1, months: [7, 8, 9, 10, 11], baseCount: 6 },
		{ ppatIdx: 2, months: [8, 9, 10], baseCount: 5 },
		{ ppatIdx: 3, months: [6, 7, 8, 9, 10, 11], baseCount: 7 },
		{ ppatIdx: 4, months: [8, 9, 10, 11], baseCount: 5 },
		{ ppatIdx: 5, months: [7, 8, 9, 10, 11], baseCount: 6 },
		{ ppatIdx: 6, months: [9, 10], baseCount: 5 },
		{ ppatIdx: 7, months: [11], baseCount: 6 }
	];

	for (const plan of schedule) {
		const ppat = ppats[plan.ppatIdx];
		for (const m of plan.months) {
			const count = plan.baseCount + ((m + plan.ppatIdx) % 4);
			buildBatch({
				ppat,
				month: m,
				year: 2026,
				count,
				version_no: 1,
				is_active_version: true,
				replaces_batch_id: null,
				seedOffset: ppat.id * 100 + m * 9
			});
		}
	}

	// Recompute PPAT YTD summaries strictly from active transactions
	for (const p of ppats) {
		const activeBatches = batches.filter((b) => b.ppat_id === p.id && b.is_active_version && b.status === 'COMMITTED');
		const activeTxs = transactions.filter((t) => t.ppat_id === p.id && t.is_active_version);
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

	const audit_logs: AuditLogEntry[] = [
		{
			id: 1,
			user_id: 2,
			user_name: 'Rina Marlina, A.Md.Pjk.',
			user_role: 'PELAYANAN',
			action: 'UPLOAD_COMMIT',
			target_type: 'REPORT_BATCH',
			target_id: String(batches[batches.length - 1]?.id ?? 101),
			summary: 'Publikasi laporan November 2026 — Fajar Hidayatullah, S.H., M.Kn. (PPAT baru otomatis dibuat sebagai Belum Di-assign)',
			ip_address: '10.73.4.22',
			created_at: '2026-12-12T10:18:00+08:00'
		},
		{
			id: 2,
			user_id: 2,
			user_name: 'Rina Marlina, A.Md.Pjk.',
			user_role: 'PELAYANAN',
			action: 'UPLOAD_COMMIT',
			target_type: 'REPORT_BATCH',
			target_id: String(batches.find((b) => b.ppat_id === 1 && b.period_month === 10)?.id ?? 110),
			summary: 'Publikasi laporan Oktober 2026 — Hj. Siti Rahmawati, S.H., M.Kn. (menggantikan laporan sebelumnya)',
			ip_address: '10.73.4.22',
			created_at: '2026-11-11T09:34:00+08:00'
		},
		{
			id: 3,
			user_id: 1,
			user_name: 'Ahmad Rizky Pratama, S.Kom.',
			user_role: 'PKD',
			action: 'PPAT_ASSIGN',
			target_type: 'PPAT_MASTER',
			target_id: '4',
			summary: 'Pemindahan Irwan Setiawan, S.H., M.Kn. dari Seksi Pengawasan I ke Seksi Pengawasan II',
			ip_address: '10.73.4.11',
			created_at: '2026-07-02T10:30:00+08:00'
		},
		{
			id: 4,
			user_id: 3,
			user_name: 'Hendra Saputra, S.E.',
			user_role: 'PENGAWASAN',
			action: 'DATA_EXPORT',
			target_type: 'TRANSACTIONS',
			target_id: 'PENGAWASAN_1',
			summary: 'Ekspor data olahan Seksi Pengawasan I periode November 2026 (.xlsx)',
			ip_address: '10.73.4.45',
			created_at: '2026-12-28T09:12:00+08:00'
		}
	];

	return {
		sections,
		users,
		passwords,
		ppats,
		assignment_history,
		batches,
		transactions,
		audit_logs
	};
}
