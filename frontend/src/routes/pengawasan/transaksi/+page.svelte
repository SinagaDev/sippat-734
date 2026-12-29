<script lang="ts">
	import SectionFilter from '$lib/components/SectionFilter.svelte';
	import MultiSelect from '$lib/components/MultiSelect.svelte';
	import type {
		AnomalyFilterType,
		DashboardFilter,
		JenisTransaksiCode,
		MultiSelectOption,
		PPATTransaction,
		SectionKey,
		TransactionListResponse
	} from '$lib/types';
	import { readIntList, readSections, readStrList } from '$lib/dashboard';
	import { goto } from '$app/navigation';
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

	type GroupByKey = 'none' | 'ppat' | 'month' | 'kec' | 'jenis' | 'status' | 'section';
	type OptionalColKey = 'jenis' | 'pihak' | 'kec' | 'njop' | 'setoran' | 'status';

	const ANOMALY_OPTIONS: MultiSelectOption<AnomalyFilterType>[] = [
		{ value: 'ALL_ANOMALY', label: 'Semua beranomali' },
		{ value: 'BELOW_NJOP', label: 'Nilai < NJOP' },
		{ value: 'MISSING_NTPN', label: 'Tanpa NTPN' },
		{ value: 'TAX_MISMATCH', label: 'Tarif PPh ≠ 2,5%' },
		{ value: 'OUT_OF_PERIOD', label: 'Luar periode' },
		{ value: 'CLEAN', label: 'Sesuai (tanpa anomali)' }
	];
	const ANOMALY_LABEL_MAP = new Map(ANOMALY_OPTIONS.map((o) => [o.value, o.label]));

	const MONTH_OPTIONS: MultiSelectOption<number>[] = MONTH_NAMES_ID.map((m, i) => ({
		value: i + 1,
		label: m
	}));

	const JENIS_OPTIONS: MultiSelectOption<JenisTransaksiCode>[] = Object.entries(
		JENIS_TRANSAKSI_LABELS
	).map(([code, label]) => ({ value: code as JenisTransaksiCode, label }));

	const OPTIONAL_COLS: { key: OptionalColKey; label: string }[] = [
		{ key: 'jenis', label: 'Jenis' },
		{ key: 'pihak', label: 'Penjual → Pembeli' },
		{ key: 'kec', label: 'Kecamatan & NOP' },
		{ key: 'njop', label: 'Total NJOP' },
		{ key: 'setoran', label: 'Setoran NTPN' },
		{ key: 'status', label: 'Status Audit' }
	];

	const isPkd = $derived(appService.currentUser?.role === 'PKD');

	let filterYear = $state(Number(page.url.searchParams.get('year')) || new Date().getFullYear());
	const yearOptions = $derived(availableYears(appService.db.batches, filterYear));
	let filterMonths = $state<number[]>(readIntList(page.url.searchParams, 'months', 'month'));
	let filterSection = $state<SectionKey[]>(readSections(page.url.searchParams));
	let filterPpats = $state<number[]>(readIntList(page.url.searchParams, 'ppats', 'ppat'));
	let filterJenisList = $state<JenisTransaksiCode[]>(
		readStrList<JenisTransaksiCode>(page.url.searchParams, 'jenis')
	);
	let filterKecs = $state<string[]>(readStrList(page.url.searchParams, 'kec'));
	let filterAnomalies = $state<AnomalyFilterType[]>(
		readStrList<AnomalyFilterType>(page.url.searchParams, 'anomaly')
	);
	let dateFrom = $state(page.url.searchParams.get('date_from') ?? '');
	let dateTo = $state(page.url.searchParams.get('date_to') ?? '');
	let minNilaiText = $state(page.url.searchParams.get('min_nilai') ?? '');
	let maxNilaiText = $state(page.url.searchParams.get('max_nilai') ?? '');
	let searchQuery = $state(page.url.searchParams.get('q') ?? '');

	let showAdvancedFilters = $state(
		Boolean(
			page.url.searchParams.get('date_from') ||
				page.url.searchParams.get('date_to') ||
				page.url.searchParams.get('min_nilai') ||
				page.url.searchParams.get('max_nilai')
		)
	);
	let groupBy = $state<GroupByKey>(
		(['ppat', 'month', 'kec', 'jenis', 'status', 'section'].includes(
			page.url.searchParams.get('group') ?? ''
		)
			? page.url.searchParams.get('group')
			: 'none') as GroupByKey
	);
	let collapsedGroups = $state<Set<string>>(new Set());
	let compactMode = $state(false);
	let hiddenCols = $state<Set<OptionalColKey>>(new Set());

	let selectedTxIds = $state<Set<number>>(new Set());
	let selectedTx = $state<PPATTransaction | null>(null);
	let exportMsg = $state('');
	let kecList = $state<string[]>([]);

	const minNilai = $derived(
		minNilaiText.trim() !== '' && Number.isFinite(Number(minNilaiText)) ? Number(minNilaiText) : null
	);
	const maxNilai = $derived(
		maxNilaiText.trim() !== '' && Number.isFinite(Number(maxNilaiText)) ? Number(maxNilaiText) : null
	);

	onMount(() => {
		if (typeof localStorage !== 'undefined') {
			compactMode = localStorage.getItem('sippat734_tx_compact') === '1';
		}
		if (appService.isLiveApi && appService.currentUser) {
			appService.hydrateFromBackend();
		}
	});

	function toggleCompact() {
		compactMode = !compactMode;
		if (typeof localStorage !== 'undefined') {
			localStorage.setItem('sippat734_tx_compact', compactMode ? '1' : '0');
		}
	}

	function toggleColumn(key: OptionalColKey) {
		const next = new Set(hiddenCols);
		if (next.has(key)) next.delete(key);
		else next.add(key);
		hiddenCols = next;
	}

	const colVisible = (key: OptionalColKey) => !hiddenCols.has(key);
	const visibleColCount = $derived(4 + OPTIONAL_COLS.filter((c) => !hiddenCols.has(c.key)).length);

	$effect(() => {
		if (appService.globalSearch) {
			searchQuery = appService.globalSearch;
			appService.globalSearch = '';
		}
	});

	const activeFilter = $derived<DashboardFilter>({
		year: filterYear,
		month: filterMonths.length === 1 ? filterMonths[0] : null,
		months: filterMonths.length ? filterMonths : undefined,
		section_ids: isPkd ? filterSection : undefined,
		ppat_ids: filterPpats.length ? filterPpats : undefined,
		jenis_codes: filterJenisList.length ? filterJenisList : undefined,
		objek_kecs: filterKecs.length ? filterKecs : undefined,
		anomaly_types: filterAnomalies.length ? filterAnomalies : undefined,
		date_from: dateFrom || null,
		date_to: dateTo || null,
		min_nilai: minNilai,
		max_nilai: maxNilai,
		search: searchQuery
	});

	// Sync filter state to URL query params (for bookmark / share / reload)
	let urlSyncInitialized = false;
	$effect(() => {
		const params = new URLSearchParams({ year: String(filterYear) });
		if (filterMonths.length) params.set('months', filterMonths.join(','));
		if (isPkd && filterSection.length) params.set('section', filterSection.join(','));
		if (filterPpats.length) params.set('ppats', filterPpats.join(','));
		if (filterJenisList.length) params.set('jenis', filterJenisList.join(','));
		if (filterKecs.length) params.set('kec', filterKecs.join(','));
		if (filterAnomalies.length) params.set('anomaly', filterAnomalies.join(','));
		if (dateFrom) params.set('date_from', dateFrom);
		if (dateTo) params.set('date_to', dateTo);
		if (minNilai !== null) params.set('min_nilai', String(minNilai));
		if (maxNilai !== null) params.set('max_nilai', String(maxNilai));
		if (searchQuery.trim()) params.set('q', searchQuery.trim());
		if (groupBy !== 'none') params.set('group', groupBy);

		if (!urlSyncInitialized) {
			urlSyncInitialized = true;
			return;
		}
		const target = `${page.url.pathname}?${params.toString()}`;
		if (target !== `${page.url.pathname}${page.url.search}`) {
			goto(target, { replaceState: true, noScroll: true, keepFocus: true });
		}
	});

	const scopedPpats = $derived(
		appService.currentUser ? appService.getScopedPpats(isPkd ? filterSection : undefined) : []
	);
	const ppatOptions = $derived<MultiSelectOption<number>[]>(
		scopedPpats.map((p) => ({ value: p.id, label: p.nama_notaris, sublabel: p.nik_notaris }))
	);

	// Load distinct kecamatan options
	$effect(() => {
		if (!appService.currentUser) return;
		if (!appService.isLiveApi) {
			kecList = appService.getBreakdowns({
				year: filterYear,
				month: null,
				section_ids: isPkd ? filterSection : undefined
			}).distinctKecamatan;
			return;
		}
		appService
			.fetchBreakdowns({
				year: filterYear,
				month: null,
				section_ids: isPkd ? [...filterSection] : undefined
			})
			.then((res) => {
				kecList = res.distinctKecamatan;
			})
			.catch(() => null);
	});
	const kecOptions = $derived<MultiSelectOption<string>[]>(
		kecList.map((k) => ({ value: k, label: k }))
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

	$effect(() => {
		void activeFilter;
		void groupBy;
		pageIndex = 0;
		collapsedGroups = new Set();
	});

	$effect(() => {
		if (!appService.isLiveApi || !appService.currentUser) return;
		const f: DashboardFilter = {
			...activeFilter,
			section_ids: activeFilter.section_ids ? [...activeFilter.section_ids] : undefined,
			months: activeFilter.months ? [...activeFilter.months] : undefined,
			ppat_ids: activeFilter.ppat_ids ? [...activeFilter.ppat_ids] : undefined,
			jenis_codes: activeFilter.jenis_codes ? [...activeFilter.jenis_codes] : undefined,
			objek_kecs: activeFilter.objek_kecs ? [...activeFilter.objek_kecs] : undefined,
			anomaly_types: activeFilter.anomaly_types ? [...activeFilter.anomaly_types] : undefined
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
		const isGrouped = groupBy !== 'none';
		const pg = isGrouped ? 1 : pageIndex + 1;
		const sz = isGrouped ? 5000 : pageSize;
		const seq = ++txFetchSeq;

		appService
			.fetchTransactions(f, { page: pg, pageSize: sz, sortBy, sortDir })
			.then((res) => {
				if (seq !== txFetchSeq) return;
				liveTxResponse = res;
			})
			.catch(() => null);
	});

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
		const isGrouped = groupBy !== 'none';
		const isServerPaged = appService.isLiveApi && !isGrouped;
		const serverPageCount = Math.max(1, Math.ceil(allMatchingRows.total / pageSize));
		const state: Partial<TableState> = {
			sorting,
			pagination: { pageIndex, pageSize: isGrouped ? 50_000 : pageSize }
		};

		const table = createTable<PPATTransaction>({
			data: allMatchingRows.items,
			columns,
			state: state as TableState,
			manualPagination: isServerPaged || isGrouped,
			manualSorting: appService.isLiveApi,
			pageCount: isServerPaged ? serverPageCount : 1,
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
			...(appService.isLiveApi
				? {}
				: {
						getSortedRowModel: getSortedRowModel(),
						...(isGrouped ? {} : { getPaginationRowModel: getPaginationRowModel() })
					})
		});

		table.setOptions((prev) => ({
			...prev,
			manualPagination: isServerPaged || isGrouped,
			manualSorting: appService.isLiveApi,
			pageCount: isServerPaged ? serverPageCount : 1,
			state: {
				...prev.state,
				sorting,
				pagination: { pageIndex, pageSize: isGrouped ? 50_000 : pageSize }
			}
		}));

		return {
			rows: table.getRowModel().rows.map((r) => r.original),
			pageCount: isServerPaged ? serverPageCount : isGrouped ? 1 : table.getPageCount()
		};
	});

	interface TxGroup {
		key: string;
		label: string;
		rows: PPATTransaction[];
		sumNjop: number;
		sumNilai: number;
		sumSetoran: number;
		anomalyCount: number;
	}

	function groupMetaForRow(r: PPATTransaction): { key: string; label: string } {
		if (groupBy === 'ppat') return { key: String(r.ppat_id), label: r.ppat_nama };
		if (groupBy === 'month') {
			return {
				key: `${r.period_year}-${String(r.period_month).padStart(2, '0')}`,
				label: `${monthLabel(r.period_month)} ${r.period_year}`
			};
		}
		if (groupBy === 'kec') {
			const k = r.objek_kec?.trim() || 'Tidak disebutkan';
			return { key: k, label: k };
		}
		if (groupBy === 'jenis') return { key: r.jenis_transaksi_code, label: r.jenis_transaksi };
		if (groupBy === 'section') {
			return {
				key: String(r.section_id ?? 'UNASSIGNED'),
				label: r.section_name ?? 'PPAT tanpa seksi'
			};
		}
		const s = statusPill(r).label;
		return { key: s, label: s };
	}

	const groupedRows = $derived.by((): TxGroup[] => {
		if (groupBy === 'none') return [];
		const map = new Map<string, TxGroup>();
		for (const r of tableView.rows) {
			const { key, label } = groupMetaForRow(r);
			const g = map.get(key) ?? {
				key,
				label,
				rows: [],
				sumNjop: 0,
				sumNilai: 0,
				sumSetoran: 0,
				anomalyCount: 0
			};
			g.rows.push(r);
			g.sumNjop += r.total_njop;
			g.sumNilai += r.nilai_pengalihan;
			g.sumSetoran += r.jumlah_setoran;
			if (r.has_anomaly) g.anomalyCount += 1;
			map.set(key, g);
		}
		const list = Array.from(map.values());
		if (groupBy === 'month') list.sort((a, b) => b.key.localeCompare(a.key));
		else list.sort((a, b) => b.sumNilai - a.sumNilai);
		return list;
	});

	// Flat list of currently displayed rows for drawer Prev/Next & select-all
	const navigableRows = $derived(
		groupBy === 'none'
			? tableView.rows
			: groupedRows.flatMap((g) => (collapsedGroups.has(g.key) ? [] : g.rows))
	);

	const selectedTxIndex = $derived(
		selectedTx ? navigableRows.findIndex((r) => r.id === selectedTx?.id) : -1
	);

	function stepDrawer(delta: -1 | 1) {
		const idx = selectedTxIndex + delta;
		if (idx >= 0 && idx < navigableRows.length) {
			selectedTx = navigableRows[idx];
		}
	}

	function toggleGroup(key: string) {
		const next = new Set(collapsedGroups);
		if (next.has(key)) next.delete(key);
		else next.add(key);
		collapsedGroups = next;
	}

	function toggleSelectRow(id: number, checked: boolean) {
		const next = new Set(selectedTxIds);
		if (checked) next.add(id);
		else next.delete(id);
		selectedTxIds = next;
	}

	const allVisibleSelected = $derived(
		navigableRows.length > 0 && navigableRows.every((r) => selectedTxIds.has(r.id))
	);

	function toggleSelectAllVisible(checked: boolean) {
		const next = new Set(selectedTxIds);
		for (const r of navigableRows) {
			if (checked) next.add(r.id);
			else next.delete(r.id);
		}
		selectedTxIds = next;
	}

	function toggleSelectGroup(g: TxGroup, checked: boolean) {
		const next = new Set(selectedTxIds);
		for (const r of g.rows) {
			if (checked) next.add(r.id);
			else next.delete(r.id);
		}
		selectedTxIds = next;
	}

	const selectedSummary = $derived.by(() => {
		if (!selectedTxIds.size) return { count: 0, nilai: 0, njop: 0, setoran: 0 };
		let nilai = 0;
		let njop = 0;
		let setoran = 0;
		let count = 0;
		for (const r of allMatchingRows.items) {
			if (selectedTxIds.has(r.id)) {
				count += 1;
				nilai += r.nilai_pengalihan;
				njop += r.total_njop;
				setoran += r.jumlah_setoran;
			}
		}
		return { count: selectedTxIds.size, matchedInView: count, nilai, njop, setoran };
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

	async function handleExport(fmt: 'xlsx' | 'csv', onlySelected = false) {
		try {
			const filterToExport: DashboardFilter = onlySelected
				? { ...activeFilter, tx_ids: Array.from(selectedTxIds) }
				: activeFilter;
			const count = await appService.exportScopedTransactions(filterToExport, fmt);
			exportMsg = `Download selesai: ${formatInt(count)} baris transaksi (.${fmt}).`;
			setTimeout(() => (exportMsg = ''), 4000);
		} catch {
			exportMsg = '';
		}
	}

	function statusPill(r: PPATTransaction): { label: string; cls: string } {
		if (r.flag_below_njop) return { label: 'Di bawah NJOP', cls: 'pill neg' };
		if (r.flag_missing_ntpn) return { label: 'Tanpa NTPN', cls: 'pill neg' };
		if (r.flag_tax_rate_mismatch) return { label: 'Tarif ≠ 2,5%', cls: 'pill warn' };
		if (r.flag_out_of_period) return { label: 'Luar periode', cls: 'pill warn' };
		return { label: 'Sesuai', cls: 'pill pos' };
	}

	const hasAnyFilter = $derived(
		Boolean(
			searchQuery.trim() ||
				filterMonths.length ||
				filterSection.length ||
				filterPpats.length ||
				filterJenisList.length ||
				filterKecs.length ||
				filterAnomalies.length ||
				dateFrom ||
				dateTo ||
				minNilai !== null ||
				maxNilai !== null
		)
	);

	function resetAllFilters() {
		searchQuery = '';
		appService.globalSearch = '';
		filterMonths = [];
		filterSection = [];
		filterPpats = [];
		filterJenisList = [];
		filterKecs = [];
		filterAnomalies = [];
		dateFrom = '';
		dateTo = '';
		minNilaiText = '';
		maxNilaiText = '';
		selectedTxIds = new Set();
	}

	interface FilterChip {
		id: string;
		label: string;
		remove: () => void;
	}

	const activeChips = $derived.by((): FilterChip[] => {
		const chips: FilterChip[] = [];
		for (const m of filterMonths) {
			chips.push({
				id: `m-${m}`,
				label: `Bulan: ${monthLabel(m, true)}`,
				remove: () => (filterMonths = filterMonths.filter((x) => x !== m))
			});
		}
		for (const pid of filterPpats) {
			const name = scopedPpats.find((p) => p.id === pid)?.nama_notaris ?? `PPAT #${pid}`;
			chips.push({
				id: `p-${pid}`,
				label: name,
				remove: () => (filterPpats = filterPpats.filter((x) => x !== pid))
			});
		}
		for (const j of filterJenisList) {
			chips.push({
				id: `j-${j}`,
				label: JENIS_TRANSAKSI_LABELS[j] ?? j,
				remove: () => (filterJenisList = filterJenisList.filter((x) => x !== j))
			});
		}
		for (const k of filterKecs) {
			chips.push({
				id: `k-${k}`,
				label: `Kec. ${k}`,
				remove: () => (filterKecs = filterKecs.filter((x) => x !== k))
			});
		}
		for (const a of filterAnomalies) {
			chips.push({
				id: `a-${a}`,
				label: ANOMALY_LABEL_MAP.get(a) ?? a,
				remove: () => (filterAnomalies = filterAnomalies.filter((x) => x !== a))
			});
		}
		if (dateFrom || dateTo) {
			chips.push({
				id: 'date',
				label: `Tgl: ${dateFrom || '…'} s.d. ${dateTo || '…'}`,
				remove: () => {
					dateFrom = '';
					dateTo = '';
				}
			});
		}
		if (minNilai !== null || maxNilai !== null) {
			chips.push({
				id: 'nilai',
				label: `Nilai: ${minNilai !== null ? formatCompactIDR(minNilai) : '0'} – ${maxNilai !== null ? formatCompactIDR(maxNilai) : '∞'}`,
				remove: () => {
					minNilaiText = '';
					maxNilaiText = '';
				}
			});
		}
		return chips;
	});
</script>

<svelte:head>
	<title>Daftar Transaksi Akta PPAT — SIPPAT 734</title>
</svelte:head>

<svelte:window
	onkeydown={(e) => {
		if (!selectedTx) return;
		if (e.key === 'Escape') selectedTx = null;
		else if (e.key === 'ArrowLeft') stepDrawer(-1);
		else if (e.key === 'ArrowRight') stepDrawer(1);
	}}
/>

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
		style="width: min(240px, 100%);"
		placeholder="Cari NOP, NTPN, No. Akta, Nama..."
		bind:value={searchQuery}
		aria-label="Filter teks transaksi"
	/>

	<select class="control-select num" bind:value={filterYear} aria-label="Tahun">
		{#each yearOptions as yr (yr)}
			<option value={yr}>{yr}</option>
		{/each}
	</select>

	<MultiSelect
		options={MONTH_OPTIONS}
		selected={filterMonths}
		placeholder="Semua bulan"
		searchable={false}
		onchange={(vals) => (filterMonths = vals)}
	/>

	{#if isPkd}
		<SectionFilter selected={filterSection} onchange={(ids) => { filterSection = ids; filterPpats = []; }} />
	{/if}

	<MultiSelect
		options={ppatOptions}
		selected={filterPpats}
		placeholder="Semua PPAT ({scopedPpats.length})"
		searchPlaceholder="Cari nama / NIK PPAT..."
		onchange={(vals) => (filterPpats = vals)}
	/>

	<MultiSelect
		options={JENIS_OPTIONS}
		selected={filterJenisList}
		placeholder="Semua jenis"
		onchange={(vals) => (filterJenisList = vals)}
	/>

	<MultiSelect
		options={kecOptions}
		selected={filterKecs}
		placeholder="Semua kecamatan"
		searchPlaceholder="Cari kecamatan..."
		onchange={(vals) => (filterKecs = vals)}
	/>

	<MultiSelect
		options={ANOMALY_OPTIONS}
		selected={filterAnomalies}
		placeholder="Semua status audit"
		searchable={false}
		onchange={(vals) => (filterAnomalies = vals)}
	/>

	<button
		type="button"
		class="btn"
		aria-expanded={showAdvancedFilters}
		onclick={() => (showAdvancedFilters = !showAdvancedFilters)}
	>
		Rentang {dateFrom || dateTo || minNilai !== null || maxNilai !== null ? '•' : ''}
	</button>

	{#if hasAnyFilter}
		<button type="button" class="btn-link" onclick={resetAllFilters}>
			Reset
		</button>
	{/if}
</div>

{#if showAdvancedFilters}
	<div class="panel range-panel">
		<label class="range-field">
			<span>Tanggal akta dari</span>
			<input type="date" class="control-input num" bind:value={dateFrom} />
		</label>
		<label class="range-field">
			<span>sampai</span>
			<input type="date" class="control-input num" bind:value={dateTo} />
		</label>
		<label class="range-field">
			<span>Nilai pengalihan min (Rp)</span>
			<input type="number" min="0" step="1000000" class="control-input num" placeholder="0" bind:value={minNilaiText} />
		</label>
		<label class="range-field">
			<span>maks (Rp)</span>
			<input type="number" min="0" step="1000000" class="control-input num" placeholder="Tanpa batas" bind:value={maxNilaiText} />
		</label>
	</div>
{/if}

{#if activeChips.length > 0}
	<div class="filter-chips" aria-label="Filter aktif">
		{#each activeChips as chip (chip.id)}
			<button type="button" class="filter-chip" onclick={chip.remove} title="Hapus filter">
				<span>{chip.label}</span>
				<span aria-hidden="true">×</span>
			</button>
		{/each}
	</div>
{/if}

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
	<!-- TABLE TOOLBAR: GROUPING, COLUMNS, DENSITY -->
	<div class="table-toolbar">
		<div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
			<label for="group-by-select" class="panel-meta" style="font-weight: 500;">Kelompokkan:</label>
			<select id="group-by-select" class="control-select" bind:value={groupBy} style="height: 34px;">
				<option value="none">Tanpa pengelompokan</option>
				<option value="ppat">Per PPAT</option>
				<option value="month">Per Bulan</option>
				<option value="kec">Per Kecamatan</option>
				<option value="jenis">Per Jenis Transaksi</option>
				<option value="status">Per Status Audit</option>
				{#if isPkd}
					<option value="section">Per Seksi Pengawasan</option>
				{/if}
			</select>
			{#if groupBy !== 'none' && groupedRows.length > 0}
				<button type="button" class="btn-link" onclick={() => (collapsedGroups = new Set())}>
					Buka semua
				</button>
				<button
					type="button"
					class="btn-link"
					onclick={() => (collapsedGroups = new Set(groupedRows.map((g) => g.key)))}
				>
					Tutup semua
				</button>
			{/if}
		</div>

		<div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
			<details class="col-menu">
				<summary class="btn" style="height: 34px;">Kolom</summary>
				<div class="col-menu-panel">
					{#each OPTIONAL_COLS as col (col.key)}
						<label>
							<input
								type="checkbox"
								checked={!hiddenCols.has(col.key)}
								onchange={() => toggleColumn(col.key)}
							/>
							<span>{col.label}</span>
						</label>
					{/each}
				</div>
			</details>
			<button
				type="button"
				class="btn"
				style="height: 34px;"
				aria-pressed={compactMode}
				onclick={toggleCompact}
				title="Ubah kerapatan baris tabel"
			>
				{compactMode ? 'Normal' : 'Padat'}
			</button>
		</div>
	</div>

	{#if allMatchingRows.total === 0}
		<div class="empty-box">Tidak ditemukan transaksi akta yang cocok dengan kriteria pencarian.</div>
	{:else}
		<div class="table-wrap" style="max-height: 70svh;">
			<table class={compactMode ? 'data-table compact' : 'data-table'}>
				<thead class="sticky">
					<tr>
						<th style="width: 36px;">
							<input
								type="checkbox"
								checked={allVisibleSelected}
								onchange={(e) => toggleSelectAllVisible(e.currentTarget.checked)}
								aria-label="Pilih semua baris tampil"
							/>
						</th>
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
						{#if colVisible('jenis')}<th>Jenis</th>{/if}
						{#if colVisible('pihak')}<th>Penjual → Pembeli</th>{/if}
						{#if colVisible('kec')}<th>Kecamatan & NOP</th>{/if}
						{#if colVisible('njop')}
							<th class="num-col">
								<button type="button" class="sort-btn" onclick={() => toggleSort('total_njop')}>
									<span>Total NJOP {sortIndicator('total_njop')}</span>
								</button>
							</th>
						{/if}
						<th class="num-col">
							<button type="button" class="sort-btn" onclick={() => toggleSort('nilai_pengalihan')}>
								<span>Nilai Pengalihan {sortIndicator('nilai_pengalihan')}</span>
							</button>
						</th>
						{#if colVisible('setoran')}
							<th class="num-col">
								<button type="button" class="sort-btn" onclick={() => toggleSort('jumlah_setoran')}>
									<span>Setoran NTPN {sortIndicator('jumlah_setoran')}</span>
								</button>
							</th>
						{/if}
						{#if colVisible('status')}<th>Status Audit</th>{/if}
						<th></th>
					</tr>
				</thead>
				<tbody>
					{#snippet txRow(row: PPATTransaction)}
						<tr aria-selected={selectedTx?.id === row.id || selectedTxIds.has(row.id)}>
							<td>
								<input
									type="checkbox"
									checked={selectedTxIds.has(row.id)}
									onchange={(e) => toggleSelectRow(row.id, e.currentTarget.checked)}
									aria-label="Pilih akta {row.no_akta}"
								/>
							</td>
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
							{#if colVisible('jenis')}<td>{row.jenis_transaksi}</td>{/if}
							{#if colVisible('pihak')}
								<td>
									<span>{row.penjual_nama}</span>
									<span class="cell-sub">→ {row.pembeli_nama}</span>
								</td>
							{/if}
							{#if colVisible('kec')}
								<td>
									<span>{row.objek_kec ?? '—'}</span>
									<span class="cell-sub mono-id">{row.nop ?? '—'}</span>
								</td>
							{/if}
							{#if colVisible('njop')}<td class="num-col">{formatIDR(row.total_njop)}</td>{/if}
							<td class="num-col" style="font-weight: 500;">{formatIDR(row.nilai_pengalihan)}</td>
							{#if colVisible('setoran')}
								<td class="num-col">
									{row.jumlah_setoran > 0 ? formatIDR(row.jumlah_setoran) : '—'}
									{#if row.ntpn}
										<span class="cell-sub mono-id">{row.ntpn}</span>
									{/if}
								</td>
							{/if}
							{#if colVisible('status')}
								<td><span class={statusPill(row).cls}>{statusPill(row).label}</span></td>
							{/if}
							<td style="text-align: right;">
								<button type="button" class="btn-link" onclick={() => (selectedTx = row)}>
									Rincian
								</button>
							</td>
						</tr>
					{/snippet}

					{#if groupBy === 'none'}
						{#each tableView.rows as row (row.id)}
							{@render txRow(row)}
						{/each}
					{:else}
						{#each groupedRows as g (g.key)}
							<tr class="group-row">
								<td>
									<input
										type="checkbox"
										checked={g.rows.length > 0 && g.rows.every((r) => selectedTxIds.has(r.id))}
										onchange={(e) => toggleSelectGroup(g, e.currentTarget.checked)}
										aria-label="Pilih semua akta di grup {g.label}"
									/>
								</td>
								<td colspan={visibleColCount}>
									<div class="group-bar">
										<button
											type="button"
											class="sort-btn"
											style="font-weight: 600; color: var(--text);"
											onclick={() => toggleGroup(g.key)}
											aria-expanded={!collapsedGroups.has(g.key)}
										>
											<span>{collapsedGroups.has(g.key) ? '▸' : '▾'}</span>
											<span>{g.label}</span>
											<span class="pill num">{formatInt(g.rows.length)} akta</span>
											{#if g.anomalyCount > 0}
												<span class="pill neg num">{formatInt(g.anomalyCount)} anomali</span>
											{/if}
										</button>
										<div class="num group-totals">
											<span>NJOP: <strong>{formatCompactIDR(g.sumNjop)}</strong></span>
											<span>Pengalihan: <strong>{formatCompactIDR(g.sumNilai)}</strong></span>
											<span>Setoran: <strong>{formatCompactIDR(g.sumSetoran)}</strong></span>
										</div>
									</div>
								</td>
							</tr>
							{#if !collapsedGroups.has(g.key)}
								{#each g.rows as row (row.id)}
									{@render txRow(row)}
								{/each}
							{/if}
						{/each}
					{/if}
				</tbody>
			</table>
		</div>

		{#if groupBy === 'none'}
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
						<option value={100}>100 baris</option>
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
		{:else}
			<div class="panel-foot">
				<span class="panel-meta num">
					{formatInt(groupedRows.length)} grup · {formatInt(tableView.rows.length)} dari {formatInt(allMatchingRows.total)} akta dimuat
				</span>
				{#if appService.isLiveApi && allMatchingRows.total > tableView.rows.length}
					<span class="panel-meta">Menampilkan 5.000 baris pertama — persempit filter jika perlu.</span>
				{/if}
			</div>
		{/if}
	{/if}
</section>

<!-- FLOATING MULTI-SELECT BULK ACTION BAR -->
{#if selectedTxIds.size > 0}
	<div class="bulk-bar" role="region" aria-label="Tindakan untuk baris terpilih">
		<div style="display: flex; align-items: center; gap: 16px; flex-wrap: wrap;">
			<strong>{formatInt(selectedSummary.count)} akta dipilih</strong>
			<span class="num" style="opacity: 0.9;">
				Nilai: {formatCompactIDR(selectedSummary.nilai)} · NJOP: {formatCompactIDR(selectedSummary.njop)} · Setoran: {formatCompactIDR(selectedSummary.setoran)}
			</span>
		</div>
		<div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
			<button type="button" class="btn" style="height: 32px; color: var(--text);" onclick={() => handleExport('csv', true)}>
				Ekspor CSV pilihan
			</button>
			<button
				type="button"
				class="btn"
				style="height: 32px; background: var(--gold); color: var(--navy); border-color: var(--gold); font-weight: 600;"
				onclick={() => handleExport('xlsx', true)}
			>
				Ekspor Excel pilihan
			</button>
			<button
				type="button"
				class="btn-link"
				style="color: #d6e5ff; margin-left: 4px;"
				onclick={() => (selectedTxIds = new Set())}
			>
				Bersihkan
			</button>
		</div>
	</div>
{/if}

<!-- FULL 27-FIELD DEED DETAIL DRAWER WITH PREV/NEXT -->
{#if selectedTx}
	<div
		class="drawer-backdrop"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget) selectedTx = null;
		}}
	>
		<aside class="drawer-sheet" aria-label="Rincian lengkap akta PPAT">
			<div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 14px;">
				<div>
					<h2 style="font-size: 18px; font-weight: 600;">Akta {selectedTx.no_akta}</h2>
					<div class="panel-meta">
						{selectedTx.ppat_nama} (<span class="mono-id">{selectedTx.ppat_nik}</span>) · Laporan {monthLabel(selectedTx.period_month)} {selectedTx.period_year}
					</div>
				</div>
				<button type="button" class="btn" onclick={() => (selectedTx = null)}>Tutup</button>
			</div>

			{#if selectedTxIndex !== -1 && navigableRows.length > 1}
				<div style="display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 10px; margin-bottom: 16px; border-radius: var(--radius-control); background: var(--raised); font-size: 12px;">
					<button
						type="button"
						class="btn"
						style="height: 30px;"
						disabled={selectedTxIndex <= 0}
						onclick={() => stepDrawer(-1)}
					>
						← Sebelumnya
					</button>
					<span class="num" style="color: var(--muted);">
						{selectedTxIndex + 1} / {navigableRows.length}
					</span>
					<button
						type="button"
						class="btn"
						style="height: 30px;"
						disabled={selectedTxIndex >= navigableRows.length - 1}
						onclick={() => stepDrawer(1)}
					>
						Berikutnya →
					</button>
				</div>
			{/if}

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

<style>
	.table-toolbar {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 10px;
		flex-wrap: wrap;
		margin-bottom: 12px;
	}
	.range-panel {
		flex-direction: row;
		flex-wrap: wrap;
		align-items: end;
		gap: 12px;
		padding: 12px 16px;
		margin-bottom: var(--gap);
	}
	.range-field {
		display: grid;
		gap: 4px;
		font-size: 12px;
		color: var(--muted);
		flex: 1 1 160px;
	}
	.group-bar {
		position: sticky;
		left: 0;
		display: flex;
		align-items: center;
		gap: 6px 16px;
		flex-wrap: wrap;
	}
	.group-totals {
		display: flex;
		gap: 14px;
		font-size: 12px;
		color: var(--muted);
		flex-wrap: wrap;
	}
	.group-totals strong { color: var(--text); }
	.col-menu { position: relative; }
	.col-menu summary { list-style: none; }
	.col-menu summary::-webkit-details-marker { display: none; }
	.col-menu-panel {
		position: absolute;
		right: 0;
		top: calc(100% + 6px);
		z-index: 25;
		min-width: 190px;
		padding: 6px;
		background: #fff;
		border: 1px solid var(--border);
		border-radius: 10px;
		box-shadow: 0 8px 24px rgba(16, 39, 72, 0.14);
		display: grid;
	}
	.col-menu-panel label {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 6px 8px;
		border-radius: 6px;
		font-size: 13px;
		cursor: pointer;
	}
	.col-menu-panel label:hover { background: var(--raised); }
</style>
