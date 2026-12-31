<script lang="ts">
	import { detailUrl } from '$lib/dashboard';
	import { goto } from '$app/navigation';
	import type { EChartsOption } from 'echarts';
	import { appService } from '$lib/api/store.svelte';
	import ComplianceMatrix from '$lib/components/ComplianceMatrix.svelte';
	import PeriodRangePicker from '$lib/components/PeriodRangePicker.svelte';
	import MultiSelect from '$lib/components/MultiSelect.svelte';
	import EChart from '$lib/components/EChart.svelte';
	import { JENIS_TRANSAKSI_LABELS } from '$lib/excel-engine';
	import {
		formatCompactIDR,
		formatDateID,
		formatDateTimeID,
		formatDelta,
		formatIDR,
		formatInt,
		formatPct,
		MONTH_NAMES_ID
	} from '$lib/format';
	import { onMount } from 'svelte';
	import type {
		ARRecord,
		BreakdownItem,
		DashboardFilter,
		DashboardSummary,
		JenisTransaksiCode,
		MonthlyTrendPoint,
		PPATTransaction,
		TransactionListResponse
	} from '$lib/types';

	const defaultYear = new Date().getFullYear();
	let selectedYear = $state(defaultYear);
	let selectedMonths = $state<number[]>([]);
	let selectedPpatId = $state<number | null>(null);
	let selectedArIds = $state<number[]>([]);
	let arList = $state<ARRecord[]>([]);
	let selectedJenis = $state<JenisTransaksiCode | null>(null);
	let selectedKecs = $state<string[]>([]);
	let selectedKels = $state<string[]>([]);
	let trendMetric = $state<'nilai' | 'setoran' | 'akta'>('nilai');
	let exportBanner = $state('');

	function capture() {
		return { selectedYear, selectedMonths, selectedJenis, selectedPpatId, selectedArIds, selectedKecs, selectedKels, trendMetric };
	}

	export const snapshot = {
		capture,
		restore(value: ReturnType<typeof capture>) {
			({ selectedYear, selectedMonths, selectedJenis, selectedPpatId, selectedArIds, selectedKecs, selectedKels, trendMetric } = value);
		}
	};

	const arOptions = $derived(
		arList.map((a) => ({
			value: a.id,
			label: a.nama,
			sublabel: a.nip || undefined
		}))
	);

	const selectedMonth = $derived(selectedMonths.length === 1 ? selectedMonths[0] : null);
	const filter = $derived<DashboardFilter>({
		year: selectedYear,
		month: selectedMonth,
		months: selectedMonths.length ? selectedMonths : undefined,
		ppat_id: selectedPpatId,
		ar_ids: selectedArIds.length ? selectedArIds : undefined,
		jenis_transaksi_code: selectedJenis,
		objek_kecs: selectedKecs.length ? selectedKecs : undefined,
		objek_desa_kels: selectedKels.length ? selectedKels : undefined
	});

	const scopedPpats = $derived(appService.currentUser ? appService.getScopedPpats() : []);
	let liveCompliance = $state<import('$lib/types').ComplianceRow[]>([]);
	const complianceRows = $derived(
		!appService.currentUser
			? []
			: appService.isLiveApi
				? liveCompliance
				: appService.getComplianceMatrix(selectedYear, undefined, selectedPpatId)
	);

	let liveSummary = $state<DashboardSummary | null>(null);
	let liveTrends = $state<MonthlyTrendPoint[]>([]);
	let liveBreakdowns = $state<{
		byJenis: BreakdownItem[];
		byKecamatan: BreakdownItem[];
		byPpat: BreakdownItem[];
		bySection: BreakdownItem[];
		distinctKecamatan: string[];
		distinctKelurahan: string[];
	} | null>(null);
	let livePriorityAnomalies = $state<TransactionListResponse | null>(null);
	let fetchSeq = 0;

	onMount(() => {
		if (appService.isLiveApi && appService.currentUser) {
			appService.hydrateFromBackend();
			appService.fetchArList().then((rows) => (arList = rows)).catch(() => null);
		}
	});

	$effect(() => {
		if (!appService.isLiveApi || !appService.currentUser) return;
		const f = { ...filter, months: filter.months ? [...filter.months] : undefined };
		const seq = ++fetchSeq;
		appService
			.fetchCompliance(f.year, [], f.ppat_id ? [f.ppat_id] : [])
			.then((comp) => {
				if (seq !== fetchSeq) return;
				liveCompliance = comp;
			})
			.catch(() => null);
		Promise.all([
			appService.fetchDashboardSummary(f),
			appService.fetchMonthlyTrends(f),
			appService.fetchBreakdowns(f),
			appService.fetchTransactions(
				{ ...f, anomaly_type: 'ALL_ANOMALY' },
				{ page: 1, pageSize: 5, sortBy: 'nilai_pengalihan', sortDir: 'desc' }
			)
		])
			.then(([sum, tr, br, anom]) => {
				if (seq !== fetchSeq) return;
				liveSummary = sum;
				liveTrends = tr;
				liveBreakdowns = br;
				livePriorityAnomalies = anom;
			})
			.catch(() => null);
	});

	const summary = $derived(
		!appService.currentUser
			? null
			: appService.isLiveApi
				? liveSummary
				: appService.getDashboardSummary(filter)
	);
	const trends = $derived(
		!appService.currentUser
			? []
			: appService.isLiveApi
				? liveTrends
				: appService.getMonthlyTrends(filter)
	);
	const breakdowns = $derived(
		!appService.currentUser
			? null
			: appService.isLiveApi
				? liveBreakdowns
				: appService.getBreakdowns(filter)
	);
	const priorityAnomalies = $derived(
		!appService.currentUser
			? null
			: appService.isLiveApi
				? livePriorityAnomalies
				: appService.queryTransactions(
						{ ...filter, anomaly_type: 'ALL_ANOMALY' },
						{ page: 1, pageSize: 5, sortBy: 'nilai_pengalihan', sortDir: 'desc' }
					)
	);

	const nilaiDelta = $derived(
		summary
			? formatDelta(
					summary.total_nilai_pengalihan,
					summary.prior_period_nilai,
					'dibanding bulan sebelumnya'
				)
			: { text: '—', tone: 'neutral' as const }
	);

	const setoranDelta = $derived(
		summary
			? formatDelta(
					summary.total_setoran,
					summary.prior_period_setoran,
					'dibanding bulan sebelumnya'
				)
			: { text: '—', tone: 'neutral' as const }
	);

	const aktaDelta = $derived(
		summary
			? formatDelta(summary.total_akta, summary.prior_period_akta, 'dibanding bulan sebelumnya')
			: { text: '—', tone: 'neutral' as const }
	);

	const effectiveTaxPct = $derived(
		summary && summary.total_nilai_pengalihan > 0
			? (summary.total_setoran / summary.total_nilai_pengalihan) * 100
			: 0
	);

	const trendChartOption = $derived.by((): EChartsOption => {
		const values = trends.map((t) =>
			trendMetric === 'nilai'
				? t.nilai_pengalihan
				: trendMetric === 'setoran'
					? t.total_setoran
					: t.akta_count
		);

		return {
			animationDuration: 220,
			grid: { top: 16, right: 16, bottom: 28, left: 84 },
			tooltip: {
				trigger: 'axis',
				confine: true,
				backgroundColor: '#061f49',
				borderWidth: 0,
				textStyle: { color: '#ffffff', fontFamily: 'Plus Jakarta Sans Variable, sans-serif', fontSize: 12 },
				formatter: (params: unknown) => {
					const p = Array.isArray(params) ? params[0] : params;
					const item = p as { name?: string; value?: number };
					const formatted =
						trendMetric === 'akta'
							? `${formatInt(item.value ?? 0)} akta`
							: formatIDR(item.value ?? 0);
					return `${item.name ?? ''} ${selectedYear}: <strong>${formatted}</strong>`;
				}
			},
			xAxis: {
				type: 'category',
				data: trends.map((t) => t.month_short),
				axisLine: { lineStyle: { color: '#dfe5ef', width: 1 } },
				axisTick: { show: false },
				axisLabel: { color: '#50637e', fontSize: 12, fontFamily: 'Plus Jakarta Sans Variable, sans-serif' }
			},
			yAxis: {
				type: 'value',
				splitNumber: 4,
				axisLine: { show: false },
				axisTick: { show: false },
				splitLine: { lineStyle: { color: '#e9eef5', width: 1 } },
				axisLabel: {
					color: '#50637e',
					fontSize: 12,
					fontFamily: 'Plus Jakarta Sans Variable, sans-serif',
					formatter: (val: number) =>
						trendMetric === 'akta' ? formatInt(val) : formatCompactIDR(val)
				}
			},
			series: [
				{
					type: 'bar',
					barMaxWidth: 28,
					itemStyle: {
						borderRadius: [5, 5, 0, 0],
						color: (params) => {
							const monthNo = params.dataIndex + 1;
							return selectedMonths.includes(monthNo) ? '#ffca28' : '#2363bf';
						}
					},
					data: values
				}
			]
		};
	});

	const kecComparisonOption = $derived.by((): EChartsOption => {
		const topKec = (breakdowns?.byKecamatan ?? []).slice(0, 6);
		return {
			animationDuration: 220,
			grid: { top: 14, right: 12, bottom: 60, left: 68 },
			tooltip: {
				trigger: 'axis',
				confine: true,
				axisPointer: { type: 'none' },
				backgroundColor: '#061f49',
				borderWidth: 0,
				textStyle: { color: '#ffffff', fontFamily: 'Plus Jakarta Sans Variable, sans-serif', fontSize: 12 }
			},
			xAxis: {
				type: 'category',
				data: topKec.map((k) => k.label),
				axisLine: { lineStyle: { color: '#dfe5ef', width: 1 } },
				axisTick: { show: false },
				axisLabel: {
					color: '#50637e',
					fontSize: 12,
					interval: 0,
					rotate: 30,
					width: 88,
					overflow: 'truncate',
					fontFamily: 'Plus Jakarta Sans Variable, sans-serif'
				}
			},
			yAxis: {
				type: 'value',
				splitNumber: 4,
				axisLine: { show: false },
				axisTick: { show: false },
				splitLine: { lineStyle: { color: '#e9eef5', width: 1 } },
				axisLabel: {
					color: '#50637e',
					fontSize: 12,
					fontFamily: 'Plus Jakarta Sans Variable, sans-serif',
					formatter: (val: number) => formatCompactIDR(val)
				}
			},
			series: [
				{
					name: 'Nilai pengalihan',
					type: 'bar',
					barMaxWidth: 22,
					barGap: '18%',
					itemStyle: { color: '#2363bf', borderRadius: [5, 5, 0, 0] },
					data: topKec.map((k) => k.nilai_pengalihan)
				},
				{
					name: 'Total NJOP',
					type: 'bar',
					barMaxWidth: 22,
					itemStyle: { color: '#ffca28', borderRadius: [5, 5, 0, 0] },
					data: topKec.map((k) => k.total_njop)
				}
			]
		};
	});

	async function handleExport(fmt: 'xlsx' | 'csv') {
		try {
			const count = await appService.exportScopedTransactions(filter, fmt);
			exportBanner = `Download selesai: ${formatInt(count)} baris transaksi naungan (.${fmt}).`;
			setTimeout(() => (exportBanner = ''), 4500);
		} catch (err) {
			exportBanner = '';
			void err;
		}
	}

	function openAnomalyList(type: DashboardFilter['anomaly_type']) {
		goto(detailUrl({ ...filter, anomaly_type: type }));
	}

	const maxJenisShare = $derived(
		Math.max(...(breakdowns?.byJenis.map((j) => j.share_pct) ?? [1]), 1)
	);

	function anomalyLabel(r: PPATTransaction): { text: string; cls: string } {
		if (r.flag_below_njop) return { text: 'Di bawah NJOP', cls: 'pill neg' };
		if (r.flag_missing_ntpn) return { text: 'Tanpa NTPN', cls: 'pill neg' };
		if (r.flag_tax_rate_mismatch) return { text: 'Tarif ≠ 2,5%', cls: 'pill warn' };
		if (r.flag_out_of_period) return { text: 'Luar periode', cls: 'pill warn' };
		return { text: 'Sesuai', cls: 'pill pos' };
	}
</script>

<svelte:head>
	<title>Dashboard Pengawasan PPAT — SIPPAT 734</title>
</svelte:head>

{#if summary && breakdowns}
	<div class="title-row">
		<div>
			<h1>{summary.scope_label}</h1>
			<p class="title-sub">{summary.finding_headline}</p>
		</div>
		<div class="title-actions">
			<a href={detailUrl(filter)} class="btn">Daftar akta</a>
			<button type="button" class="btn" onclick={() => handleExport('csv')}>Ekspor CSV</button>
			<button type="button" class="btn btn-primary" onclick={() => handleExport('xlsx')}>
				<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/></svg>
				Ekspor Excel
			</button>
		</div>
	</div>

	{#if exportBanner}
		<div
			role="status"
			style="padding: 10px 14px; border-radius: var(--radius-card); background: var(--pill-positive-bg); color: var(--pill-positive-ink); margin-bottom: var(--gap); font-size: 13px;"
		>
			{exportBanner}
		</div>
	{/if}

	<!-- GLOBAL FILTER BAR -->
	<div class="scope-bar">
		<PeriodRangePicker
			year={selectedYear}
			months={selectedMonths}
			onchange={({ year, months }) => {
				selectedYear = year;
				selectedMonths = months;
			}}
		/>

		<select
			class="control-select"
			value={selectedPpatId ?? ''}
			onchange={(e) => {
				const v = (e.currentTarget as HTMLSelectElement).value;
				selectedPpatId = v === '' ? null : Number(v);
			}}
			aria-label="Filter PPAT naungan"
		>
			<option value="">Semua PPAT naungan ({scopedPpats.length})</option>
			{#each scopedPpats as p (p.id)}
				<option value={p.id}>{p.nama_notaris}</option>
			{/each}
		</select>

		{#if arOptions.length > 0 || selectedArIds.length > 0}
			<MultiSelect
				options={arOptions}
				selected={selectedArIds}
				placeholder="Semua AR"
				searchPlaceholder="Cari nama AR..."
				onchange={(vals) => {
					selectedArIds = vals;
				}}
			/>
		{/if}

		<MultiSelect
			options={(breakdowns.distinctKecamatan ?? []).map((k) => ({ value: k, label: k }))}
			selected={selectedKecs}
			placeholder="Semua kecamatan"
			searchPlaceholder="Cari kecamatan..."
			onchange={(vals) => {
				selectedKecs = vals;
			}}
		/>

		<MultiSelect
			options={(breakdowns.distinctKelurahan ?? []).map((k) => ({ value: k, label: k }))}
			selected={selectedKels}
			placeholder="Semua kelurahan"
			searchPlaceholder="Cari kelurahan / desa..."
			onchange={(vals) => {
				selectedKels = vals;
			}}
		/>

		<select
			class="control-select"
			value={selectedJenis ?? ''}
			onchange={(e) => {
				const v = (e.currentTarget as HTMLSelectElement).value;
				selectedJenis = v === '' ? null : (v as JenisTransaksiCode);
			}}
			aria-label="Filter jenis transaksi"
		>
			<option value="">Semua jenis transaksi</option>
			{#each Object.entries(JENIS_TRANSAKSI_LABELS) as [code, label] (code)}
				<option value={code}>{label}</option>
			{/each}
		</select>

		{#if selectedPpatId || selectedArIds.length > 0 || selectedKecs.length > 0 || selectedKels.length > 0 || selectedJenis || selectedMonths.length > 0 || selectedYear !== defaultYear}
			<button
				type="button"
				class="btn-link"
				onclick={() => {
					selectedYear = defaultYear;
					selectedMonths = [];
					selectedPpatId = null;
					selectedArIds = [];
					selectedKecs = [];
					selectedKels = [];
					selectedJenis = null;
				}}
			>
				Atur ulang filter
			</button>
		{/if}

		<span class="scope-spacer"></span>
		<span class="stamp">Diperbarui {formatDateTimeID(summary.last_updated_at)}</span>
	</div>

	<!-- DIVIDED KPI STRIP -->
	<div class="kpi-strip kpi-strip-colored">
		<a class="kpi-cell kpi-tone-navy" href={detailUrl(filter, 'nilai')}>
			<div class="kpi-label">Nilai pengalihan</div>
			<div class="kpi-value lead num">{formatCompactIDR(summary.total_nilai_pengalihan)}</div>
			<div class="kpi-sub">
				<span class={nilaiDelta.tone === 'good' ? 'good' : ''}>{nilaiDelta.text}</span>
			</div>
		</a>
		<a class="kpi-cell kpi-tone-blue" href={detailUrl(filter, 'setoran')}>
			<div class="kpi-label">Setoran PPh / NTPN</div>
			<div class="kpi-value num">{formatCompactIDR(summary.total_setoran)}</div>
			<div class="kpi-sub">
				{#if selectedMonth}
					<span class={setoranDelta.tone === 'good' ? 'good' : ''}>{setoranDelta.text}</span>
					<span> · Rasio {formatPct(effectiveTaxPct)}</span>
				{:else}
					Rasio efektif {formatPct(effectiveTaxPct)} dari pengalihan
				{/if}
			</div>
		</a>
		<a class="kpi-cell" href={detailUrl(filter)}>
			<div class="kpi-label">Akta dilaporkan</div>
			<div class="kpi-value num">{formatInt(summary.total_akta)}</div>
			<div class="kpi-sub">{aktaDelta.text}</div>
		</a>
		<a class="kpi-cell kpi-tone-green" href={detailUrl(filter, 'kepatuhan')}>
			<div class="kpi-label">Kepatuhan PPAT</div>
			<div class="kpi-value num">
				{summary.ppat_reported_scoped}<span class="kpi-denom" style="font-size: 18px;">/{summary.ppat_total_scoped}</span>
			</div>
			<div class="kpi-sub">PPAT sudah melapor</div>
		</a>
		<button
			type="button"
			class="kpi-cell kpi-tone-red"
			style="cursor: pointer;"
			onclick={() => openAnomalyList('ALL_ANOMALY')}
			title="Klik untuk meninjau akta beranomali"
		>
			<div class="kpi-label">Anomali pajak</div>
			<div class="kpi-value num">
				{formatInt(summary.total_anomalies)}
			</div>
			<div class="kpi-sub">Periksa akta →</div>
		</button>
	</div>

	<!-- ROW 1: MONTHLY TREND (8 COLS) + ANOMALY AUDIT BREAKDOWN (4 COLS) -->
	<div class="app-grid dash-rise" style="--d: 140ms; margin-bottom: var(--gap);">
		<section class="panel" style="grid-column: span 8;">
			<div class="panel-header">
				<div>
					<h2>Tren pelaporan bulanan ({selectedYear})</h2>
					<div class="panel-meta">Pilih batang untuk memfilter bulan</div>
				</div>
				<div class="segmented" role="group" aria-label="Pilih metrik grafik tren">
					<button
						type="button"
						aria-pressed={trendMetric === 'nilai'}
						onclick={() => (trendMetric = 'nilai')}
					>
						Nilai pengalihan
					</button>
					<button
						type="button"
						aria-pressed={trendMetric === 'setoran'}
						onclick={() => (trendMetric = 'setoran')}
					>
						Setoran NTPN
					</button>
					<button
						type="button"
						aria-pressed={trendMetric === 'akta'}
						onclick={() => (trendMetric = 'akta')}
					>
						Jumlah akta
					</button>
				</div>
			</div>

			<EChart
				option={trendChartOption}
				height={224}
				ariaLabel="Grafik tren bulanan laporan PPAT"
				onSelect={({ dataIndex }) => {
					const m = dataIndex + 1;
					selectedMonths = selectedMonths.length === 1 && selectedMonths[0] === m ? [] : [m];
				}}
			/>

			<div class="panel-foot">
				<span class="panel-meta">
					{selectedMonths.length === 1
						? `Menyorot bulan ${MONTH_NAMES_ID[selectedMonths[0] - 1]} ${selectedYear} (klik batang sama untuk tampilkan YTD)`
						: selectedMonths.length > 1
							? `Menyorot rentang ${summary.period_label}`
							: `Menampilkan akumulasi YTD ${selectedYear}`}
				</span>
				<span class="num" style="font-size: 13px; font-weight: 500;">
					Total NJOP: {formatCompactIDR(summary.total_njop)}
				</span>
			</div>
		</section>

		<section class="panel" style="grid-column: span 4;">
			<div class="panel-header">
				<h2>Rincian temuan pengawasan</h2>
				<span class="panel-meta">{summary.period_label}</span>
			</div>

			<div style="display: grid; gap: 2px;">
				<button
					type="button"
					class="btn-link"
					style="display: flex; justify-content: space-between; width: 100%; height: 44px; border-bottom: 1px solid var(--rule); text-decoration: none;"
					onclick={() => openAnomalyList('BELOW_NJOP')}
				>
					<span>Nilai pengalihan &lt; Total NJOP</span>
					<span class="pill {summary.anomaly_below_njop > 0 ? 'neg' : ''} num">
						{formatInt(summary.anomaly_below_njop)} akta
					</span>
				</button>

				<button
					type="button"
					class="btn-link"
					style="display: flex; justify-content: space-between; width: 100%; height: 44px; border-bottom: 1px solid var(--rule); text-decoration: none;"
					onclick={() => openAnomalyList('MISSING_NTPN')}
				>
					<span>Transaksi wajib tanpa NTPN</span>
					<span class="pill {summary.anomaly_missing_ntpn > 0 ? 'neg' : ''} num">
						{formatInt(summary.anomaly_missing_ntpn)} akta
					</span>
				</button>

				<button
					type="button"
					class="btn-link"
					style="display: flex; justify-content: space-between; width: 100%; height: 44px; border-bottom: 1px solid var(--rule); text-decoration: none;"
					onclick={() => openAnomalyList('TAX_MISMATCH')}
				>
					<span>Selisih rasio PPh (≠ 2,5%)</span>
					<span class="pill {summary.anomaly_tax_mismatch > 0 ? 'warn' : ''} num">
						{formatInt(summary.anomaly_tax_mismatch)} akta
					</span>
				</button>

				<button
					type="button"
					class="btn-link"
					style="display: flex; justify-content: space-between; width: 100%; height: 44px; text-decoration: none;"
					onclick={() => openAnomalyList('OUT_OF_PERIOD')}
				>
					<span>Tanggal akta di luar periode</span>
					<span class="pill {summary.anomaly_out_of_period > 0 ? 'warn' : ''} num">
						{formatInt(summary.anomaly_out_of_period)} akta
					</span>
				</button>
			</div>

			<div class="panel-foot">
				<span class="panel-meta">APHT & Waris dikecualikan dari wajib NTPN</span>
				<button type="button" class="btn-link" onclick={() => openAnomalyList('ALL_ANOMALY')}>
					Buka semua →
				</button>
			</div>
		</section>
	</div>

	<!-- ROW 2: NILAI PENGALIHAN VS NJOP BY KECAMATAN (7 COLS) + JENIS TRANSAKSI SHARE LIST (5 COLS) -->
	<div class="app-grid dash-rise" style="--d: 140ms; margin-bottom: var(--gap);">
		<section class="panel" style="grid-column: span 7;">
			<div class="panel-header">
				<div>
					<h2>Nilai pengalihan dan NJOP per kecamatan</h2>
					<div class="panel-meta">Deteksi kewajaran harga transaksi terhadap NJOP wilayah</div>
				</div>
				<div style="display: flex; align-items: center; gap: 12px; font-size: 12px; color: var(--muted);">
					<span style="display: inline-flex; align-items: center; gap: 5px;">
						<span style="width: 8px; height: 8px; border-radius: 2px; background: var(--chart-blue); display: inline-block;"></span>
						<span>Nilai pengalihan</span>
					</span>
					<span style="display: inline-flex; align-items: center; gap: 5px;">
						<span style="width: 8px; height: 8px; border-radius: 2px; background: var(--gold); display: inline-block;"></span>
						<span>Total NJOP</span>
					</span>
				</div>
			</div>

			{#if breakdowns.byKecamatan.length === 0}
				<div class="empty-box">Tidak ada transaksi pada filter kecamatan terpilih.</div>
			{:else}
				<EChart
					option={kecComparisonOption}
					height={210}
					ariaLabel="Perbandingan nilai pengalihan dan total NJOP per kecamatan"
					onSelect={({ name }) => {
						selectedKecs = selectedKecs.length === 1 && selectedKecs[0] === name ? [] : [name];
					}}
				/>
			{/if}
		</section>

		<section class="panel" style="grid-column: span 5;">
			<div class="panel-header">
				<h2>Sebaran jenis transaksi</h2>
				<span class="panel-meta">Porsi nilai pengalihan</span>
			</div>

			{#if breakdowns.byJenis.length === 0}
				<div class="empty-box">Tidak ada data jenis transaksi pada periode ini.</div>
			{:else}
				<div class="share-list">
					{#each breakdowns.byJenis as item (item.key)}
						<a class="share-row" href={detailUrl({ ...filter, jenis_transaksi_code: item.key as JenisTransaksiCode })}>
							<div
								class="share-fill"
								style="width: {Math.max(4, Math.round((item.share_pct / maxJenisShare) * 100))}%;"
							></div>
							<span style="font-weight: 500;">
								{item.label}
								<span style="color: var(--muted); font-weight: 400; font-size: 12px;">
									({formatInt(item.akta_count)} akta)
								</span>
							</span>
							<span class="num" style="font-weight: 500;">
								{formatCompactIDR(item.nilai_pengalihan)}
								<span style="color: var(--muted); font-weight: 400; font-size: 12px; margin-left: 4px;">
									{formatPct(item.share_pct, 1)}
								</span>
							</span>
						</a>
					{/each}
				</div>
			{/if}

			<div class="panel-foot">
				<span class="panel-meta">Klasifikasi PMK 261/PMK.03/2016</span>
				<span class="num" style="font-size: 13px; font-weight: 500;">
					{formatInt(summary.total_akta)} akta aktif
				</span>
			</div>
		</section>
	</div>

	<!-- ROW 3: SIGNATURE ELEMENT — COMPLIANCE MATRIX -->
	<div class="dash-rise" style="--d: 240ms; margin-bottom: var(--gap);">
		<ComplianceMatrix
			rows={complianceRows}
			year={selectedYear}
			{selectedMonth}
			showSection={appService.currentUser?.role === 'PKD'}
			ppatIds={selectedPpatId ? [selectedPpatId] : []}
			onSelectCell={(ppatId, month) => {
				selectedPpatId = ppatId;
				selectedMonths = [month];
			}}
		/>
	</div>

	<!-- ROW 4: CAPPED TOP 5 ANOMALY TRANSACTIONS PREVIEW -->
	<section class="panel">
		<div class="panel-header">
			<div>
				<h2>Akta prioritas peninjauan pajak</h2>
				<div class="panel-meta">5 transaksi beranomali dengan nilai pengalihan terbesar pada lingkup ini</div>
			</div>
			<button type="button" class="btn-link" onclick={() => openAnomalyList('ALL_ANOMALY')}>
				Lihat seluruh {formatInt(priorityAnomalies?.total ?? 0)} akta beranomali →
			</button>
		</div>

		{#if !priorityAnomalies || priorityAnomalies.items.length === 0}
			<div class="empty-box">
				Tidak ditemukan akta dengan indikasi anomali pada filter dan periode ini.
			</div>
		{:else}
			<div class="table-wrap">
				<table class="data-table">
					<thead>
						<tr>
							<th>No. Akta & Tanggal</th>
							<th>Penjual &amp; Pembeli</th>
							<th>Jenis & Objek</th>
							<th class="num-col">Total NJOP</th>
							<th class="num-col">Nilai Pengalihan</th>
							<th class="num-col">Setoran NTPN</th>
							<th>Temuan</th>
						</tr>
					</thead>
					<tbody>
						{#each priorityAnomalies.items as row (row.id)}
							<tr>
								<td>
									<span class="mono-id" style="font-weight: 500;">{row.no_akta}</span>
									<span class="cell-sub num">{formatDateID(row.tgl_akta)}</span>
								</td>
								<td>
									<span>{row.penjual_nama}</span>
									{#if row.penjual_npwp_nik}
										<span class="cell-sub mono-id" style="font-size: 11px;">{row.penjual_npwp_nik}</span>
									{/if}
									<span class="cell-sub">→ {row.pembeli_nama}</span>
									{#if row.pembeli_npwp_nik}
										<span class="cell-sub mono-id" style="font-size: 11px;">{row.pembeli_npwp_nik}</span>
									{/if}
								</td>
								<td>
									<span>{row.jenis_transaksi} · {row.objek_kec ?? '-'}</span>
									<span class="cell-sub mono-id">NOP {row.nop ?? '—'}</span>
								</td>
								<td class="num-col">{formatIDR(row.total_njop)}</td>
								<td class="num-col" style="font-weight: 500;">{formatIDR(row.nilai_pengalihan)}</td>
								<td class="num-col">
									{row.jumlah_setoran > 0 ? formatIDR(row.jumlah_setoran) : '—'}
									{#if row.tax_ratio_pct !== null}
										<span class="cell-sub num">Rasio {formatPct(row.tax_ratio_pct)}</span>
									{/if}
								</td>
								<td><span class={anomalyLabel(row).cls}>{anomalyLabel(row).text}</span></td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</section>
{:else if complianceRows.length > 0}
	<div style="margin-bottom: var(--gap);">
		<ComplianceMatrix
			rows={complianceRows}
			year={selectedYear}
			{selectedMonth}
			showSection={appService.currentUser?.role === 'PKD'}
			ppatIds={selectedPpatId ? [selectedPpatId] : []}
			onSelectCell={(ppatId, month) => {
				selectedPpatId = ppatId;
				selectedMonths = [month];
			}}
		/>
	</div>
{/if}
