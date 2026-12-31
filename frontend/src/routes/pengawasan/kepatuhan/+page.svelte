<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { appService } from '$lib/api/store.svelte';
	import { detailUrl, readIntList, readSections } from '$lib/dashboard';
	import { MONTH_SHORT_ID, periodLabel } from '$lib/format';

	onMount(() => {
		if (appService.isLiveApi && appService.currentUser) {
			appService.hydrateFromBackend();
		}
	});

	const params = $derived(page.url.searchParams);
	const year = $derived(Number(params.get('year')) || new Date().getFullYear());
	const months = $derived(readIntList(params, 'months', 'month'));
	const month = $derived(months.length === 1 ? months[0] : null);
	const ppatList = $derived(readIntList(params, 'ppats', 'ppat'));
	const ppat = $derived(ppatList.length === 1 ? ppatList[0] : null);
	const pkd = $derived(appService.currentUser?.role === 'PKD');
	const sections = $derived(pkd ? readSections(params) : []);
	const periodText = $derived(
		months.length > 1
			? `${MONTH_SHORT_ID[Math.min(...months) - 1]}–${MONTH_SHORT_ID[Math.max(...months) - 1]} ${year}`
			: periodLabel(month, year)
	);
	let liveRows = $state<import('$lib/types').ComplianceRow[]>([]);
	let complianceSeq = 0;

	$effect(() => {
		if (!appService.isLiveApi || !appService.currentUser) return;
		const seq = ++complianceSeq;
		appService
			.fetchCompliance(year, sections, ppatList)
			.then((res) => {
				if (seq === complianceSeq) liveRows = res;
			})
			.catch(() => null);
	});

	const rows = $derived(
		!appService.currentUser
			? []
			: (appService.isLiveApi
					? liveRows
					: appService.getComplianceMatrix(year, sections, ppat)
				)
					.filter((r) => !ppatList.length || ppatList.includes(r.ppat_id))
					.map((row) => {
						const reports = row.months.filter(
							(m) => (!months.length || months.includes(m.month)) && m.status !== 'MISSING'
						);
						return {
							...row,
							reported: reports.length > 0,
							count: reports.reduce((n, m) => n + m.akta_count, 0)
						};
					})
	);
	const reported = $derived(rows.filter((row) => row.reported).length);
	let status = $state('all');
	const visible = $derived(rows.filter((row) => status === 'all' || row.reported === (status === 'reported')));
</script>

<svelte:head><title>Kepatuhan PPAT — SIPPAT 734</title></svelte:head>

<div class="title-row">
	<div>
		<h1>Kepatuhan PPAT</h1>
		<p class="title-sub">{periodText} · {reported} dari {rows.length} PPAT aktif sudah melapor</p>
	</div>
	<div style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap;">
		<select class="control-select" aria-label="Status pelaporan" bind:value={status}>
			<option value="all">Semua PPAT ({rows.length})</option>
			<option value="reported">Sudah lapor ({reported})</option>
			<option value="missing">Belum lapor ({rows.length - reported})</option>
		</select>
		{#if appService.isLiveApi}
			<button
				type="button"
				class="btn btn-primary"
				disabled={rows.length === 0}
				onclick={() => appService.downloadComplianceExcel(year, sections, ppatList)}
			>
				Ekspor Excel
			</button>
		{/if}
	</div>
</div>
<section class="panel">
	{#if visible.length}
		<div class="table-wrap">
			<table class="data-table">
				<thead><tr><th>PPAT / Notaris</th><th>Seksi</th><th>Status</th><th class="num-col">Akta</th></tr></thead>
				<tbody>
					{#each visible as row (row.ppat_id)}
						<tr>
							<td>{row.nama_notaris}<span class="cell-sub mono-id">{row.nik_notaris}</span></td>
							<td>{row.section_name ?? 'Tanpa seksi'}</td>
							<td><span class={row.reported ? 'pill pos' : 'pill warn'}>
								{row.reported ? 'Sudah lapor' : 'Belum lapor'}
							</span></td>
							<td class="num-col">
								{#if row.count}
									<a class="btn-link" href={detailUrl({ year, month, section_ids: sections, ppat_id: row.ppat_id })}>{row.count} akta →</a>
								{:else}—{/if}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{:else}
		<div class="empty-box">Tidak ada PPAT yang sesuai dengan filter.</div>
	{/if}
</section>
