<script lang="ts">
	import SectionFilter from '$lib/components/SectionFilter.svelte';
	import type { SectionKey } from '$lib/types';
	import { readSections } from '$lib/dashboard';
	import { page } from '$app/state';
	import {
		createTable,
		getCoreRowModel,
		getPaginationRowModel,
		getSortedRowModel,
		type ColumnDef,
		type SortingState,
		type TableState,
		type Updater
	} from '@tanstack/table-core';
	import { appService } from '$lib/api/store.svelte';
	import { JENIS_TRANSAKSI_LABELS } from '$lib/excel-engine';
	import {
		availableYears,
		formatArea,
		formatCompactIDR,
		formatIDR,
		formatInt,
		formatPct,
		MONTH_NAMES_ID,
		monthLabel
	} from '$lib/format';
	import { onMount } from 'svelte';
	import type {
		DashboardFilter,
		JenisTransaksiCode,
		PPATTransaction,
		TransactionListResponse
	} from '$lib/types';

	const isPkd = $derived(appService.currentUser?.role === 'PKD');

	let filterYear = $state(Number(page.url.searchParams.get('year')) || new Date().getFullYear());
	const yearOptions = $derived(availableYears(appService.db.batches, filterYear));
	let filterMonth = $state<number | null>(
		page.url.searchParams.get('month') ? Number(page.url.searchParams.get('month')) : null
	);
	let filterSection = $state<SectionKey[]>(readSections(page.url.searchParams));
	let filterPpat = $state<number | null>(
		page.url.searchParams.get('ppat') ? Number(page.url.searchParams.get('ppat')) : null
	);
	let filterJenis = $state(page.url.searchParams.get('jenis') as JenisTransaksiCode | null);
	let filterKec = $state(page.url.searchParams.get('kec'));
	let filterAnomaly = $state<DashboardFilter['anomaly_type']>(
		(page.url.searchParams.get('anomaly') as DashboardFilter['anomaly_type']) || null
	);
	let searchQuery = $state('');
	let exportMsg = $state('');

	let selectedTx = $state<PPATTransaction | null>(null);

	$effect(() => {
		if (appService.globalSearch) {
			searchQuery = appService.globalSearch;
			appService.globalSearch = '';
		}
	});

	const activeFilter = $derived<DashboardFilter>({
		year: filterYear,
		month: filterMonth,
		section_ids: isPkd ? filterSection : undefined,
		ppat_id: filterPpat,
		jenis_transaksi_code: filterJenis,
		objek_kec: filterKec,
		anomaly_type: filterAnomaly,
		search: searchQuery
	});

	const scopedPpats = $derived(
		appService.currentUser
			? appService.getScopedPpats(isPkd ? filterSection : undefined)
			: []
	);

	const sort = page.url.searchParams.get('sort');
	let sorting = $state<SortingState>([
		{
			id: sort === 'nilai' ? 'nilai_pengalihan' : sort === 'setoran' ? 'jumlah_setoran' : 'tgl_akta',
			desc: true
		}
	]);
	let pageIndex = $state(0);
	let pageSize = $state(15);

	const emptyTxResponse: TransactionListResponse = {
		items: [],
		total: 0,
		page: 1,
		page_size: 15,
		sum_nilai_pengalihan: 0,
		sum_total_njop: 0,
		sum_setoran: 0
	};
	let liveTxResponse = $state<TransactionListResponse>(emptyTxResponse);
	let txFetchSeq = 0;

	onMount(() => {
		if (appService.isLiveApi && appService.currentUser) {
			appService.hydrateFromBackend();
		}
	});

	$effect(() => {
		// Reset to first page whenever filter changes
		void activeFilter;
		pageIndex = 0;
	});

	$effect(() => {
		if (!appService.isLiveApi || !appService.currentUser) return;
		const f = {
			...activeFilter,
			section_ids: activeFilter.section_ids ? [...activeFilter.section_ids] : undefined
		};
		const rawSortId = sorting[0]?.id ?? 'tgl_akta';
		const sortBy = (
			[
				'tgl_akta',
				'nilai_pengalihan',
				'total_njop',
				'jumlah_setoran',
				'no_akta',
				'ppat_nama',
				'status'
			].includes(rawSortId)
				? rawSortId
				: 'tgl_akta'
		) as
			| 'tgl_akta'
			| 'nilai_pengalihan'
			| 'total_njop'
			| 'jumlah_setoran'
			| 'no_akta'
			| 'ppat_nama'
			| 'status';
		const sortDir = sorting[0]?.desc === false ? 'asc' : 'desc';
		const pg = pageIndex + 1;
		const sz = pageSize;
		const seq = ++txFetchSeq;

		appService
			.fetchTransactions(f, { page: pg, pageSize: sz, sortBy, sortDir })
			.then((res) => {
				if (seq !== txFetchSeq) return;
				liveTxResponse = res;
			})
			.catch(() => null);
	});

	// In live mode, rows are paginated & sorted in SQL; in mock mode, full scoped dataset is sorted by TanStack Table
	const allMatchingRows = $derived<TransactionListResponse>(
		!appService.currentUser
			? emptyTxResponse
			: appService.isLiveApi
				? liveTxResponse
				: appService.queryTransactions(activeFilter, {
						page: 1,
						pageSize: 50_000,
						sortBy: 'tgl_akta',
						sortDir: 'desc'
					})
	);

	const columns: ColumnDef<PPATTransaction>[] = [
		{ id: 'tgl_akta', accessorKey: 'tgl_akta', header: 'Tgl & No. Akta' },
		{ id: 'ppat_nama', accessorKey: 'ppat_nama', header: 'PPAT Pelapor' },
		{ id: 'jenis_transaksi', accessorKey: 'jenis_transaksi', header: 'Jenis' },
		{ id: 'pihak', accessorFn: (r) => r.penjual_nama, header: 'Penjual → Pembeli' },
		{ id: 'objek_kec', accessorKey: 'objek_kec', header: 'Objek & NOP' },
		{ id: 'total_njop', accessorKey: 'total_njop', header: 'Total NJOP' },
		{ id: 'nilai_pengalihan', accessorKey: 'nilai_pengalihan', header: 'Nilai Pengalihan' },
		{ id: 'jumlah_setoran', accessorKey: 'jumlah_setoran', header: 'Setoran NTPN' },
		{ id: 'status', accessorFn: (r) => (r.has_anomaly ? 1 : 0), header: 'Audit' }
	];

	function resolveUpdater<T>(updater: Updater<T>, current: T): T {
		return typeof updater === 'function' ? (updater as (old: T) => T)(current) : updater;
	}

	const tableView = $derived.by(() => {
		const isServerPaged = appService.isLiveApi;
		const serverPageCount = Math.max(1, Math.ceil(allMatchingRows.total / pageSize));
		const state: Partial<TableState> = {
			sorting,
			pagination: { pageIndex, pageSize }
		};

		const table = createTable<PPATTransaction>({
			data: allMatchingRows.items,
			columns,
			state: state as TableState,
			manualPagination: isServerPaged,
			manualSorting: isServerPaged,
			pageCount: isServerPaged ? serverPageCount : undefined,
			onStateChange: () => {},
			renderFallbackValue: '—',
			onSortingChange: (u) => {
				sorting = resolveUpdater(u, sorting);
			},
			onPaginationChange: (u) => {
				const next = resolveUpdater(u, { pageIndex, pageSize });
				pageIndex = next.pageIndex;
				pageSize = next.pageSize;
			},
			getCoreRowModel: getCoreRowModel(),
			...(isServerPaged
				? {}
				: {
						getSortedRowModel: getSortedRowModel(),
						getPaginationRowModel: getPaginationRowModel()
					})
		});

		table.setOptions((prev) => ({
			...prev,
			manualPagination: isServerPaged,
			manualSorting: isServerPaged,
			pageCount: isServerPaged ? serverPageCount : undefined,
			state: {
				...prev.state,
				sorting,
				pagination: { pageIndex, pageSize }
			}
		}));

		return {
			rows: table.getRowModel().rows.map((r) => r.original),
			pageCount: isServerPaged ? serverPageCount : table.getPageCount()
		};
	});

	function toggleSort(colId: string) {
		const cur = sorting[0];
		if (cur?.id === colId) {
			sorting = [{ id: colId, desc: !cur.desc }];
		} else {
			sorting = [{ id: colId, desc: true }];
		}
	}

	function sortIndicator(colId: string): string {
		if (sorting[0]?.id !== colId) return '';
		return sorting[0].desc ? '↓' : '↑';
	}

	async function handleExport(fmt: 'xlsx' | 'csv') {
		try {
			const count = await appService.exportScopedTransactions(activeFilter, fmt);
			exportMsg = `Download selesai: ${formatInt(count)} baris transaksi (.${fmt}).`;
			setTimeout(() => (exportMsg = ''), 4000);
		} catch (err) {
			exportMsg = '';
			void err;
		}
	}

	function statusPill(r: PPATTransaction): { label: string; cls: string } {
		if (r.flag_below_njop) return { label: 'Di bawah NJOP', cls: 'pill neg' };
		if (r.flag_missing_ntpn) return { label: 'Tanpa NTPN', cls: 'pill neg' };
		if (r.flag_tax_rate_mismatch) return { label: 'Tarif ≠ 2,5%', cls: 'pill warn' };
		if (r.flag_out_of_period) return { label: 'Luar periode', cls: 'pill warn' };
		return { label: 'Sesuai', cls: 'pill pos' };
	}
</script>

<svelte:head>
	<title>Daftar Transaksi Akta PPAT — SIPPAT 734</title>
</svelte:head>

<div class="title-row">
	<div>
		<h1>Daftar transaksi akta PPAT</h1>
		<p class="title-sub">
			{#if isPkd}
				Transaksi seluruh seksi, termasuk PPAT yang belum ditugaskan.
			{:else}
				Transaksi PPAT di bawah naungan {appService.currentUser?.section_name}.
			{/if}
		</p>
	</div>
	<div class="title-actions">
		<button type="button" class="btn" onclick={() => handleExport('csv')} disabled={allMatchingRows.total === 0}>
			Unduh CSV ({formatInt(allMatchingRows.total)})
		</button>
		<button
			type="button"
			class="btn btn-primary"
			onclick={() => handleExport('xlsx')}
			disabled={allMatchingRows.total === 0}
		>
			<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/></svg>
				Ekspor Excel
		</button>
	</div>
</div>

{#if exportMsg}
	<div
		role="status"
		style="padding: 10px 14px; border-radius: var(--radius-card); background: var(--pill-positive-bg); color: var(--pill-positive-ink); margin-bottom: var(--gap); font-size: 13px;"
	>
		{exportMsg}
	</div>
{/if}

<div class="scope-bar">
	<input
		type="search"
		class="control-input"
		style="width: min(280px, 100%);"
		placeholder="Cari NOP, NTPN, No. Akta, Nama..."
		bind:value={searchQuery}
		aria-label="Filter teks transaksi"
	/>

	<select class="control-select num" bind:value={filterYear} aria-label="Tahun">
		{#each yearOptions as yr (yr)}
			<option value={yr}>{yr}</option>
		{/each}
	</select>

	<select
		class="control-select"
		value={filterMonth ?? ''}
		onchange={(e) => {
			const v = (e.currentTarget as HTMLSelectElement).value;
			filterMonth = v === '' ? null : Number(v);
		}}
		aria-label="Bulan"
	>
		<option value="">Semua bulan</option>
		{#each MONTH_NAMES_ID as mName, idx (mName)}
			<option value={idx + 1}>{mName}</option>
		{/each}
	</select>

	{#if isPkd}
		<SectionFilter selected={filterSection} onchange={(ids) => { filterSection = ids; filterPpat = null; }} />
	{/if}

	<select
		class="control-select"
		value={filterPpat ?? ''}
		onchange={(e) => {
			const v = (e.currentTarget as HTMLSelectElement).value;
			filterPpat = v === '' ? null : Number(v);
		}}
		aria-label="Filter PPAT"
	>
		<option value="">Semua PPAT ({scopedPpats.length})</option>
		{#each scopedPpats as p (p.id)}
			<option value={p.id}>{p.nama_notaris}</option>
		{/each}
	</select>

	<select
		class="control-select"
		value={filterJenis ?? ''}
		onchange={(e) => {
			const v = (e.currentTarget as HTMLSelectElement).value;
			filterJenis = v === '' ? null : (v as JenisTransaksiCode);
		}}
		aria-label="Filter Jenis Transaksi"
	>
		<option value="">Semua jenis</option>
		{#each Object.entries(JENIS_TRANSAKSI_LABELS) as [code, label] (code)}
			<option value={code}>{label}</option>
		{/each}
	</select>

	<select
		class="control-select"
		value={filterAnomaly ?? ''}
		onchange={(e) => {
			const v = (e.currentTarget as HTMLSelectElement).value;
			filterAnomaly = v === '' ? null : (v as DashboardFilter['anomaly_type']);
		}}
		aria-label="Filter Status Audit"
	>
		<option value="">Semua status audit</option>
		<option value="ALL_ANOMALY">Semua beranomali</option>
		<option value="BELOW_NJOP">Nilai &lt; NJOP</option>
		<option value="MISSING_NTPN">Tanpa NTPN</option>
		<option value="TAX_MISMATCH">Tarif PPh ≠ 2,5%</option>
		<option value="OUT_OF_PERIOD">Tanggal luar periode</option>
		<option value="CLEAN">Sesuai (tanpa anomali)</option>
	</select>

	{#if filterKec}
		<button type="button" class="btn" onclick={() => (filterKec = null)}>{filterKec} ×</button>
	{/if}
	{#if filterKec || searchQuery || filterMonth || filterSection.length || filterPpat || filterJenis || filterAnomaly}
		<button
			type="button"
			class="btn-link"
			onclick={() => {
				searchQuery = '';
				appService.globalSearch = '';
				filterMonth = null;
				filterSection = [];
				filterPpat = null;
				filterJenis = null;
				filterKec = null;
				filterAnomaly = null;
			}}
		>
			Reset
		</button>
	{/if}
</div>

<!-- RECONCILIATION TOTALS BAR -->
<div class="kpi-strip">
	<div class="kpi-cell">
		<div class="kpi-label">Akta terpilih</div>
		<div class="kpi-value lead num">{formatInt(allMatchingRows.total)}</div>
		<div class="kpi-sub">Data laporan final</div>
	</div>
	<div class="kpi-cell">
		<div class="kpi-label">Nilai pengalihan</div>
		<div class="kpi-value num">{formatCompactIDR(allMatchingRows.sum_nilai_pengalihan)}</div>
		<div class="kpi-sub num">{formatIDR(allMatchingRows.sum_nilai_pengalihan)}</div>
	</div>
	<div class="kpi-cell">
		<div class="kpi-label">Total NJOP</div>
		<div class="kpi-value num">{formatCompactIDR(allMatchingRows.sum_total_njop)}</div>
		<div class="kpi-sub num">{formatIDR(allMatchingRows.sum_total_njop)}</div>
	</div>
	<div class="kpi-cell">
		<div class="kpi-label">Setoran NTPN</div>
		<div class="kpi-value num">{formatCompactIDR(allMatchingRows.sum_setoran)}</div>
		<div class="kpi-sub num">{formatIDR(allMatchingRows.sum_setoran)}</div>
	</div>
</div>

<section class="panel">
	{#if allMatchingRows.total === 0}
		<div class="empty-box">Tidak ditemukan transaksi akta yang cocok dengan kriteria pencarian.</div>
	{:else}
		<div class="table-wrap">
			<table class="data-table">
				<thead>
					<tr>
						<th>
							<button type="button" class="sort-btn" onclick={() => toggleSort('tgl_akta')}>
								<span>Tgl & No. Akta {sortIndicator('tgl_akta')}</span>
							</button>
						</th>
						<th>
							<button type="button" class="sort-btn" onclick={() => toggleSort('ppat_nama')}>
								<span>PPAT Pelapor {sortIndicator('ppat_nama')}</span>
							</button>
						</th>
						<th>Jenis</th>
						<th>Penjual → Pembeli</th>
						<th>Kecamatan & NOP</th>
						<th class="num-col">
							<button type="button" class="sort-btn" onclick={() => toggleSort('total_njop')}>
								<span>Total NJOP {sortIndicator('total_njop')}</span>
							</button>
						</th>
						<th class="num-col">
							<button type="button" class="sort-btn" onclick={() => toggleSort('nilai_pengalihan')}>
								<span>Nilai Pengalihan {sortIndicator('nilai_pengalihan')}</span>
							</button>
						</th>
						<th class="num-col">
							<button type="button" class="sort-btn" onclick={() => toggleSort('jumlah_setoran')}>
								<span>Setoran NTPN {sortIndicator('jumlah_setoran')}</span>
							</button>
						</th>
						<th>Status Audit</th>
						<th></th>
					</tr>
				</thead>
				<tbody>
					{#each tableView.rows as row (row.id)}
						<tr aria-selected={selectedTx?.id === row.id}>
							<td>
								<span class="num" style="font-weight: 500;">{row.tgl_akta}</span>
								<span class="cell-sub mono-id">{row.no_akta}</span>
							</td>
							<td>
								<span>{row.ppat_nama}</span>
								<span class="cell-sub">
									{monthLabel(row.period_month, true)} {row.period_year}
									{#if isPkd}
										· {row.section_name ?? 'Belum ditugaskan'}
									{/if}
								</span>
							</td>
							<td>{row.jenis_transaksi}</td>
							<td>
								<span>{row.penjual_nama}</span>
								<span class="cell-sub">→ {row.pembeli_nama}</span>
							</td>
							<td>
								<span>{row.objek_kec ?? '—'}</span>
								<span class="cell-sub mono-id">{row.nop ?? '—'}</span>
							</td>
							<td class="num-col">{formatIDR(row.total_njop)}</td>
							<td class="num-col" style="font-weight: 500;">{formatIDR(row.nilai_pengalihan)}</td>
							<td class="num-col">
								{row.jumlah_setoran > 0 ? formatIDR(row.jumlah_setoran) : '—'}
								{#if row.ntpn}
									<span class="cell-sub mono-id">{row.ntpn}</span>
								{/if}
							</td>
							<td><span class={statusPill(row).cls}>{statusPill(row).label}</span></td>
							<td style="text-align: right;">
								<button type="button" class="btn-link" onclick={() => (selectedTx = row)}>
									Rincian
								</button>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>

		<!-- TANSTACK PAGINATION FOOTER -->
		<div class="panel-foot">
			<span class="panel-meta num">
				Menampilkan {formatInt(pageIndex * pageSize + 1)}–{formatInt(
					Math.min((pageIndex + 1) * pageSize, allMatchingRows.total)
				)} dari {formatInt(allMatchingRows.total)} akta
			</span>
			<div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
				<select
					class="control-select num"
					value={pageSize}
					onchange={(e) => {
						pageSize = Number((e.currentTarget as HTMLSelectElement).value);
						pageIndex = 0;
					}}
					aria-label="Baris per halaman"
				>
					<option value={15}>15 baris</option>
					<option value={30}>30 baris</option>
					<option value={50}>50 baris</option>
				</select>
				<button
					type="button"
					class="btn"
					disabled={pageIndex === 0}
					onclick={() => (pageIndex = Math.max(0, pageIndex - 1))}
				>
					Sebelumnya
				</button>
				<span class="stamp num">Hal. {pageIndex + 1}/{Math.max(1, tableView.pageCount)}</span>
				<button
					type="button"
					class="btn"
					disabled={pageIndex + 1 >= tableView.pageCount}
					onclick={() => (pageIndex = pageIndex + 1)}
				>
					Berikutnya
				</button>
			</div>
		</div>
	{/if}
</section>

<!-- FULL 27-FIELD DEED DETAIL DRAWER -->
{#if selectedTx}
	<div
		class="drawer-backdrop"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget) selectedTx = null;
		}}
	>
		<aside class="drawer-sheet" aria-label="Rincian lengkap akta PPAT">
			<div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 20px;">
				<div>
					<h2 style="font-size: 18px; font-weight: 600;">Akta {selectedTx.no_akta}</h2>
					<div class="panel-meta">
						{selectedTx.ppat_nama} (<span class="mono-id">{selectedTx.ppat_nik}</span>) · Laporan {monthLabel(selectedTx.period_month)} {selectedTx.period_year}
					</div>
				</div>
				<button type="button" class="btn" onclick={() => (selectedTx = null)}>Tutup</button>
			</div>

			<div style="display: grid; gap: 16px; font-size: 13px;">
				<div class="panel" style="background: var(--raised); padding: 14px;">
					<div style="font-weight: 600; margin-bottom: 8px;">Rekonsiliasi Nilai & Pajak</div>
					<div style="display: grid; gap: 6px;">
						<div style="display: flex; justify-content: space-between;">
							<span style="color: var(--muted);">Jenis Transaksi (8)</span>
							<span style="font-weight: 500;">{selectedTx.jenis_transaksi}</span>
						</div>
						<div style="display: flex; justify-content: space-between;">
							<span style="color: var(--muted);">Tanggal Akta (7)</span>
							<span class="num">{selectedTx.tgl_akta}</span>
						</div>
						<div style="display: flex; justify-content: space-between;">
							<span style="color: var(--muted);">NJOP Tanah + Bangunan (25–26)</span>
							<span class="num">{formatIDR(selectedTx.njop_tanah)} + {formatIDR(selectedTx.njop_bangunan)}</span>
						</div>
						<div style="display: flex; justify-content: space-between;">
							<span style="color: var(--muted);">Total NJOP</span>
							<span class="num" style="font-weight: 500;">{formatIDR(selectedTx.total_njop)}</span>
						</div>
						<div style="display: flex; justify-content: space-between;">
							<span style="color: var(--muted);">Nilai Pengalihan (27)</span>
							<span class="num" style="font-weight: 600;">{formatIDR(selectedTx.nilai_pengalihan)}</span>
						</div>
						<div style="display: flex; justify-content: space-between;">
							<span style="color: var(--muted);">NTPN & Tgl Setor (28–29)</span>
							<span class="mono-id">{selectedTx.ntpn ?? '—'} ({selectedTx.tgl_penyetoran ?? '—'})</span>
						</div>
						<div style="display: flex; justify-content: space-between;">
							<span style="color: var(--muted);">Jumlah Setoran (30)</span>
							<span class="num" style="font-weight: 500;">
								{selectedTx.jumlah_setoran > 0 ? formatIDR(selectedTx.jumlah_setoran) : '—'}
								{#if selectedTx.tax_ratio_pct !== null}
									({formatPct(selectedTx.tax_ratio_pct)})
								{/if}
							</span>
						</div>
					</div>
				</div>

				<div style="border-top: 1px solid var(--rule); padding-top: 12px;">
					<div style="font-weight: 600; margin-bottom: 6px;">Pihak Mengalihkan / Penjual (9–13)</div>
					<div><strong>{selectedTx.penjual_nama}</strong> · NPWP/NIK <span class="mono-id">{selectedTx.penjual_npwp_nik ?? '—'}</span></div>
					<div style="color: var(--muted);">{selectedTx.penjual_alamat ?? '—'}, Desa/Kel {selectedTx.penjual_desa_kel ?? '—'}, Kec. {selectedTx.penjual_kec ?? '—'}</div>
				</div>

				<div style="border-top: 1px solid var(--rule); padding-top: 12px;">
					<div style="font-weight: 600; margin-bottom: 6px;">Pihak Menerima / Pembeli (14–18)</div>
					<div><strong>{selectedTx.pembeli_nama}</strong> · NPWP/NIK <span class="mono-id">{selectedTx.pembeli_npwp_nik ?? '—'}</span></div>
					<div style="color: var(--muted);">{selectedTx.pembeli_alamat ?? '—'}, Desa/Kel {selectedTx.pembeli_desa_kel ?? '—'}, Kec. {selectedTx.pembeli_kec ?? '—'}</div>
				</div>

				<div style="border-top: 1px solid var(--rule); padding-top: 12px;">
					<div style="font-weight: 600; margin-bottom: 6px;">Objek Tanah dan/atau Bangunan (19–24, 31)</div>
					<div>NOP: <span class="mono-id">{selectedTx.nop ?? '—'}</span></div>
					<div>Luas Tanah: <span class="num">{formatArea(selectedTx.luas_tanah_m2)}</span> · Luas Bangunan: <span class="num">{formatArea(selectedTx.luas_bangunan_m2)}</span></div>
					<div style="color: var(--muted);">{selectedTx.objek_alamat ?? '—'}, {selectedTx.objek_desa_kel ?? '—'}, Kec. {selectedTx.objek_kec ?? '—'}</div>
					{#if selectedTx.keterangan}
						<div style="margin-top: 6px;">Keterangan (31): {selectedTx.keterangan}</div>
					{/if}
				</div>
			</div>
		</aside>
	</div>
{/if}
