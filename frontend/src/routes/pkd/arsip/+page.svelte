<script lang="ts">
	import SectionFilter from '$lib/components/SectionFilter.svelte';
	import PeriodRangePicker from '$lib/components/PeriodRangePicker.svelte';
	import type { SectionKey } from '$lib/types';
	import { readSections, detailUrl } from '$lib/dashboard';
	import { page } from '$app/state';
	import { appService } from '$lib/api/store.svelte';
	import { formatBytes, formatDateTimeID, formatIDR, formatInt, MONTH_NAMES_ID, MONTH_SHORT_ID, monthLabel } from '$lib/format';
	import type { ReportBatch } from '$lib/types';

	let search = $state('');
	let sectionFilter = $state<SectionKey[]>(readSections(page.url.searchParams));
	let exportYear = $state(new Date().getFullYear());
	let exportMonths = $state<number[]>([]);
	let feedback = $state('');
	let errorMsg = $state('');

	let editingBatch = $state<ReportBatch | null>(null);
	let editPpatId = $state<number | ''>('');
	let editMonth = $state(1);
	let editYear = $state(new Date().getFullYear());
	let editManualCounts = $state<Record<string, number>>({});
	let editSaving = $state(false);
	let deleteTarget = $state<ReportBatch | null>(null);
	let uploadingBatchId = $state<number | null>(null);

	function hasExcel(b: ReportBatch): boolean {
		return b.has_excel !== false && Boolean(b.original_filename);
	}

	async function handleAttachExcel(b: ReportBatch, file: File) {
		errorMsg = '';
		feedback = '';
		uploadingBatchId = b.id;
		try {
			const updated = await appService.uploadBatchExcel(b.id, file);
			feedback = `Excel "${updated.original_filename}" berhasil ditambahkan ke batch #${b.id} (${formatInt(updated.total_rows)} akta dihasilkan).`;
			setTimeout(() => (feedback = ''), 5000);
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal mengunggah berkas Excel.';
		} finally {
			uploadingBatchId = null;
		}
	}

	async function handleAttachPdf(b: ReportBatch, file: File) {
		errorMsg = '';
		feedback = '';
		if (!file.name.toLowerCase().endsWith('.pdf')) {
			errorMsg = 'Lampiran scan surat wajib berformat PDF (.pdf).';
			return;
		}
		uploadingBatchId = b.id;
		try {
			const updated = await appService.uploadLetterPdf(b.id, file);
			feedback = `PDF surat "${updated.letter_pdf_filename}" berhasil ditambahkan ke batch #${b.id}.`;
			setTimeout(() => (feedback = ''), 4500);
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal mengunggah berkas PDF.';
		} finally {
			uploadingBatchId = null;
		}
	}

	const periodText = $derived.by(() => {
		if (!exportMonths.length || exportMonths.length === 12) return `YTD ${exportYear}`;
		if (exportMonths.length === 1) return `${monthLabel(exportMonths[0], true)} ${exportYear}`;
		const sm = [...exportMonths].sort((a, b) => a - b);
		return `${MONTH_SHORT_ID[sm[0] - 1]}–${MONTH_SHORT_ID[sm[sm.length - 1] - 1]} ${exportYear}`;
	});

	const batches = $derived(
		appService.currentUser
			? appService
					.listAllBatchesForPkd({
						sectionFilter,
						search
					})
					.filter(
						(b) =>
							b.period_year === exportYear &&
							(!exportMonths.length || exportMonths.includes(b.period_month))
					)
			: []
	);

	async function handleRawDownload(b: ReportBatch) {
		try {
			await appService.downloadRawSoftCopy(b.id);
			feedback = `Download selesai: "${b.original_filename}" (SHA-256 ${b.file_sha256.slice(0, 12)}…).`;
			setTimeout(() => (feedback = ''), 4500);
		} catch (err) {
			feedback = '';
			void err;
		}
	}

	function openEditBatch(b: ReportBatch) {
		errorMsg = '';
		editingBatch = b;
		editPpatId = b.ppat_id ?? '';
		editMonth = b.period_month;
		editYear = b.period_year;
		const baseCounts: Record<string, number> = { APHT: 0, PENJUALAN: 0, HIBAH: 0, WARIS: 0 };
		for (const [k, v] of Object.entries(b.manual_jenis_counts ?? {})) {
			baseCounts[k] = Number(v) || 0;
		}
		editManualCounts = baseCounts;
	}

	async function handleDeleteBatchPdf(b: ReportBatch) {
		errorMsg = '';
		try {
			await appService.deleteLetterPdf(b.id);
			if (editingBatch?.id === b.id) {
				editingBatch = { ...editingBatch, letter_pdf_filename: null };
			}
			feedback = `Lampiran PDF pada batch #${b.id} berhasil dihapus.`;
			setTimeout(() => (feedback = ''), 4000);
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal menghapus lampiran PDF.';
		}
	}

	async function handleSaveBatchEdit(e: SubmitEvent) {
		e.preventDefault();
		if (!editingBatch) return;
		editSaving = true;
		errorMsg = '';
		try {
			const cleanCounts: Record<string, number> = {};
			if (!hasExcel(editingBatch)) {
				for (const [k, v] of Object.entries(editManualCounts)) {
					const n = Math.floor(Number(v));
					if (n > 0) cleanCounts[k] = n;
				}
			}
			await appService.updateBatch(editingBatch.id, {
				ppat_id: editPpatId ? Number(editPpatId) : undefined,
				period_year: Number(editYear),
				period_month: Number(editMonth),
				...(!hasExcel(editingBatch) ? { manual_jenis_counts: cleanCounts } : {})
			});
			feedback = `Batch #${editingBatch.id} berhasil diperbarui.`;
			editingBatch = null;
			setTimeout(() => (feedback = ''), 4000);
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal memperbarui batch.';
		} finally {
			editSaving = false;
		}
	}

	async function handleConfirmDeleteBatch() {
		if (!deleteTarget) return;
		errorMsg = '';
		try {
			const id = deleteTarget.id;
			await appService.deleteBatch(id);
			feedback = `Batch #${id} berhasil dihapus permanen beserta seluruh transaksi terkait.`;
			deleteTarget = null;
			setTimeout(() => (feedback = ''), 4500);
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal menghapus batch.';
		}
	}

	async function copyHash(hash: string) {
		if (navigator.clipboard) {
			await navigator.clipboard.writeText(hash).catch(() => null);
			feedback = `Checksum SHA-256 (${hash.slice(0, 16)}…) disalin ke papan klip.`;
			setTimeout(() => (feedback = ''), 3000);
		}
	}
</script>

<svelte:head>
	<title>Arsip laporan PPAT — SIPPAT 734</title>
</svelte:head>

<div class="title-row">
	<div>
		<h1>Arsip laporan PPAT</h1>
		<p class="title-sub">Kelola berkas Excel asli, lampiran PDF scan surat, edit metadata, dan hapus laporan kiriman Pelayanan.</p>
	</div>
	<div class="title-actions">
		<PeriodRangePicker
			year={exportYear}
			months={exportMonths}
			align="right"
			onchange={({ year, months }) => {
				exportYear = year;
				exportMonths = months;
			}}
		/>
		<a
			href={detailUrl({
				year: exportYear,
				month: exportMonths.length === 1 ? exportMonths[0] : null,
				months: exportMonths.length ? exportMonths : undefined,
				section_ids: sectionFilter
			})}
			class="btn"
		>
			Filter transaksi
		</a>
		<button
			type="button"
			class="btn btn-primary"
			onclick={async () => {
				try {
					const n = await appService.exportScopedTransactions(
						{
							year: exportYear,
							month: exportMonths.length === 1 ? exportMonths[0] : null,
							months: exportMonths.length ? exportMonths : undefined,
							section_ids: sectionFilter
						},
						'xlsx'
					);
					feedback = `Download selesai: ${formatInt(n)} baris transaksi ${periodText} (.xlsx).`;
					setTimeout(() => (feedback = ''), 4500);
				} catch (err) {
					feedback = '';
					void err;
				}
			}}
		>
			Ekspor Excel ({periodText})
		</button>
	</div>
</div>

{#if feedback}
	<div
		role="status"
		style="padding: 10px 14px; border-radius: var(--radius-card); background: var(--pill-positive-bg); color: var(--pill-positive-ink); margin-bottom: var(--gap); font-size: 13px;"
	>
		{feedback}
	</div>
{/if}

{#if errorMsg}
	<div
		role="alert"
		style="padding: 10px 14px; border-radius: var(--radius-card); background: var(--pill-negative-bg); color: var(--pill-negative-ink); margin-bottom: var(--gap); font-size: 13px;"
	>
		{errorMsg}
	</div>
{/if}

<div class="scope-bar">
	<input
		type="search"
		class="control-input"
		style="width: min(320px, 100%);"
		placeholder="Cari nama PPAT, NIK, nama berkas, SHA-256..."
		bind:value={search}
		aria-label="Cari arsip batch"
	/>

	<SectionFilter selected={sectionFilter} onchange={(ids) => { sectionFilter = ids; }} />

	<span class="scope-spacer"></span>
	<span class="stamp num">{formatInt(batches.length)} berkas tersimpan</span>
</div>

<section class="panel">
	{#if batches.length === 0}
		<div class="empty-box">Tidak ditemukan arsip berkas Excel sesuai kriteria filter.</div>
	{:else}
		<div class="table-wrap">
			<table class="data-table">
				<thead>
					<tr>
						<th>ID &amp; Waktu Unggah</th>
						<th>PPAT &amp; Seksi Naungan</th>
						<th>Periode</th>
						<th>Berkas Asli &amp; PDF Surat</th>
						<th class="num-col">Akta</th>
						<th class="num-col">Nilai Pengalihan</th>
						<th>Status</th>
						<th style="text-align: right;">Tindakan PKD</th>
					</tr>
				</thead>
				<tbody>
					{#each batches as b (b.id)}
						<tr>
							<td>
								<span class="mono-id" style="font-weight: 500;">#{b.id}</span>
								<span class="cell-sub num">{formatDateTimeID(b.uploaded_at)}</span>
							</td>
							<td>
								<span style="font-weight: 500;">{b.nama_notaris}</span>
								<span class="cell-sub">
									<span class="mono-id">{b.nik_notaris}</span> · {b.assigned_section_name ?? 'Belum ditugaskan'}
								</span>
							</td>
							<td>
								<span>{monthLabel(b.period_month)} {b.period_year}</span>
							</td>
							<td>
								{#if hasExcel(b)}
									<span style="display: block; max-width: 175px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title="{b.original_filename} ({formatBytes(b.file_size_bytes)})">
										{b.original_filename} ({formatBytes(b.file_size_bytes)})
									</span>
								{:else}
									<span class="pill warn">PDF saja · belum ada Excel</span>
									{#if b.manual_jenis_counts && Object.keys(b.manual_jenis_counts).length > 0}
										<span class="cell-sub">
											{Object.entries(b.manual_jenis_counts)
												.map(([k, v]) => `${k}: ${v}`)
												.join(' · ')}
										</span>
									{/if}
								{/if}
								<span class="cell-sub" style="display: flex; flex-wrap: wrap; gap: 8px; align-items: center;">
									{#if b.file_sha256}
										<button
											type="button"
											class="btn-link mono-id"
											style="font-size: 12px; color: var(--muted);"
											onclick={() => copyHash(b.file_sha256)}
											title="Klik untuk salin SHA-256 penuh"
										>
											SHA: {b.file_sha256.slice(0, 10)}…
										</button>
									{/if}
									{#if b.letter_pdf_filename && appService.isLiveApi}
										<a
											href={appService.letterPdfUrl(b.id)}
											target="_blank"
											rel="noopener"
											class="pill pos"
											style="text-decoration: none;"
											title="Buka scan surat PDF: {b.letter_pdf_filename}"
										>
											PDF Surat ↗
										</a>
									{/if}
								</span>
							</td>
							<td class="num-col">{formatInt(b.total_rows)}</td>
							<td class="num-col">{hasExcel(b) ? formatIDR(b.total_nilai_pengalihan) : '—'}</td>
							<td>
								<span class={hasExcel(b) ? 'pill pos' : 'pill warn'}>
									{hasExcel(b) ? 'Tersimpan' : 'PDF saja'}
								</span>
							</td>
							<td style="text-align: right; white-space: nowrap;">
								<div style="display: inline-flex; gap: 4px; align-items: center;">
									{#if hasExcel(b)}
										<button
											type="button"
											class="btn"
											style="width: 36px; height: 32px; padding: 0; justify-content: center; background: #ecfdf3; border-color: #b7ebd0; color: #15803d;"
											onclick={() => handleRawDownload(b)}
											title="Unduh Excel asli ({b.original_filename})"
											aria-label="Unduh Excel asli {b.original_filename}"
										>
											<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
												<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" fill="#ecfdf3" stroke="#15803d" stroke-width="1.6" stroke-linejoin="round" />
												<path d="M14 2v6h6" fill="none" stroke="#15803d" stroke-width="1.6" stroke-linejoin="round" />
												<rect x="5" y="13" width="14" height="6.5" rx="1.2" fill="#15803d" />
												<text x="12" y="18.2" text-anchor="middle" fill="#ffffff" font-size="5.6" font-weight="700" font-family="sans-serif">XLS</text>
											</svg>
										</button>
									{:else if appService.isLiveApi}
										<label
											class="btn"
											style="height: 32px; padding: 0 8px; font-size: 11px; font-weight: 600; cursor: pointer; background: #f0fdf4; border-style: dashed; border-color: #16a34a; color: #15803d;"
											title="Unggah Excel untuk menghasilkan transaksi laporan ini"
										>
											{uploadingBatchId === b.id ? 'Proses…' : '+ XLS'}
											<input
												type="file"
												accept=".xlsx,.xlsm"
												style="display: none;"
												disabled={uploadingBatchId === b.id}
												onchange={(e) => {
													const input = e.currentTarget as HTMLInputElement;
													const f = input.files?.[0];
													if (f) handleAttachExcel(b, f);
													input.value = '';
												}}
											/>
										</label>
									{/if}
									{#if appService.isLiveApi}
										{#if b.letter_pdf_filename}
											<a
												href={appService.letterPdfUrl(b.id)}
												target="_blank"
												rel="noopener"
												class="btn"
												style="width: 36px; height: 32px; padding: 0; justify-content: center; background: #fef2f2; border-color: #f9c6c6; color: #b91c1c;"
												title="Unduh / buka PDF surat ({b.letter_pdf_filename})"
												aria-label="Unduh PDF surat {b.letter_pdf_filename}"
											>
												<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
													<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" fill="#fef2f2" stroke="#b91c1c" stroke-width="1.6" stroke-linejoin="round" />
													<path d="M14 2v6h6" fill="none" stroke="#b91c1c" stroke-width="1.6" stroke-linejoin="round" />
													<rect x="5" y="13" width="14" height="6.5" rx="1.2" fill="#b91c1c" />
													<text x="12" y="18.2" text-anchor="middle" fill="#ffffff" font-size="5.6" font-weight="700" font-family="sans-serif">PDF</text>
												</svg>
											</a>
										{:else}
											<label
												class="btn"
												style="height: 32px; padding: 0 8px; font-size: 11px; font-weight: 600; cursor: pointer; background: #fef2f2; border-style: dashed; border-color: #dc2626; color: #b91c1c;"
												title="Unggah PDF scan surat untuk arsip ini"
											>
												{uploadingBatchId === b.id ? 'Proses…' : '+ PDF'}
												<input
													type="file"
													accept="application/pdf,.pdf"
													style="display: none;"
													disabled={uploadingBatchId === b.id}
													onchange={(e) => {
														const input = e.currentTarget as HTMLInputElement;
														const f = input.files?.[0];
														if (f) handleAttachPdf(b, f);
														input.value = '';
													}}
												/>
											</label>
										{/if}
										<button type="button" class="btn" style="height: 32px; padding: 0 10px; font-size: 12px;" onclick={() => openEditBatch(b)}>
											Edit
										</button>
										<button type="button" class="btn btn-danger" style="height: 32px; padding: 0 10px; font-size: 12px;" onclick={() => (deleteTarget = b)}>
											Hapus
										</button>
									{/if}
								</div>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</section>

{#if editingBatch}
	<div
		class="modal-backdrop"
		role="dialog"
		aria-modal="true"
		aria-label="Edit batch laporan"
		tabindex="-1"
		onclick={(e) => { if (e.target === e.currentTarget) editingBatch = null; }}
		onkeydown={(e) => { if (e.key === 'Escape') editingBatch = null; }}
	>
		<form class="modal-dialog" style="width: min(460px, 100%);" onsubmit={handleSaveBatchEdit}>
			<div class="panel-header">
				<h2 style="font-size: 18px;">Edit batch #{editingBatch.id}</h2>
				<button type="button" class="btn" onclick={() => (editingBatch = null)}>Tutup</button>
			</div>
			<div style="display: grid; gap: 12px;">
				<div class="form-field">
					<label for="eb-ppat">PPAT / Notaris</label>
					<select id="eb-ppat" class="control-select" style="width: 100%; height: 40px;" bind:value={editPpatId}>
						{#each appService.db.ppats as p (p.id)}
							<option value={p.id}>{p.nama_notaris} ({p.nik_notaris})</option>
						{/each}
					</select>
				</div>
				<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
					<div class="form-field">
						<label for="eb-month">Bulan Laporan</label>
						<select id="eb-month" class="control-select" style="width: 100%; height: 40px;" bind:value={editMonth}>
							{#each MONTH_NAMES_ID as mName, i (mName)}
								<option value={i + 1}>{mName}</option>
							{/each}
						</select>
					</div>
					<div class="form-field">
						<label for="eb-year">Tahun Laporan</label>
						<input id="eb-year" class="form-input num" type="number" min="2000" max="2100" required bind:value={editYear} />
					</div>
				</div>
				{#if !hasExcel(editingBatch)}
					<div style="padding-top: 8px; border-top: 1px solid var(--rule);">
						<div style="font-size: 12px; font-weight: 600; color: var(--muted); margin-bottom: 8px;">
							Jumlah akta manual (batch PDF saja)
						</div>
						<div style="display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px;">
							{#each Object.keys(editManualCounts) as code (code)}
								<div class="form-field">
									<label for="eb-mc-{code}">{code}</label>
									<input id="eb-mc-{code}" class="form-input num" type="number" min="0" step="1" bind:value={editManualCounts[code]} />
								</div>
							{/each}
						</div>
					</div>
				{/if}
				{#if editingBatch.letter_pdf_filename && appService.isLiveApi}
					<div style="padding: 10px 12px; border-radius: var(--radius-control); background: var(--raised); display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;">
						<span style="font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 220px;" title={editingBatch.letter_pdf_filename}>
							PDF: <strong>{editingBatch.letter_pdf_filename}</strong>
						</span>
						<div style="display: flex; gap: 6px; align-items: center;">
							<label class="btn" style="height: 28px; padding: 0 8px; font-size: 11px; cursor: pointer;">
								Ganti PDF
								<input
									type="file"
									accept="application/pdf,.pdf"
									style="display: none;"
									onchange={(e) => {
										const input = e.currentTarget as HTMLInputElement;
										const f = input.files?.[0];
										if (f && editingBatch) {
											handleAttachPdf(editingBatch, f).then(() => {
												if (editingBatch) editingBatch = { ...editingBatch, letter_pdf_filename: f.name };
											});
										}
										input.value = '';
									}}
								/>
							</label>
							<button
								type="button"
								class="btn btn-danger"
								style="height: 28px; padding: 0 8px; font-size: 11px;"
								onclick={() => editingBatch && handleDeleteBatchPdf(editingBatch)}
							>
								Hapus PDF
							</button>
						</div>
					</div>
				{/if}
			</div>
			<div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px;">
				<button type="button" class="btn" onclick={() => (editingBatch = null)}>Batal</button>
				<button type="submit" class="btn btn-primary" disabled={editSaving}>
					{editSaving ? 'Menyimpan…' : 'Simpan perubahan'}
				</button>
			</div>
		</form>
	</div>
{/if}

{#if deleteTarget}
	<div
		class="modal-backdrop"
		role="dialog"
		aria-modal="true"
		aria-label="Konfirmasi hapus batch"
		tabindex="-1"
		onclick={(e) => { if (e.target === e.currentTarget) deleteTarget = null; }}
		onkeydown={(e) => { if (e.key === 'Escape') deleteTarget = null; }}
	>
		<div class="modal-dialog" style="width: min(440px, 100%);">
			<h2 style="font-size: 18px; margin-bottom: 8px;">Hapus batch #{deleteTarget.id}?</h2>
			<p style="font-size: 14px; color: var(--muted); margin-bottom: 16px;">
				Laporan <strong>{deleteTarget.nama_notaris}</strong> ({monthLabel(deleteTarget.period_month)} {deleteTarget.period_year}, {formatInt(deleteTarget.total_rows)} akta) serta file Excel/PDF akan dihapus permanen.
			</p>
			<div style="display: flex; justify-content: flex-end; gap: 8px;">
				<button type="button" class="btn" onclick={() => (deleteTarget = null)}>Batal</button>
				<button type="button" class="btn btn-danger" onclick={handleConfirmDeleteBatch}>Ya, hapus permanen</button>
			</div>
		</div>
	</div>
{/if}
