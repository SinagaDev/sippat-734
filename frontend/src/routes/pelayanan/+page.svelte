<script lang="ts">
	import { appService } from '$lib/api/store.svelte';
	import { JENIS_TRANSAKSI_LABELS } from '$lib/excel-engine';
	import {
		formatBytes,
		formatDateID,
		formatDateTimeID,
		formatIDR,
		formatInt,
		MONTH_NAMES_ID,
		monthLabel
	} from '$lib/format';
	import type { CanonicalFieldKey, PPATTransaction, ReportBatch } from '$lib/types';

	let fileInput = $state<HTMLInputElement | null>(null);
	let pdfInput = $state<HTMLInputElement | null>(null);
	let pendingPdfFile = $state<File | null>(null);
	let pdfDragOver = $state(false);
	let dragOver = $state(false);
	let processing = $state(false);
	let feedbackError = $state('');
	let commitSuccessMsg = $state('');

	let stagingBatch = $state<ReportBatch | null>(null);
	let previewRows = $state<
		Omit<
			PPATTransaction,
			'id' | 'batch_id' | 'ppat_id' | 'section_id' | 'section_name' | 'version_no' | 'is_active_version'
		>[]
	>([]);
	let activeStagingTab = $state<'mapping' | 'rows' | 'issues'>('mapping');

	// Editable metadata fields in staging
	let editNik = $state('');
	let editNama = $state('');
	let nikLookupHint = $state('');
	let nikLookupSeq = 0;
	const currentYear = new Date().getFullYear();
	let editMonth = $state(new Date().getMonth() + 1);
	let editYear = $state(currentYear);

	// PDF-only report fields (when uploading PDF without Excel)
	let pdfNik = $state('');
	let pdfNama = $state('');
	let pdfNikHint = $state('');
	let pdfNikSeq = 0;
	let pdfMonth = $state(new Date().getMonth() + 1);
	let pdfYear = $state(currentYear);
	let pdfCounts = $state<Record<string, number>>({
		APHT: 0,
		PENJUALAN: 0,
		HIBAH: 0,
		WARIS: 0
	});
	const PDF_MANUAL_CODES = Object.keys(JENIS_TRANSAKSI_LABELS);
	const pdfTotalManual = $derived(
		Object.values(pdfCounts).reduce((sum, n) => sum + (Number(n) > 0 ? Math.floor(Number(n)) : 0), 0)
	);
	let showAllPdfTypes = $state(false);
	const visiblePdfCodes = $derived(
		showAllPdfTypes ? PDF_MANUAL_CODES : ['APHT', 'PENJUALAN', 'HIBAH', 'WARIS']
	);

	async function runPdfNikLookup(rawNik: string) {
		if (!appService.isLiveApi) return;
		const digits = rawNik.replace(/\D/g, '');
		if (digits.length < 15) {
			pdfNikHint = '';
			return;
		}
		const seq = ++pdfNikSeq;
		try {
			const res = await appService.lookupNikName(digits);
			if (seq !== pdfNikSeq) return;
			if (res.found && res.nama) {
				pdfNama = res.nama;
				pdfNikHint =
					res.source === 'PPAT'
						? `Terdaftar di Master PPAT${res.section_name ? ` (${res.section_name})` : ''}`
						: `Ditemukan di Master File WP${res.section_name ? ` (${res.section_name})` : ''}`;
			} else {
				pdfNikHint = '';
			}
		} catch {
			if (seq === pdfNikSeq) pdfNikHint = '';
		}
	}

	async function handleCommitPdfOnly(e: SubmitEvent) {
		e.preventDefault();
		if (!pendingPdfFile || processing) return;
		feedbackError = '';
		commitSuccessMsg = '';
		if (!pdfNama.trim()) {
			feedbackError = 'Nama PPAT / Notaris wajib diisi.';
			return;
		}
		const cleanedCounts: Record<string, number> = {};
		for (const [k, v] of Object.entries(pdfCounts)) {
			const n = Math.floor(Number(v));
			if (n > 0) cleanedCounts[k] = n;
		}
		processing = true;
		try {
			const saved = await appService.uploadPdfOnly({
				file: pendingPdfFile,
				nama_notaris: pdfNama.trim(),
				nik_notaris: pdfNik.trim(),
				period_year: Number(pdfYear),
				period_month: Number(pdfMonth),
				manual_jenis_counts: cleanedCounts
			});
			commitSuccessMsg = `Scan surat PDF "${saved.letter_pdf_filename}" untuk ${saved.nama_notaris} (${monthLabel(saved.period_month)} ${saved.period_year}, ${formatInt(saved.total_rows)} akta) berhasil disimpan.`;
			pendingPdfFile = null;
			pdfNik = '';
			pdfNama = '';
			pdfNikHint = '';
			pdfCounts = { APHT: 0, PENJUALAN: 0, HIBAH: 0, WARIS: 0 };
			showAllPdfTypes = false;
		} catch (err) {
			feedbackError = err instanceof Error ? err.message : 'Gagal menyimpan laporan PDF.';
		} finally {
			processing = false;
		}
	}

	async function runNikLookup(rawNik: string, overwriteName = true) {
		if (!appService.isLiveApi) return;
		const digits = rawNik.replace(/\D/g, '');
		if (digits.length < 15) {
			nikLookupHint = '';
			return;
		}
		const seq = ++nikLookupSeq;
		try {
			const res = await appService.lookupNikName(digits);
			if (seq !== nikLookupSeq) return;
			if (res.found && res.nama) {
				if (overwriteName || !editNama.trim()) {
					editNama = res.nama;
				}
				nikLookupHint =
					res.source === 'PPAT'
						? `Terdaftar di Master PPAT${res.section_name ? ` (${res.section_name})` : ''}`
						: `Ditemukan di Master File WP${res.section_name ? ` (${res.section_name})` : ''}`;
			} else {
				nikLookupHint = '';
			}
		} catch {
			if (seq === nikLookupSeq) nikLookupHint = '';
		}
	}

	const myUploads = $derived(appService.currentUser ? appService.listUploads() : []);
	const metadataDirty = $derived(
		Boolean(
			stagingBatch &&
				(editNik.trim() !== stagingBatch.nik_notaris ||
					editNama.trim() !== stagingBatch.nama_notaris ||
					Number(editMonth) !== stagingBatch.period_month ||
					Number(editYear) !== stagingBatch.period_year)
		)
	);

	function syncEditFields(b: ReportBatch) {
		editNik = b.nik_notaris;
		editNama = b.nama_notaris;
		editMonth = b.period_month;
		editYear = b.period_year;
		nikLookupHint = '';
		if (b.nik_notaris) {
			runNikLookup(b.nik_notaris, !b.nama_notaris?.trim());
		}
	}

	async function processSelectedFile(file: File) {
		feedbackError = '';
		commitSuccessMsg = '';
		processing = true;
		try {
			const res = await appService.previewExcelUpload(file);
			let batch = res.batch;
			if (pendingPdfFile && appService.isLiveApi) {
				try {
					const updated = await appService.uploadLetterPdf(batch.id, pendingPdfFile);
					batch = {
						...batch,
						letter_pdf_filename: updated.letter_pdf_filename,
						letter_pdf_size_bytes: updated.letter_pdf_size_bytes,
						letter_pdf_sha256: updated.letter_pdf_sha256
					};
					pendingPdfFile = null;
				} catch (pdfErr) {
					feedbackError = pdfErr instanceof Error ? pdfErr.message : 'Excel terbaca, tetapi PDF scan surat gagal diunggah.';
				}
			}
			stagingBatch = batch;
			previewRows = res.previewRows;
			syncEditFields(batch);
			activeStagingTab = batch.error_count > 0 ? 'issues' : 'mapping';
		} catch (err) {
			feedbackError = err instanceof Error ? err.message : 'Gagal membaca berkas Excel.';
		} finally {
			processing = false;
		}
	}

	function handleSelectPendingPdf(file: File) {
		feedbackError = '';
		if (!file.name.toLowerCase().endsWith('.pdf')) {
			feedbackError = 'Lampiran scan surat wajib berformat PDF (.pdf).';
			return;
		}
		pendingPdfFile = file;
	}

	function handleFileChange(e: Event) {
		const input = e.currentTarget as HTMLInputElement;
		const file = input.files?.[0];
		if (file) {
			processSelectedFile(file);
		}
		input.value = '';
	}

	function handleDrop(e: DragEvent) {
		e.preventDefault();
		dragOver = false;
		const file = e.dataTransfer?.files?.[0];
		if (file) {
			processSelectedFile(file);
		}
	}

	async function handleRemapColumn(key: string, rawVal: string) {
		if (!stagingBatch) return;
		const colIdx = rawVal === '' ? null : Number(rawVal);
		try {
			const res = await appService.remapStagingBatch(stagingBatch.id, {
				column_overrides: { [key]: colIdx }
			});
			stagingBatch = { ...res.batch };
			previewRows = res.previewRows;
		} catch (err) {
			feedbackError = err instanceof Error ? err.message : 'Gagal memetakan ulang kolom.';
		}
	}

	async function handleCommit() {
		if (!stagingBatch || processing) return;
		feedbackError = '';
		processing = true;
		try {
			if (metadataDirty) {
				const res = await appService.remapStagingBatch(stagingBatch.id, {
					nik_notaris: editNik,
					nama_notaris: editNama,
					period_month: Number(editMonth),
					period_year: Number(editYear)
				});
				stagingBatch = { ...res.batch };
				previewRows = res.previewRows;
				syncEditFields(res.batch);
				if (res.batch.error_count > 0) {
					activeStagingTab = 'issues';
					feedbackError = `Metadata diperbarui, namun masih ada ${res.batch.error_count} error penghalang sebelum laporan dapat disimpan.`;
					return;
				}
			}
			const committed = await appService.commitStagingBatch(stagingBatch.id);
			commitSuccessMsg = `Laporan ${committed.nama_notaris} periode ${monthLabel(committed.period_month)} ${committed.period_year} (${formatInt(committed.total_rows)} akta) berhasil disimpan ke basis data.`;
			stagingBatch = null;
			previewRows = [];
		} catch (err) {
			feedbackError = err instanceof Error ? err.message : 'Gagal mempublikasikan laporan.';
		} finally {
			processing = false;
		}
	}

	async function handleCancelStaging() {
		if (!stagingBatch) return;
		await appService.cancelStagingBatch(stagingBatch.id);
		stagingBatch = null;
		previewRows = [];
	}

	async function handleResumeHistoryStaging(batchId: number) {
		feedbackError = '';
		commitSuccessMsg = '';
		processing = true;
		try {
			const res = await appService.remapStagingBatch(batchId, {});
			stagingBatch = { ...res.batch };
			previewRows = res.previewRows;
			syncEditFields(res.batch);
			activeStagingTab = res.batch.error_count > 0 ? 'issues' : 'mapping';
		} catch (err) {
			feedbackError = err instanceof Error ? err.message : 'Gagal membuka kembali data staging.';
		} finally {
			processing = false;
		}
	}

	async function handleCancelHistoryStaging(batchId: number) {
		feedbackError = '';
		try {
			await appService.cancelStagingBatch(batchId);
			if (stagingBatch?.id === batchId) {
				stagingBatch = null;
				previewRows = [];
			}
		} catch (err) {
			feedbackError = err instanceof Error ? err.message : 'Gagal membatalkan data staging.';
		}
	}

	function sampleForMapping(batch: ReportBatch, colIndex: number | null): string {
		if (colIndex === null) return '—';
		return batch.available_columns.find((a) => a.col_index === colIndex)?.sample_value || '—';
	}

	function primaryRowFlag(
		r: Omit<
			PPATTransaction,
			'id' | 'batch_id' | 'ppat_id' | 'section_id' | 'section_name' | 'version_no' | 'is_active_version'
		>
	): { label: string; cls: string } {
		if (r.flag_below_njop) return { label: 'Di bawah NJOP', cls: 'pill neg' };
		if (r.flag_missing_ntpn) return { label: 'Tanpa NTPN', cls: 'pill neg' };
		if (r.flag_tax_rate_mismatch) return { label: 'Tarif ≠ 2,5%', cls: 'pill warn' };
		if (r.flag_out_of_period) return { label: 'Luar periode', cls: 'pill warn' };
		return { label: 'Sesuai', cls: 'pill pos' };
	}
</script>

<svelte:head>
	<title>Unggah Laporan Excel — SIPPAT 734</title>
</svelte:head>

<div class="title-row">
	<div>
		<h1>Unggah laporan bulanan PPAT</h1>
		<p class="title-sub">Periksa struktur dan pemetaan kolom sesuai PMK 261/PMK.03/2016 sebelum menyimpan laporan.</p>
	</div>
	<div class="title-actions">
		{#if stagingBatch}
			<button
				type="button"
				class="btn btn-primary"
				onclick={() => fileInput?.click()}
				disabled={processing}
			>
				Pilih berkas Excel
			</button>
		{/if}
		<input
			bind:this={fileInput}
			type="file"
			accept=".xlsx,.xlsm"
			style="display: none;"
			onchange={handleFileChange}
			aria-describedby="upload-file-limits"
		/>
	</div>
</div>

{#if feedbackError}
	<div
		role="alert"
		style="padding: 12px 14px; border-radius: var(--radius-card); background: var(--pill-negative-bg); color: var(--pill-negative-ink); margin-bottom: var(--gap); font-size: 13px;"
	>
		{feedbackError}
	</div>
{/if}

{#if commitSuccessMsg}
	<div
		role="status"
		style="padding: 12px 14px; border-radius: var(--radius-card); background: var(--pill-positive-bg); color: var(--pill-positive-ink); margin-bottom: var(--gap); font-size: 13px;"
	>
		{commitSuccessMsg}
	</div>
{/if}

{#if !stagingBatch}
	<div class="app-grid" style="margin-bottom: var(--gap);">
		<section
			class="panel"
			style="grid-column: span 6; border-style: dashed; border-color: {dragOver ? 'var(--accent)' : 'var(--control)'}; background: {dragOver ? 'var(--raised)' : 'var(--surface)'}; min-height: 260px; justify-content: center; align-items: center; text-align: center; gap: 10px;"
			aria-label="Area unggah berkas Excel"
			ondragover={(e) => {
				e.preventDefault();
				dragOver = true;
			}}
			ondragleave={() => (dragOver = false)}
			ondrop={handleDrop}
		>
			<svg width="52" height="52" viewBox="0 0 56 56" aria-hidden="true">
				<path fill="var(--gold)" d="M5 11h17l6 6h23v29H5z" />
				<rect x="12" y="7" width="32" height="36" rx="3" stroke="var(--accent)" stroke-width="2" fill="white" />
				<path d="M20 14h16m-16 5h12" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" />
				<path fill="var(--primary)" d="M2 24h52l-4 25H6z" />
				<path d="M28 43V30m-6 6 6-6 6 6" fill="none" stroke="white" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" />
			</svg>
			<div aria-live="polite" style="font-size: 16px; font-weight: 600;">
				{processing ? 'Memindai lembar kerja & menghitung SHA-256...' : '1. Upload laporan Excel'}
			</div>
			<p id="upload-file-limits" style="font-size: 13px; color: var(--muted); max-width: 44ch;">
				Berkas <code class="mono-id">.xlsx</code> atau <code class="mono-id">.xlsm</code> hingga 25 MB. Makro tidak dijalankan.
			</p>
			<div style="display: flex; gap: 8px; flex-wrap: wrap; justify-content: center; margin-top: 6px;">
				<button type="button" class="btn btn-primary" onclick={() => fileInput?.click()} disabled={processing}>
					Pilih berkas Excel
				</button>
			</div>
		</section>

		<section
			class="panel"
			style="grid-column: span 6; border-style: dashed; border-color: {pdfDragOver ? 'var(--accent)' : pendingPdfFile ? '#86dfb2' : 'var(--control)'}; background: {pdfDragOver ? 'var(--raised)' : pendingPdfFile ? '#ecfdf3' : 'var(--surface)'}; min-height: 260px; justify-content: center; align-items: center; text-align: center; gap: 10px;"
			aria-label="Area unggah PDF scan surat pengantar"
			ondragover={(e) => {
				e.preventDefault();
				pdfDragOver = true;
			}}
			ondragleave={() => (pdfDragOver = false)}
			ondrop={(e) => {
				e.preventDefault();
				pdfDragOver = false;
				const f = e.dataTransfer?.files?.[0];
				if (f) handleSelectPendingPdf(f);
			}}
		>
			<input
				type="file"
				accept="application/pdf,.pdf"
				style="display: none;"
				bind:this={pdfInput}
				onchange={(e) => {
					const input = e.currentTarget as HTMLInputElement;
					const f = input.files?.[0];
					if (f) handleSelectPendingPdf(f);
					input.value = '';
				}}
			/>
			<svg width="52" height="52" viewBox="0 0 56 56" aria-hidden="true">
				<rect x="10" y="6" width="36" height="44" rx="4" fill="#fef2f2" stroke="#c4242a" stroke-width="2" />
				<path d="M18 18h20M18 26h20M18 34h12" stroke="#c4242a" stroke-width="2.2" stroke-linecap="round" />
				<rect x="14" y="39" width="28" height="10" rx="2" fill="#c4242a" />
				<text x="28" y="47" text-anchor="middle" fill="white" font-size="7.5" font-weight="700" font-family="sans-serif">PDF</text>
			</svg>
			<div style="font-size: 16px; font-weight: 600;">
				{pendingPdfFile ? 'Scan surat siap dilampirkan' : '2. Upload scan surat PDF (opsional)'}
			</div>
			{#if pendingPdfFile}
				<p style="font-size: 13px; color: var(--positive); font-weight: 500; max-width: 44ch;">
					{pendingPdfFile.name} ({formatBytes(pendingPdfFile.size)})
				</p>
			{:else}
				<p style="font-size: 13px; color: var(--muted); max-width: 44ch;">
					Letakkan file scan surat pengantar <code class="mono-id">.pdf</code> (maks. 20 MB). Otomatis menempel saat Excel diunggah.
				</p>
			{/if}
			<div style="display: flex; gap: 8px; flex-wrap: wrap; justify-content: center; margin-top: 6px;">
				<button type="button" class="btn" onclick={() => pdfInput?.click()} disabled={processing}>
					{pendingPdfFile ? 'Ganti file PDF' : 'Pilih file PDF'}
				</button>
				{#if pendingPdfFile}
					<button type="button" class="btn btn-danger" onclick={() => (pendingPdfFile = null)} disabled={processing}>
						Hapus
					</button>
				{/if}
			</div>
		</section>
	</div>

	{#if pendingPdfFile && appService.isLiveApi}
		<section class="panel" style="margin-bottom: var(--gap);">
			<div class="panel-header">
				<div>
					<h2>Simpan laporan PDF saja (tanpa Excel)</h2>
					<div class="panel-meta">
						Atau unggah berkas Excel di kotak kiri agar PDF otomatis menempel pada laporan Excel.
					</div>
				</div>
				<span class="pill pos">{pendingPdfFile.name}</span>
			</div>

			<form onsubmit={handleCommitPdfOnly} style="display: grid; gap: 14px;">
				<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px;">
					<div class="form-field">
						<label for="pdf-nik">NIK PPAT (opsional)</label>
						<input
							id="pdf-nik"
							class="form-input mono-id"
							type="text"
							maxlength="20"
							placeholder="16 digit — nama otomatis muncul"
							bind:value={pdfNik}
							oninput={(e) => runPdfNikLookup((e.currentTarget as HTMLInputElement).value)}
						/>
						{#if pdfNikHint}
							<span style="font-size: 11px; color: var(--positive);">{pdfNikHint}</span>
						{/if}
					</div>
					<div class="form-field">
						<label for="pdf-nama">Nama PPAT / Notaris *</label>
						<input
							id="pdf-nama"
							class="form-input"
							type="text"
							required
							placeholder="Wajib diisi"
							bind:value={pdfNama}
						/>
					</div>
					<div class="form-field">
						<label for="pdf-month">Bulan laporan *</label>
						<select id="pdf-month" class="control-select" style="width: 100%; height: 40px;" bind:value={pdfMonth}>
							{#each MONTH_NAMES_ID as mName, idx (mName)}
								<option value={idx + 1}>{mName}</option>
							{/each}
						</select>
					</div>
					<div class="form-field">
						<label for="pdf-year">Tahun laporan *</label>
						<input
							id="pdf-year"
							class="form-input num"
							type="number"
							min="2000"
							max="2100"
							required
							bind:value={pdfYear}
						/>
					</div>
				</div>

				<div style="padding-top: 8px; border-top: 1px solid var(--rule);">
					<div style="display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; flex-wrap: wrap;">
						<span style="font-size: 13px; font-weight: 600;">
							Jumlah akta per jenis transaksi (opsional) · Total: <span class="num">{formatInt(pdfTotalManual)}</span> akta
						</span>
						<button type="button" class="btn-link" onclick={() => (showAllPdfTypes = !showAllPdfTypes)}>
							{showAllPdfTypes ? 'Tampilkan ringkas' : 'Tampilkan semua jenis'}
						</button>
					</div>
					<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px;">
						{#each visiblePdfCodes as code (code)}
							<div class="form-field">
								<label for="pdf-cnt-{code}">{JENIS_TRANSAKSI_LABELS[code as keyof typeof JENIS_TRANSAKSI_LABELS]}</label>
								<input
									id="pdf-cnt-{code}"
									class="form-input num"
									type="number"
									min="0"
									step="1"
									bind:value={pdfCounts[code]}
								/>
							</div>
						{/each}
					</div>
				</div>

				<div style="display: flex; justify-content: flex-end; gap: 8px;">
					<button type="button" class="btn" onclick={() => (pendingPdfFile = null)} disabled={processing}>
						Batal
					</button>
					<button type="submit" class="btn btn-primary" disabled={processing}>
						{processing ? 'Menyimpan…' : 'Simpan laporan PDF'}
					</button>
				</div>
			</form>
		</section>
	{/if}
{:else}
	<!-- STAGING PREVIEW & MAPPING WORKBENCH -->
	{#if stagingBatch.replaces_batch_id}
		<div class="notice-bar">
			<span>
				Laporan untuk {stagingBatch.nama_notaris} periode {monthLabel(stagingBatch.period_month)} {stagingBatch.period_year} sudah ada di basis data. Menyimpan berkas ini akan <strong>mengganti seluruh data lama</strong> pada periode tersebut.
			</span>
		</div>
	{:else if stagingBatch.duplicate_sha256_batch_id}
		<div class="notice-bar">
			<span>
				Checksum SHA-256 berkas ini identik dengan Batch #{stagingBatch.duplicate_sha256_batch_id} yang sudah tersimpan sebelumnya.
			</span>
		</div>
	{/if}

	<div class="kpi-strip upload-summary">
		<div class="kpi-cell">
			<div class="kpi-label">Baris akta terdeteksi</div>
			<div class="kpi-value lead num">{formatInt(stagingBatch.total_rows)}</div>
			<div class="kpi-sub">Sheet "{stagingBatch.sheet_name}" mulai baris {stagingBatch.data_start_row}</div>
		</div>
		<div class="kpi-cell">
			<div class="kpi-label">Total nilai pengalihan</div>
			<div class="kpi-value num">{formatIDR(stagingBatch.total_nilai_pengalihan)}</div>
			<div class="kpi-sub">Total NJOP {formatIDR(stagingBatch.total_njop)}</div>
		</div>
		<div class="kpi-cell">
			<div class="kpi-label">Total bukti setoran NTPN</div>
			<div class="kpi-value num">{formatIDR(stagingBatch.total_setoran)}</div>
			<div class="kpi-sub">Referensi PPh {appService.template.pph_rate_pct}%</div>
		</div>
		<div class="kpi-cell">
			<div class="kpi-label">Status validasi</div>
			<div class="kpi-value num">
				{#if stagingBatch.error_count > 0}
					<span style="color: var(--negative);">{stagingBatch.error_count} error</span>
				{:else}
					<span style="color: var(--positive);">Siap simpan</span>
				{/if}
			</div>
			<div class="kpi-sub">{formatInt(stagingBatch.warning_count)} catatan anomali pajak</div>
		</div>
	</div>

	<section class="panel" style="margin-bottom: var(--gap);">
		<div class="panel-header">
			<div>
				<h2>Metadata laporan & status registrasi PPAT</h2>
				<div class="panel-meta">
					Berkas: <strong>{stagingBatch.original_filename}</strong> ({formatBytes(stagingBatch.file_size_bytes)}) · SHA-256 <span class="mono-id">{stagingBatch.file_sha256.slice(0, 16)}…</span>
				</div>
			</div>
			<div style="display: flex; gap: 8px; flex-wrap: wrap;">
				{#if stagingBatch.is_new_ppat}
					<span class="pill warn">PPAT baru · Menunggu penugasan</span>
				{:else}
					<span class="pill pos">Terdaftar · {stagingBatch.assigned_section_name ?? 'Belum ditugaskan'}</span>
				{/if}
				{#if stagingBatch.replaces_batch_id}
					<span class="pill warn">Menggantikan data periode ini</span>
				{:else}
					<span class="pill">Laporan final</span>
				{/if}
				<span class="pill">
					{stagingBatch.mapping_mode === 'EXACT_TEMPLATE'
						? 'Template baku 100%'
						: stagingBatch.mapping_mode === 'FUZZY_AUTO'
							? 'Deteksi fuzzy otomatis'
							: 'Pemetaan manual'}
				</span>
			</div>
		</div>

		<div
			style="display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; align-items: end;"
		>
			<div class="form-field">
				<label for="meta-nik">NIK Notaris (16 digit)</label>
				<input
					id="meta-nik"
					class="control-input mono-id"
					type="text"
					bind:value={editNik}
					oninput={(e) => runNikLookup((e.currentTarget as HTMLInputElement).value, true)}
				/>
			</div>
			<div class="form-field">
				<label for="meta-nama">
					Nama Notaris / PPAT
					{#if nikLookupHint}
						<span style="font-size: 11px; color: var(--positive); font-weight: 500;">· {nikLookupHint}</span>
					{/if}
				</label>
				<input id="meta-nama" class="control-input" type="text" bind:value={editNama} />
			</div>
			<div class="form-field">
				<label for="meta-bulan">Bulan laporan</label>
				<select id="meta-bulan" class="control-select" bind:value={editMonth}>
					{#each MONTH_NAMES_ID as mName, idx (mName)}
						<option value={idx + 1}>{mName}</option>
					{/each}
				</select>
			</div>
			<div class="form-field">
				<label for="meta-tahun">Tahun laporan</label>
				<input id="meta-tahun" class="control-input num" type="number" min="2000" max={currentYear + 2} bind:value={editYear} />
			</div>
			<div>
				<button
					type="button"
					class="btn btn-primary"
					style="width: 100%;"
					disabled={processing || (stagingBatch.error_count > 0 && !metadataDirty)}
					onclick={handleCommit}
				>
					{processing ? 'Menyimpan...' : 'Submit'}
				</button>
			</div>
		</div>
	</section>

	<section class="panel" style="margin-bottom: var(--gap);">
		<div class="panel-header" style="justify-content: flex-start; align-items: center; gap: 16px; flex-wrap: wrap; margin-bottom: 0;">
			<div>
				<h2 style="font-size: 15px;">Lampiran scan surat pengantar (PDF, opsional)</h2>
				<div class="panel-meta">
					{#if stagingBatch.letter_pdf_filename}
						Terlampir: <strong>{stagingBatch.letter_pdf_filename}</strong>
					{:else}
						Belum ada file PDF scan surat yang dilampirkan untuk laporan ini.
					{/if}
				</div>
			</div>
			{#if appService.isLiveApi}
				<div style="display: flex; gap: 8px; align-items: center;">
					{#if stagingBatch.letter_pdf_filename}
						<a href={appService.letterPdfUrl(stagingBatch.id)} target="_blank" rel="noopener" class="btn">
							Lihat PDF ↗
						</a>
					{/if}
					<label class="btn" style="cursor: pointer;">
						{stagingBatch.letter_pdf_filename ? 'Ganti PDF' : 'Unggah PDF'}
						<input
							type="file"
							accept="application/pdf,.pdf"
							style="display: none;"
							onchange={async (e) => {
								const input = e.currentTarget as HTMLInputElement;
								const f = input.files?.[0];
								input.value = '';
								if (!f || !stagingBatch) return;
								try {
									const updated = await appService.uploadLetterPdf(stagingBatch.id, f);
									stagingBatch = { ...stagingBatch, letter_pdf_filename: updated.letter_pdf_filename, letter_pdf_size_bytes: updated.letter_pdf_size_bytes, letter_pdf_sha256: updated.letter_pdf_sha256 };
									appService.showToast(`PDF "${f.name}" berhasil dilampirkan.`);
								} catch (err) {
									feedbackError = err instanceof Error ? err.message : 'Gagal mengunggah PDF scan surat.';
								}
							}}
						/>
					</label>
				</div>
			{/if}
		</div>
	</section>

	<section class="panel" style="margin-bottom: var(--gap);">
		<div class="underline-tabs" role="tablist" aria-label="Detail peninjauan berkas">
			<button
				type="button"
				role="tab"
				class="underline-tab"
				aria-selected={activeStagingTab === 'mapping'}
				onclick={() => (activeStagingTab = 'mapping')}
			>
				Pemetaan kolom ({stagingBatch.column_mappings.filter((c) => c.excel_col_index !== null).length}/{stagingBatch.column_mappings.length})
			</button>
			<button
				type="button"
				role="tab"
				class="underline-tab"
				aria-selected={activeStagingTab === 'rows'}
				onclick={() => (activeStagingTab = 'rows')}
			>
				Pratinjau transaksi ({formatInt(previewRows.length)})
			</button>
			<button
				type="button"
				role="tab"
				class="underline-tab"
				aria-selected={activeStagingTab === 'issues'}
				onclick={() => (activeStagingTab = 'issues')}
			>
				Catatan validasi ({stagingBatch.error_count} error · {stagingBatch.warning_count} peringatan)
			</button>
		</div>

		{#if activeStagingTab === 'mapping'}
			<div class="table-wrap">
				<table class="data-table">
					<thead>
						<tr>
							<th>Kode</th>
							<th>Kolom basis data (PMK 261/2016)</th>
							<th>Sifat</th>
							<th>Kolom Excel terpetakan</th>
							<th>Contoh nilai baris pertama</th>
							<th>Status pencocokan</th>
						</tr>
					</thead>
					<tbody>
						{#each stagingBatch.column_mappings as col (col.canonical_key)}
							<tr>
								<td class="mono-id">{col.petunjuk_no}</td>
								<td style="font-weight: 500;">{col.label}</td>
								<td>
									{#if col.required}
										<span style="font-weight: 500; color: var(--text);">Wajib</span>
									{:else}
										<span style="color: var(--muted);">Opsional</span>
									{/if}
								</td>
								<td>
									<select
										class="control-select"
										style="width: min(320px, 100%);"
										value={col.excel_col_index ?? ''}
										onchange={(e) =>
											handleRemapColumn(col.canonical_key, (e.currentTarget as HTMLSelectElement).value)}
										aria-label="Pemetaan untuk {col.label}"
									>
										<option value="">— Tidak dipetakan —</option>
										{#each stagingBatch.available_columns as avail (avail.col_index)}
											<option value={avail.col_index}>
												[{avail.col_letter}] {avail.header_text}
											</option>
										{/each}
									</select>
								</td>
								<td class="mono-id" style="color: var(--muted); max-width: 24ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
									{sampleForMapping(stagingBatch, col.excel_col_index)}
								</td>
								<td>
									{#if col.match_mode === 'EXACT'}
										<span class="pill pos">Cocok 100%</span>
									{:else if col.match_mode === 'FUZZY'}
										<span class="pill warn">Fuzzy {col.confidence}%</span>
									{:else if col.match_mode === 'MANUAL'}
										<span class="pill">Manual</span>
									{:else if col.required}
										<span class="pill neg">Wajib dipetakan</span>
									{:else}
										<span class="pill">Kosong</span>
									{/if}
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{:else if activeStagingTab === 'rows'}
			<div class="table-wrap">
				<table class="data-table">
					<thead>
						<tr>
							<th class="num-col">No.</th>
							<th>No. Akta & Tanggal</th>
							<th>Jenis</th>
							<th>Penjual → Pembeli</th>
							<th>Jenis &amp; No. Hak</th>
							<th>Kecamatan Objek</th>
							<th class="num-col">Total NJOP</th>
							<th class="num-col">Nilai Pengalihan</th>
							<th class="num-col">Setoran NTPN</th>
							<th>Status Audit</th>
						</tr>
					</thead>
					<tbody>
						{#each previewRows.slice(0, 25) as row (row.row_no)}
							<tr>
								<td class="num-col">{row.row_no}</td>
								<td>
									<span class="mono-id">{row.no_akta}</span>
									<span class="cell-sub num">{formatDateID(row.tgl_akta)}</span>
								</td>
								<td>{row.jenis_transaksi}</td>
								<td>
									<span>{row.penjual_nama}</span>
									<span class="cell-sub">ke {row.pembeli_nama}</span>
								</td>
								<td class="mono-id" style="font-size: 12px;">{row.jenis_nomor_hak ?? '—'}</td>
								<td>{row.objek_kec ?? '—'}</td>
								<td class="num-col">{formatIDR(row.total_njop)}</td>
								<td class="num-col" style="font-weight: 500;">{formatIDR(row.nilai_pengalihan)}</td>
								<td class="num-col">
									{row.jumlah_setoran > 0 ? formatIDR(row.jumlah_setoran) : '—'}
									{#if row.ntpn}
										<span class="cell-sub mono-id">{row.ntpn}</span>
									{/if}
								</td>
								<td><span class={primaryRowFlag(row).cls}>{primaryRowFlag(row).label}</span></td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			{#if previewRows.length > 25}
				<div style="margin-top: 12px; font-size: 12px; color: var(--muted);">
					Menampilkan 25 dari {formatInt(previewRows.length)} baris akta yang siap disimpan.
				</div>
			{/if}
		{:else}
			{#if stagingBatch.issues.length === 0}
				<div class="empty-box">
					Tidak ditemukan error struktur maupun peringatan anomali pajak pada seluruh {formatInt(stagingBatch.total_rows)} baris akta.
				</div>
			{:else}
				<div class="table-wrap">
					<table class="data-table">
						<thead>
							<tr>
								<th>Tingkat</th>
								<th class="num-col">Baris Excel</th>
								<th>Kolom</th>
								<th>Keterangan validasi</th>
							</tr>
						</thead>
						<tbody>
							{#each stagingBatch.issues.slice(0, 60) as issue, idx (idx)}
								<tr>
									<td>
										{#if issue.severity === 'ERROR'}
											<span class="pill neg">Penghalang</span>
										{:else}
											<span class="pill warn">Catatan pajak</span>
										{/if}
									</td>
									<td class="num-col">{issue.excel_row}</td>
									<td class="mono-id">{issue.field}</td>
									<td>{issue.message}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{/if}
		{/if}

		<div class="panel-foot">
			<div style="font-size: 13px; color: var(--muted);">
				{#if stagingBatch.error_count > 0}
					Tombol simpan dinonaktifkan karena masih ada {stagingBatch.error_count} error wajib diperbaiki.
				{:else if stagingBatch.replaces_batch_id}
					Data lama untuk notaris & periode ini akan dihapus dan diganti dengan berkas ini.
				{:else}
					Data siap disimpan secara atomik ke basis data KPP Pratama Batulicin.
				{/if}
			</div>
			<div style="display: flex; gap: 8px;">
				<button type="button" class="btn" onclick={handleCancelStaging}>
					Batalkan
				</button>
				<button
					type="button"
					class="btn btn-primary"
					disabled={processing || (stagingBatch.error_count > 0 && !metadataDirty)}
					onclick={handleCommit}
				>
					{processing ? 'Menyimpan...' : stagingBatch.replaces_batch_id ? 'Ganti laporan periode ini' : 'Simpan & publikasikan laporan'}
				</button>
			</div>
		</div>
	</section>
{/if}

<!-- UPLOAD HISTORY -->
<section class="panel">
	<div class="panel-header">
		<h2>Riwayat unggahan laporan</h2>
		<span class="panel-meta">{formatInt(myUploads.length)} batch tercatat</span>
	</div>

	{#if myUploads.length === 0}
		<div class="empty-box">Belum ada berkas laporan PPAT yang diunggah pada akun ini.</div>
	{:else}
		<div class="table-wrap">
			<table class="data-table">
				<thead>
					<tr>
						<th>Waktu unggah</th>
						<th>PPAT / Notaris</th>
						<th>Periode</th>
						<th class="num-col">Jumlah akta</th>
						<th class="num-col">Nilai pengalihan</th>
						<th>Berkas & SHA-256</th>
						<th>Status</th>
					</tr>
				</thead>
				<tbody>
					{#each myUploads.slice(0, 15) as b (b.id)}
						<tr>
							<td class="num">{formatDateTimeID(b.uploaded_at)}</td>
							<td>
								<span style="font-weight: 500;">{b.nama_notaris}</span>
								<span class="cell-sub mono-id">{b.nik_notaris ? `NIK ${b.nik_notaris}` : 'Tanpa NIK'}</span>
							</td>
							<td>{monthLabel(b.period_month)} {b.period_year}</td>
							<td class="num-col">{formatInt(b.total_rows)}</td>
							<td class="num-col">{formatIDR(b.total_nilai_pengalihan)}</td>
							<td>
								{#if b.original_filename}
									<span style="display: block; max-width: 240px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title={b.original_filename}>
										{b.original_filename}
									</span>
								{:else}
									<span class="pill warn">PDF saja (belum ada Excel)</span>
								{/if}
								<span class="cell-sub" style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap;">
									{#if b.file_sha256}
										<span class="mono-id">{b.file_sha256.slice(0, 12)}…</span>
									{/if}
									{#if appService.isLiveApi}
										{#if b.letter_pdf_filename}
											<a href={appService.letterPdfUrl(b.id)} target="_blank" rel="noopener" class="pill pos" style="text-decoration: none;">
												PDF Surat ↗
											</a>
										{/if}
										<label class="btn-link" style="font-size: 12px; cursor: pointer;">
											{b.letter_pdf_filename ? 'Ganti PDF' : '+ PDF surat'}
											<input
												type="file"
												accept="application/pdf,.pdf"
												style="display: none;"
												onchange={async (e) => {
													const input = e.currentTarget as HTMLInputElement;
													const f = input.files?.[0];
													input.value = '';
													if (!f) return;
													try {
														await appService.uploadLetterPdf(b.id, f);
														appService.showToast(`PDF "${f.name}" berhasil dilampirkan.`);
													} catch (err) {
														feedbackError = err instanceof Error ? err.message : 'Gagal mengunggah PDF scan surat.';
													}
												}}
											/>
										</label>
									{/if}
								</span>
							</td>
							<td>
								{#if b.status === 'STAGING'}
									<div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
										<span class="pill warn">Staging</span>
										<button
											type="button"
											class="btn-link"
											disabled={processing}
											onclick={() => handleResumeHistoryStaging(b.id)}
										>
											Lanjutkan
										</button>
										<button
											type="button"
											class="btn-link"
											style="color: var(--negative);"
											disabled={processing}
											onclick={() => handleCancelHistoryStaging(b.id)}
										>
											Batalkan
										</button>
									</div>
								{:else}
									<span class="pill pos">Tersimpan</span>
								{/if}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</section>
