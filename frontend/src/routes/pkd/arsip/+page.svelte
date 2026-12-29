<script lang="ts">
	import SectionFilter from '$lib/components/SectionFilter.svelte';
	import PeriodRangePicker from '$lib/components/PeriodRangePicker.svelte';
	import type { SectionKey } from '$lib/types';
	import { readSections, detailUrl } from '$lib/dashboard';
	import { page } from '$app/state';
	import { appService } from '$lib/api/store.svelte';
	import { formatBytes, formatDateTimeID, formatIDR, formatInt, MONTH_SHORT_ID, monthLabel } from '$lib/format';
	import type { ReportBatch } from '$lib/types';

	let search = $state('');
	let sectionFilter = $state<SectionKey[]>(readSections(page.url.searchParams));
	let exportYear = $state(new Date().getFullYear());
	let exportMonths = $state<number[]>([]);
	let feedback = $state('');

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
		<p class="title-sub">Unduh berkas Excel asli dan periksa checksum SHA-256.</p>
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
						<th>ID & Waktu Unggah</th>
						<th>PPAT & Seksi Naungan</th>
						<th>Periode</th>
						<th>Berkas Asli & SHA-256</th>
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
								<span style="display: block; max-width: 240px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title="{b.original_filename} ({formatBytes(b.file_size_bytes)})">
									{b.original_filename} ({formatBytes(b.file_size_bytes)})
								</span>
								<span class="cell-sub">
									<button
										type="button"
										class="btn-link mono-id"
										style="font-size: 12px; color: var(--muted);"
										onclick={() => copyHash(b.file_sha256)}
										title="Klik untuk salin SHA-256 penuh"
									>
										SHA-256: {b.file_sha256.slice(0, 14)}… (salin)
									</button>
								</span>
							</td>
							<td class="num-col">{formatInt(b.total_rows)}</td>
							<td class="num-col">{formatIDR(b.total_nilai_pengalihan)}</td>
							<td>
								<span class="pill pos">Tersimpan</span>
							</td>
							<td style="text-align: right; white-space: nowrap;">
								<button type="button" class="btn" onclick={() => handleRawDownload(b)}>
									Unduh Excel asli
								</button>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</section>
