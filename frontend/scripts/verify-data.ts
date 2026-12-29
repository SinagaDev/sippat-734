import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { computeSha256Hex, DEFAULT_MAPPING_TEMPLATE, parseExcelWorkbook } from '../src/lib/excel-engine.ts';
import { createInitialSeedDatabase } from '../src/lib/seed-data.ts';

async function main() {
	// 1. Verify seed dataset arithmetic reconciliation
	const db = createInitialSeedDatabase();
	for (const batch of db.batches) {
		const rows = db.transactions.filter((t) => t.batch_id === batch.id);
		assert.equal(rows.length, batch.total_rows, `Batch ${batch.id} row count mismatch`);
		const sumNilai = rows.reduce((a, r) => a + r.nilai_pengalihan, 0);
		const sumNjop = rows.reduce((a, r) => a + r.total_njop, 0);
		const sumSetoran = rows.reduce((a, r) => a + r.jumlah_setoran, 0);
		assert.equal(sumNilai, batch.total_nilai_pengalihan, `Batch ${batch.id} nilai_pengalihan mismatch`);
		assert.equal(sumNjop, batch.total_njop, `Batch ${batch.id} total_njop mismatch`);
		assert.equal(sumSetoran, batch.total_setoran, `Batch ${batch.id} total_setoran mismatch`);
	}

	for (const ppat of db.ppats) {
		const activeRows = db.transactions.filter((t) => t.ppat_id === ppat.id && t.is_active_version);
		assert.equal(activeRows.length, ppat.total_akta_ytd, `PPAT ${ppat.id} YTD count mismatch`);
		assert.equal(
			activeRows.reduce((a, r) => a + r.nilai_pengalihan, 0),
			ppat.total_nilai_ytd,
			`PPAT ${ppat.id} YTD nilai mismatch`
		);
	}

	// 2. Verify PRD §12 UAT #1 against real Laporan_PPAT_200_Contoh.xlsx
	const samplePath = path.resolve(
		import.meta.dirname,
		'../../outputs/ppat-200/Laporan_PPAT_200_Contoh.xlsx'
	);
	const buf = fs.readFileSync(samplePath);
	const arrayBuf = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
	const sha = await computeSha256Hex(arrayBuf);
	assert.equal(sha.length, 64, 'SHA-256 hex must be 64 chars');

	const parsed = await parseExcelWorkbook(arrayBuf, DEFAULT_MAPPING_TEMPLATE);
	assert.equal(parsed.mapping_mode, 'EXACT_TEMPLATE', 'Expected EXACT_TEMPLATE on sample');
	assert.equal(parsed.raw_nik_notaris, '0000000000000000', 'Leading zeros in NIK Notaris must be preserved');
	assert.equal(parsed.period_month, 11, 'Expected November (11)');
	assert.equal(parsed.period_year, 2026, 'Expected 2026');
	assert.equal(parsed.transactions.length, 200, 'Expected 200 valid rows');

	const errors = parsed.issues.filter((i) => i.severity === 'ERROR');
	assert.equal(errors.length, 0, `Expected 0 blocking errors, got ${errors.length}`);

	const aphtRows = parsed.transactions.filter((t) => t.jenis_transaksi_code === 'APHT');
	assert.equal(aphtRows.length, 50, 'Expected 50 APHT rows');
	assert.equal(
		aphtRows.filter((t) => t.flag_missing_ntpn).length,
		0,
		'APHT rows must not trigger false-positive missing NTPN warning'
	);

	console.log(
		`OK: ${db.batches.length} seed batches (${db.transactions.length} rows) reconciled + sample Excel parsed (200 rows, 0 errors, SHA-256 ${sha.slice(0, 12)}...).`
	);
}

main().catch((err) => {
	console.error(err);
	process.exit(1);
});
