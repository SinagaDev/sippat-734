<script lang="ts">
	import { goto } from '$app/navigation';
	import { detailUrl } from '$lib/dashboard';
	import SectionFilter from '$lib/components/SectionFilter.svelte';
	import type { SectionKey } from '$lib/types';
	import type { EChartsOption } from 'echarts';
	import { appService } from '$lib/api/store.svelte';
	import ComplianceMatrix from '$lib/components/ComplianceMatrix.svelte';
	import EChart from '$lib/components/EChart.svelte';
	import {
		formatCompactIDR,
		formatDateTimeID,
		formatIDR,
		formatInt,
		formatPct,
		MONTH_NAMES_ID
	} from '$lib/format';
	import type { DashboardFilter } from '$lib/types';

	let selectedYear = $state(2026);
	let selectedMonth = $state<number | null>(11);
	let selectedSection = $state<SectionKey[]>([]);
	let exportInfo = $state('');

	function capture() {
		return { selectedYear, selectedMonth, selectedSection };
	}

	export const snapshot = {
		capture,
		restore(value: ReturnType<typeof capture>) {
			({ selectedYear, selectedMonth, selectedSection } = value);
		}
	};

	const filter = $derived<DashboardFilter>({
		year: selectedYear,
		month: selectedMonth,
		section_ids: selectedSection
	});

	const summary = $derived(appService.currentUser ? appService.getDashboardSummary(filter) : null);
	const scopedBreakdowns = $derived(
		appService.currentUser ? appService.getBreakdowns(filter) : null
	);
	const complianceRows = $derived(
		appService.currentUser ? appService.getComplianceMatrix(selectedYear, selectedSection) : []
	);

	const sectionItems = $derived.by(() => {
		const totals = new Map(scopedBreakdowns?.bySection.map((item) => [item.key, item.nilai_pengalihan]));
		const items = appService.db.sections
			.filter((s) => s.section_type === 'PENGAWASAN' && (!selectedSection.length || selectedSection.includes(s.id)))
			.sort((a, b) => a.code.localeCompare(b.code, 'id', { numeric: true }))
			.map((s) => ({ key: String(s.id), label: s.name, nilai_pengalihan: totals.get(String(s.id)) ?? 0 }));
		if (totals.has('UNASSIGNED') || selectedSection.includes('UNASSIGNED')) {
			items.push({ key: 'UNASSIGNED', label: 'Tanpa seksi', nilai_pengalihan: totals.get('UNASSIGNED') ?? 0 });
		}
		return items;
	});

	const sectionChartOption = $derived.by((): EChartsOption => {
		const items = sectionItems;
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
				textStyle: { color: '#ffffff', fontFamily: 'Plus Jakarta Sans Variable, sans-serif', fontSize: 12 }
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
					name: 'Nilai pengalihan',
					type: 'bar',
					barMaxWidth: 56,
					barWidth: '48%',
					label: {
						show: items.length <= 6,
						position: 'top',
						color: '#102748',
						fontWeight: 600,
						formatter: ({ dataIndex }) => formatCompactIDR(items[dataIndex].nilai_pengalihan)
					},
					itemStyle: {
						color: ({ dataIndex }) => items[dataIndex].key === 'UNASSIGNED' ? '#ffca28' : '#2363bf',
						borderRadius: [6, 6, 0, 0]
					},
					data: items.map((s) => s.nilai_pengalihan)
				}
			]
		};
	});

	const maxPpatShare = $derived(
		Math.max(...(scopedBreakdowns?.byPpat.map((p) => p.share_pct) ?? [1]), 1)
	);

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
	<title>Ikhtisar PKD — SIPPAT 734</title>
</svelte:head>

{#if summary && scopedBreakdowns}
	<div class="title-row">
		<div>
			<h1>Ikhtisar laporan PPAT</h1>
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
		<select class="control-select num" bind:value={selectedYear} aria-label="Tahun laporan">
			<option value={2026}>Tahun 2026</option>
			<option value={2025}>Tahun 2025</option>
		</select>

		<select
			class="control-select"
			value={selectedMonth ?? ''}
			onchange={(e) => {
				const v = (e.currentTarget as HTMLSelectElement).value;
				selectedMonth = v === '' ? null : Number(v);
			}}
			aria-label="Bulan laporan"
		>
			<option value="">Seluruh bulan (YTD)</option>
			{#each MONTH_NAMES_ID as mName, idx (mName)}
				<option value={idx + 1}>{mName}</option>
			{/each}
		</select>

		<SectionFilter selected={selectedSection} onchange={(ids) => { selectedSection = ids; }} />

		<span class="scope-spacer"></span>
		<span class="stamp">Diperbarui {formatDateTimeID(summary.last_updated_at)}</span>
	</div>

	<div class="kpi-strip">
		<a class="kpi-cell" href={detailUrl(filter, 'nilai')}>
			<div class="kpi-label">Nilai pengalihan</div>
			<div class="kpi-value lead num">{formatCompactIDR(summary.total_nilai_pengalihan)}</div>
			<div class="kpi-sub">Total NJOP {formatCompactIDR(summary.total_njop)}</div>
		</a>
		<a class="kpi-cell" href={detailUrl(filter, 'setoran')}>
			<div class="kpi-label">Total setoran NTPN</div>
			<div class="kpi-value num">{formatCompactIDR(summary.total_setoran)}</div>
			<div class="kpi-sub">{formatInt(summary.total_akta)} akta aktif</div>
		</a>
		<a class="kpi-cell" href={detailUrl(filter, 'kepatuhan')}>
			<div class="kpi-label">Kepatuhan PPAT</div>
			<div class="kpi-value num">
				{summary.ppat_reported_scoped}<span style="color: var(--muted); font-size: 18px;">/{summary.ppat_total_scoped}</span>
			</div>
			<div class="kpi-sub">PPAT aktif melapor</div>
		</a>
		<a class="kpi-cell" href={detailUrl({ ...filter, anomaly_type: 'ALL_ANOMALY' })}>
			<div class="kpi-label">Anomali pajak</div>
			<div class="kpi-value num" style="color: {summary.total_anomalies > 0 ? 'var(--negative)' : 'var(--text)'};">
				{formatInt(summary.total_anomalies)}
			</div>
			<div class="kpi-sub">{summary.anomaly_below_njop} &lt; NJOP · {summary.anomaly_missing_ntpn} tanpa NTPN</div>
		</a>
		<a href="/pkd/ppat?status=UNASSIGNED" class="kpi-cell">
			<div class="kpi-label">Belum ditugaskan</div>
			<div
				class="kpi-value num"
				style="color: {summary.ppat_unassigned_count > 0 ? 'var(--warning)' : 'var(--text)'};"
			>
				{formatInt(summary.ppat_unassigned_count)}
			</div>
			<div class="kpi-sub">Semua seksi · Atur →</div>
		</a>
	</div>

	<div class="app-grid" style="margin-bottom: var(--gap);">
		<section class="panel" style="grid-column: span 7;">
			<div class="panel-header">
				<div>
					<h2>Nilai pengalihan per seksi</h2>
					<div class="panel-meta">{selectedSection.length ? summary.scope_label : 'Seluruh Seksi Pengawasan'} · {summary.period_label}</div>
				</div>
			</div>
			{#if sectionItems.length}
				<EChart
					option={sectionChartOption}
					onSelect={({ dataIndex }) => {
						const key = sectionItems[dataIndex].key;
						goto(detailUrl({ ...filter, section_ids: [key === 'UNASSIGNED' ? key : Number(key)] }, 'nilai'));
					}}
					height={252}
					ariaLabel="Distribusi nilai pengalihan antar Seksi Pengawasan"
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
				<span class="panel-meta">{summary.period_label}</span>
			</div>

			{#if scopedBreakdowns.byPpat.length === 0}
				<div class="empty-box">Belum ada transaksi PPAT pada periode ini.</div>
			{:else}
				<div class="share-list">
					{#each scopedBreakdowns.byPpat.slice(0, 5) as item (item.key)}
						<a class="share-row" href={detailUrl({ ...filter, ppat_id: Number(item.key) })}>
							<div
								class="share-fill"
								style="width: {Math.max(4, Math.round((item.share_pct / maxPpatShare) * 100))}%;"
							></div>
							<span style="font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title={item.label}>
								{item.label}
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
				<span class="panel-meta">Total setoran: {formatIDR(summary.total_setoran)}</span>
				<a href={`/pkd/ppat?section=${selectedSection.join(',')}`} class="btn-link">Daftar PPAT →</a>
			</div>
		</section>
	</div>

	<ComplianceMatrix
		rows={complianceRows}
		year={selectedYear}
		{selectedMonth}
		showSection={true}
		onSelectCell={(ppat_id, month) => goto(detailUrl({ ...filter, ppat_id, month }))}
	/>
{/if}
