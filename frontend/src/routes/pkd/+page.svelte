<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { detailUrl } from '$lib/dashboard';
	import SectionFilter from '$lib/components/SectionFilter.svelte';
	import MultiSelect from '$lib/components/MultiSelect.svelte';
	import PeriodRangePicker from '$lib/components/PeriodRangePicker.svelte';
	import type {
		ARRecord,
		BreakdownItem,
		ComplianceRow,
		DashboardFilter,
		DashboardSummary,
		MonthlyTrendPoint,
		MultiSelectOption,
		SectionKey
	} from '$lib/types';
	import type { EChartsOption } from 'echarts';
	import { appService } from '$lib/api/store.svelte';
	import ComplianceMatrix from '$lib/components/ComplianceMatrix.svelte';
	import EChart from '$lib/components/EChart.svelte';
	import {
		formatCompactIDR,
		formatDateTimeID,
		formatDelta,
		formatIDR,
		formatInt,
		formatPct,
		MONTH_NAMES_ID
	} from '$lib/format';

	const defaultYear = new Date().getFullYear();
	let selectedYear = $state(defaultYear);
	let selectedMonths = $state<number[]>([]);
	let selectedSection = $state<SectionKey[]>([]);
	let selectedArIds = $state<number[]>([]);
	let arList = $state<ARRecord[]>([]);
	let selectedPpatIds = $state<number[]>([]);
	let trendMetric = $state<'setoran' | 'nilai' | 'akta'>('setoran');
	let sectionMetric = $state<'setoran' | 'nilai'>('setoran');
	let exportInfo = $state('');

	function capture() {
		return { selectedYear, selectedMonths, selectedSection, selectedArIds, selectedPpatIds, trendMetric, sectionMetric };
	}

	export const snapshot = {
		capture,
		restore(value: ReturnType<typeof capture>) {
			({ selectedYear, selectedMonths, selectedSection, selectedArIds, selectedPpatIds, trendMetric, sectionMetric } = value);
		}
	};

	const arOptions = $derived.by<MultiSelectOption<number>[]>(() => {
		const pickedSecIds = selectedSection.filter((v): v is number => typeof v === 'number');
		const onlyUnassigned = selectedSection.length === 1 && selectedSection[0] === 'UNASSIGNED';
		const eligible = onlyUnassigned
			? []
			: pickedSecIds.length > 0
				? arList.filter((a) => a.section_id !== null && pickedSecIds.includes(a.section_id))
				: arList;
		return eligible.map((a) => ({
			value: a.id,
			label: a.nama,
			sublabel: a.section_name ?? (a.nip || undefined)
		}));
	});

	const ppatOptions = $derived<MultiSelectOption<number>[]>(
		appService.db.ppats
			.filter(
				(p) =>
					p.status !== 'INACTIVE' &&
					(selectedSection.length === 0 || selectedSection.includes(p.assigned_section_id ?? 'UNASSIGNED'))
			)
			.map((p) => ({
				value: p.id,
				label: p.nama_notaris,
				sublabel: p.assigned_section_name ?? 'Belum ditugaskan'
			}))
	);

	const selectedMonth = $derived(selectedMonths.length === 1 ? selectedMonths[0] : null);
	const filter = $derived<DashboardFilter>({
		year: selectedYear,
		month: selectedMonth,
		months: selectedMonths.length ? selectedMonths : undefined,
		section_ids: selectedSection,
		ar_ids: selectedArIds.length ? selectedArIds : undefined,
		ppat_ids: selectedPpatIds.length ? selectedPpatIds : undefined
	});

	let liveCompliance = $state<ComplianceRow[]>([]);
	const complianceRows = $derived(
		!appService.currentUser
			? []
			: appService.isLiveApi
				? liveCompliance
				: appService.getComplianceMatrix(selectedYear, selectedSection).filter((r) => selectedPpatIds.length === 0 || selectedPpatIds.includes(r.ppat_id))
	);

	let liveSummary = $state<DashboardSummary | null>(null);
	let liveTrends = $state<MonthlyTrendPoint[]>([]);
	let liveBreakdowns = $state<{
		byJenis: BreakdownItem[];
		byKecamatan: BreakdownItem[];
		byPpat: BreakdownItem[];
		bySection: BreakdownItem[];
		distinctKecamatan: string[];
	} | null>(null);
	let fetchSeq = 0;

	onMount(() => {
		if (appService.isLiveApi && appService.currentUser) {
			appService.hydrateFromBackend();
			appService.fetchArList().then((rows) => (arList = rows)).catch(() => null);
		}
	});

	$effect(() => {
		if (!appService.isLiveApi || !appService.currentUser) return;
		const f = {
			...filter,
			months: filter.months ? [...filter.months] : undefined,
			section_ids: [...(filter.section_ids ?? [])],
			ppat_ids: filter.ppat_ids ? [...filter.ppat_ids] : undefined
		};
		const seq = ++fetchSeq;
		Promise.all([
			appService.fetchDashboardSummary(f),
			appService.fetchMonthlyTrends(f),
			appService.fetchBreakdowns(f),
			appService.fetchCompliance(f.year, f.section_ids ?? [], f.ppat_ids ?? [])
		])
			.then(([sum, tr, br, comp]) => {
				if (seq !== fetchSeq) return;
				liveSummary = sum;
				liveTrends = tr;
				liveBreakdowns = br;
				liveCompliance = comp;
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
	const scopedBreakdowns = $derived(
		!appService.currentUser
			? null
			: appService.isLiveApi
				? liveBreakdowns
				: appService.getBreakdowns(filter)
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

	const effectiveTaxPct = $derived(
		summary && summary.total_nilai_pengalihan > 0
			? (summary.total_setoran / summary.total_nilai_pengalihan) * 100
			: 0
	);

	const trendChartOption = $derived.by((): EChartsOption => {
		const values = trends.map((t) =>
			trendMetric === 'setoran'
				? t.total_setoran
				: trendMetric === 'nilai'
					? t.nilai_pengalihan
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
					const item = p as { name?: string; value?: number; dataIndex?: number };
					const pt = trends[item.dataIndex ?? 0];
					if (!pt) return '';
					return [
						`<strong>${item.name ?? ''} ${selectedYear}</strong>`,
						`Setoran NTPN: <strong>${formatIDR(pt.total_setoran)}</strong>`,
						`Nilai pengalihan: ${formatIDR(pt.nilai_pengalihan)}`,
						`Jumlah akta: ${formatInt(pt.akta_count)} akta`
					].join('<br/>');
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

	const sectionItems = $derived.by(() => {
		const byKey = new Map(scopedBreakdowns?.bySection.map((item) => [item.key, item]));
		const items = appService.db.sections
			.filter((s) => s.section_type === 'PENGAWASAN' && (!selectedSection.length || selectedSection.includes(s.id)))
			.sort((a, b) => a.code.localeCompare(b.code, 'id', { numeric: true }))
			.map((s) => {
				const found = byKey.get(String(s.id));
				return {
					key: String(s.id),
					label: s.name,
					nilai_pengalihan: found?.nilai_pengalihan ?? 0,
					total_setoran: found?.total_setoran ?? 0,
					akta_count: found?.akta_count ?? 0
				};
			});
		if (byKey.has('UNASSIGNED') || selectedSection.includes('UNASSIGNED')) {
			const unassigned = byKey.get('UNASSIGNED');
			items.push({
				key: 'UNASSIGNED',
				label: 'Tanpa seksi',
				nilai_pengalihan: unassigned?.nilai_pengalihan ?? 0,
				total_setoran: unassigned?.total_setoran ?? 0,
				akta_count: unassigned?.akta_count ?? 0
			});
		}
		return items;
	});

	const sectionChartOption = $derived.by((): EChartsOption => {
		const items = sectionItems;
		const values = items.map((s) =>
			sectionMetric === 'setoran' ? s.total_setoran : s.nilai_pengalihan
		);
		return {
			animationDuration: 220,
			grid: { top: 28, right: 8, bottom: 40, left: 68 },
			media: [{
				query: { maxWidth: 460 },
				option: {
					xAxis: { axisLabel: { rotate: 45, fontSize: 10 } },
					grid: { bottom: 82 },
					series: [{ type: 'bar', label: { show: false } }]
				}
			}, {
				option: {
					xAxis: { axisLabel: { rotate: items.length > 4 ? 30 : 0, fontSize: 11 } },
					grid: { bottom: items.length > 4 ? 66 : 40 },
					series: [{ type: 'bar', label: { show: items.length <= 6 } }]
				}
			}],
			tooltip: {
				trigger: 'axis',
				confine: true,
				backgroundColor: '#061f49',
				borderWidth: 0,
				textStyle: { color: '#ffffff', fontFamily: 'Plus Jakarta Sans Variable, sans-serif', fontSize: 12 },
				formatter: (params: unknown) => {
					const p = Array.isArray(params) ? params[0] : params;
					const idx = (p as { dataIndex?: number })?.dataIndex ?? 0;
					const s = items[idx];
					if (!s) return '';
					return [
						`<strong>${s.label}</strong>`,
						`Setoran NTPN: <strong>${formatIDR(s.total_setoran)}</strong>`,
						`Nilai pengalihan: ${formatIDR(s.nilai_pengalihan)}`,
						`Jumlah akta: ${formatInt(s.akta_count)} akta`
					].join('<br/>');
				}
			},
			xAxis: {
				type: 'category',
				data: items.map((s) => s.key === 'UNASSIGNED' ? 'Tanpa seksi' : s.label.replace('Seksi ', '')),
				axisLine: { lineStyle: { color: '#dfe5ef', width: 1 } },
				axisTick: { show: false },
				axisLabel: { color: '#50637e', fontSize: 12, interval: 0, hideOverlap: true }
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
					formatter: (v: number) => formatCompactIDR(v)
				}
			},
			series: [
				{
					name: sectionMetric === 'setoran' ? 'Setoran NTPN' : 'Nilai pengalihan',
					type: 'bar',
					barMaxWidth: 56,
					barWidth: '48%',
					label: {
						show: items.length <= 6,
						position: 'top',
						color: '#102748',
						fontWeight: 600,
						formatter: ({ dataIndex }) => formatCompactIDR(values[dataIndex] ?? 0)
					},
					itemStyle: {
						color: ({ dataIndex }) => items[dataIndex].key === 'UNASSIGNED' ? '#ffca28' : '#2363bf',
						borderRadius: [6, 6, 0, 0]
					},
					data: values
				}
			]
		};
	});

	const rankedPpats = $derived.by(() => {
		const list = [...(scopedBreakdowns?.byPpat ?? [])];
		if (sectionMetric === 'setoran') {
			list.sort((a, b) => b.total_setoran - a.total_setoran || b.nilai_pengalihan - a.nilai_pengalihan);
		} else {
			list.sort((a, b) => b.nilai_pengalihan - a.nilai_pengalihan);
		}
		return list;
	});

	const maxPpatMetric = $derived(
		Math.max(
			...rankedPpats.map((p) =>
				sectionMetric === 'setoran' ? p.total_setoran : p.nilai_pengalihan
			),
			1
		)
	);

	function openAnomalyList(type: DashboardFilter['anomaly_type']) {
		goto(detailUrl({ ...filter, anomaly_type: type }));
	}

	async function handleGlobalExport(fmt: 'xlsx' | 'csv') {
		try {
			const n = await appService.exportScopedTransactions(filter, fmt);
			exportInfo = `Download selesai: ${formatInt(n)} baris transaksi (.${fmt}).`;
			setTimeout(() => (exportInfo = ''), 4000);
		} catch (err) {
			exportInfo = '';
			void err;
		}
	}
</script>

<svelte:head>
	<title>Dashboard — SIPPAT 734</title>
</svelte:head>

{#if summary && scopedBreakdowns}
	<div class="title-row">
		<div>
			<h1>Dashboard</h1>
			<p class="title-sub">{summary.finding_headline}</p>
		</div>
		<div class="title-actions">
			<a href={`/pkd/arsip?section=${selectedSection.join(',')}`} class="btn">Arsip laporan</a>
			<button type="button" class="btn" onclick={() => handleGlobalExport('csv')}>
				Ekspor CSV
			</button>
			<button type="button" class="btn btn-primary" onclick={() => handleGlobalExport('xlsx')}>
				<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/></svg>
				Ekspor Excel
			</button>
		</div>
	</div>

	{#if summary.ppat_unassigned_count > 0}
		<div class="notice-bar">
			<span><strong>{summary.ppat_unassigned_count} PPAT</strong> menunggu penugasan ke Seksi Pengawasan.</span>
			<a href="/pkd/ppat?status=UNASSIGNED" class="btn-link">
				Tetapkan seksi →
			</a>
		</div>
	{/if}

	{#if exportInfo}
		<div
			role="status"
			style="padding: 10px 14px; border-radius: var(--radius-card); background: var(--pill-positive-bg); color: var(--pill-positive-ink); margin-bottom: var(--gap); font-size: 13px;"
		>
			{exportInfo}
		</div>
	{/if}

	<div class="scope-bar">
		<PeriodRangePicker
			year={selectedYear}
			months={selectedMonths}
			onchange={({ year, months }) => {
				selectedYear = year;
				selectedMonths = months;
			}}
		/>

		<SectionFilter
			selected={selectedSection}
			onchange={(ids) => {
				selectedSection = ids;
				const allowed = new Set(
					appService.db.ppats
						.filter(
							(p) =>
								p.status !== 'INACTIVE' &&
								(ids.length === 0 || ids.includes(p.assigned_section_id ?? 'UNASSIGNED'))
						)
						.map((p) => p.id)
				);
				selectedPpatIds = selectedPpatIds.filter((id) => allowed.has(id));
				const allowedAr = new Set(arOptions.map((o) => o.value));
				selectedArIds = selectedArIds.filter((id) => allowedAr.has(id));
			}}
		/>

		{#if arOptions.length > 0 || selectedArIds.length > 0}
			<MultiSelect
				options={arOptions}
				selected={selectedArIds}
				placeholder="Semua AR"
				searchPlaceholder="Cari nama / seksi AR..."
				onchange={(ids) => {
					selectedArIds = ids;
				}}
			/>
		{/if}

		<MultiSelect
			options={ppatOptions}
			selected={selectedPpatIds}
			placeholder="Semua PPAT"
			searchPlaceholder="Cari nama PPAT..."
			onchange={(ids) => {
				selectedPpatIds = ids;
			}}
		/>

		<span class="scope-spacer"></span>
		<span class="stamp">Diperbarui {formatDateTimeID(summary.last_updated_at)}</span>
	</div>

	<div class="kpi-strip kpi-strip-colored">
		<a class="kpi-cell kpi-tone-navy" href={detailUrl(filter, 'setoran')}>
			<div class="kpi-label">Setoran PPh / NTPN</div>
			<div class="kpi-value lead num">{formatCompactIDR(summary.total_setoran)}</div>
			<div class="kpi-sub">
				{#if selectedMonth}
					<span class={setoranDelta.tone === 'good' ? 'good' : ''}>{setoranDelta.text}</span>
					<span> · Rasio {formatPct(effectiveTaxPct)}</span>
				{:else}
					Rasio efektif {formatPct(effectiveTaxPct)} dari pengalihan
				{/if}
			</div>
		</a>
		<a class="kpi-cell kpi-tone-blue" href={detailUrl(filter, 'nilai')}>
			<div class="kpi-label">Nilai pengalihan</div>
			<div class="kpi-value num">{formatCompactIDR(summary.total_nilai_pengalihan)}</div>
			<div class="kpi-sub">
				{#if selectedMonth}
					<span class={nilaiDelta.tone === 'good' ? 'good' : ''}>{nilaiDelta.text}</span>
				{:else}
					Total NJOP {formatCompactIDR(summary.total_njop)}
				{/if}
			</div>
		</a>
		<a class="kpi-cell kpi-tone-green" href={detailUrl(filter, 'kepatuhan')}>
			<div class="kpi-label">Kepatuhan PPAT</div>
			<div class="kpi-value num">
				{summary.ppat_reported_scoped}<span class="kpi-denom" style="font-size: 18px;">/{summary.ppat_total_scoped}</span>
			</div>
			<div class="kpi-sub">{formatInt(summary.total_akta)} akta aktif dilaporkan</div>
		</a>
		<a class="kpi-cell kpi-tone-red" href={detailUrl({ ...filter, anomaly_type: 'ALL_ANOMALY' })}>
			<div class="kpi-label">Anomali pajak</div>
			<div class="kpi-value num">
				{formatInt(summary.total_anomalies)}
			</div>
			<div class="kpi-sub">{summary.anomaly_below_njop} &lt; NJOP · {summary.anomaly_missing_ntpn} tanpa NTPN</div>
		</a>
		<a href="/pkd/ppat?status=UNASSIGNED" class="kpi-cell kpi-tone-amber">
			<div class="kpi-label">Belum ditugaskan</div>
			<div class="kpi-value num">
				{formatInt(summary.ppat_unassigned_count)}
			</div>
			<div class="kpi-sub">Semua seksi · Atur →</div>
		</a>
	</div>

	<!-- ROW 1: MONTHLY TREND (SETORAN NTPN / NILAI PENGALIHAN / AKTA) + ANOMALY BREAKDOWN -->
	<div class="app-grid dash-rise" style="--d: 140ms; margin-bottom: var(--gap);">
		<section class="panel" style="grid-column: span 8;">
			<div class="panel-header">
				<div>
					<h2>Tren pelaporan bulanan ({selectedYear})</h2>
					<div class="panel-meta">Pilih batang untuk memfilter bulan · {selectedSection.length ? summary.scope_label : 'Seluruh Seksi'}</div>
				</div>
				<div class="segmented" role="group" aria-label="Pilih metrik grafik tren">
					<button
						type="button"
						aria-pressed={trendMetric === 'setoran'}
						onclick={() => (trendMetric = 'setoran')}
					>
						Setoran NTPN
					</button>
					<button
						type="button"
						aria-pressed={trendMetric === 'nilai'}
						onclick={() => (trendMetric = 'nilai')}
					>
						Nilai pengalihan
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
				ariaLabel="Grafik tren bulanan setoran NTPN dan nilai pengalihan PPAT"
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
					Total Setoran: {formatCompactIDR(summary.total_setoran)} · NJOP: {formatCompactIDR(summary.total_njop)}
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

	<!-- ROW 2: PER-SECTION & PER-PPAT COMPARISON (SETORAN NTPN VS NILAI PENGALIHAN) -->
	<div class="app-grid dash-rise" style="--d: 140ms; margin-bottom: var(--gap);">
		<section class="panel" style="grid-column: span 7;">
			<div class="panel-header">
				<div>
					<h2>{sectionMetric === 'setoran' ? 'Setoran NTPN per seksi' : 'Nilai pengalihan per seksi'}</h2>
					<div class="panel-meta">{selectedSection.length ? summary.scope_label : 'Seluruh Seksi Pengawasan'} · {summary.period_label}</div>
				</div>
				<div class="segmented" role="group" aria-label="Pilih metrik perbandingan seksi">
					<button
						type="button"
						aria-pressed={sectionMetric === 'setoran'}
						onclick={() => (sectionMetric = 'setoran')}
					>
						Setoran NTPN
					</button>
					<button
						type="button"
						aria-pressed={sectionMetric === 'nilai'}
						onclick={() => (sectionMetric = 'nilai')}
					>
						Nilai pengalihan
					</button>
				</div>
			</div>
			{#if sectionItems.length}
				<EChart
					option={sectionChartOption}
					onSelect={({ dataIndex }) => {
						const key = sectionItems[dataIndex].key;
						goto(
							detailUrl(
								{ ...filter, section_ids: [key === 'UNASSIGNED' ? key : Number(key)] },
								sectionMetric
							)
						);
					}}
					height={252}
					ariaLabel="Distribusi setoran NTPN dan nilai pengalihan antar Seksi Pengawasan"
				/>
			{:else}
				<div class="empty-box">Belum ada transaksi pada periode ini.</div>
			{/if}
			<div class="panel-foot">
				<span class="panel-meta">{scopedBreakdowns?.bySection.some((s) => s.key === 'UNASSIGNED') ? 'Kuning menandai PPAT tanpa seksi' : ''}</span>
				<a href={`/pkd/arsip?section=${selectedSection.join(',')}`} class="btn-link">Lihat arsip →</a>
			</div>
		</section>

		<section class="panel" style="grid-column: span 5;">
			<div class="panel-header">
				<h2>Kontribusi PPAT terbesar</h2>
				<span class="panel-meta">{sectionMetric === 'setoran' ? 'Berdasarkan setoran NTPN' : 'Berdasarkan nilai pengalihan'}</span>
			</div>

			{#if rankedPpats.length === 0}
				<div class="empty-box">Belum ada transaksi PPAT pada periode ini.</div>
			{:else}
				<div class="share-list">
					{#each rankedPpats.slice(0, 5) as item (item.key)}
						<a
							class="share-row"
							href={detailUrl({ ...filter, ppat_id: Number(item.key) }, sectionMetric)}
						>
							<div
								class="share-fill"
								style="width: {Math.max(4, Math.round(((sectionMetric === 'setoran' ? item.total_setoran : item.nilai_pengalihan) / maxPpatMetric) * 100))}%;"
							></div>
							<span style="font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title={item.label}>
								{item.label}
							</span>
							<span class="num" style="font-weight: 500; white-space: nowrap;">
								{formatCompactIDR(item.total_setoran)}
								<span style="color: var(--muted); font-weight: 400; font-size: 12px; margin-left: 4px;">
									dari {formatCompactIDR(item.nilai_pengalihan)}
								</span>
							</span>
						</a>
					{/each}
				</div>
			{/if}

			<div class="panel-foot">
				<span class="panel-meta">Total setoran: {formatIDR(summary.total_setoran)}</span>
				<a href={`/pkd/ppat?section=${selectedSection.join(',')}`} class="btn-link">Daftar PPAT →</a>
			</div>
		</section>
	</div>

	<div class="dash-rise" style="--d: 240ms;">
		<ComplianceMatrix
			rows={complianceRows}
			year={selectedYear}
			{selectedMonth}
			showSection={true}
			sectionIds={selectedSection}
			ppatIds={selectedPpatIds}
			onSelectCell={(ppat_id, month) => goto(detailUrl({ ...filter, ppat_id, month, months: [month] }))}
		/>
	</div>
{/if}
