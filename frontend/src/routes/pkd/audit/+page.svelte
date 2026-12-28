<script lang="ts">
	import { appService } from '$lib/api/store.svelte';
	import { formatDateTimeID, formatInt } from '$lib/format';

	let search = $state('');
	let actionFilter = $state('');
	let roleFilter = $state('');

	const distinctActions = $derived(
		Array.from(new Set(appService.db.audit_logs.map((a) => a.action))).sort()
	);

	const filteredLogs = $derived.by(() => {
		const q = search.trim().toLowerCase();
		return appService.db.audit_logs.filter((log) => {
			if (actionFilter && log.action !== actionFilter) return false;
			if (roleFilter && log.user_role !== roleFilter) return false;
			if (q) {
				const hay = `${log.user_name} ${log.action} ${log.summary} ${log.target_id} ${log.ip_address}`.toLowerCase();
				if (!hay.includes(q)) return false;
			}
			return true;
		});
	});
</script>

<svelte:head>
	<title>Log Audit Sistem — SIPPAT 734</title>
</svelte:head>

<div class="title-row">
	<div>
		<h1>Log audit</h1>
		<p class="title-sub">Riwayat akses, unggahan, revisi, penugasan PPAT, ekspor data, dan unduhan berkas asli.</p>
	</div>
	<span class="stamp num">{formatInt(filteredLogs.length)} entri tercatat</span>
</div>

<div class="scope-bar">
	<input
		type="search"
		class="control-input"
		style="width: min(320px, 100%);"
		placeholder="Cari pegawai, aksi, target, atau ringkasan..."
		bind:value={search}
		aria-label="Cari log audit"
	/>

	<select class="control-select" bind:value={actionFilter} aria-label="Filter jenis aksi">
		<option value="">Semua jenis aksi</option>
		{#each distinctActions as act (act)}
			<option value={act}>{act}</option>
		{/each}
	</select>

	<select class="control-select" bind:value={roleFilter} aria-label="Filter peran">
		<option value="">Semua peran</option>
		<option value="PKD">PKD</option>
		<option value="PELAYANAN">PELAYANAN</option>
		<option value="PENGAWASAN">PENGAWASAN</option>
	</select>
</div>

<section class="panel">
	{#if filteredLogs.length === 0}
		<div class="empty-box">Tidak ditemukan catatan audit yang sesuai dengan filter.</div>
	{:else}
		<div class="table-wrap">
			<table class="data-table">
				<thead>
					<tr>
						<th>Waktu Kejadian</th>
						<th>Pegawai & Peran</th>
						<th>Kode Aksi</th>
						<th>Objek Target</th>
						<th>Rincian Aktivitas</th>
						<th>IP Intranet</th>
					</tr>
				</thead>
				<tbody>
					{#each filteredLogs as log (log.id)}
						<tr>
							<td class="num" style="white-space: nowrap;">{formatDateTimeID(log.created_at)}</td>
							<td>
								<span style="font-weight: 500;">{log.user_name}</span>
								<span class="cell-sub">{log.user_role}</span>
							</td>
							<td><span class="pill mono-id">{log.action}</span></td>
							<td class="mono-id">{log.target_type} #{log.target_id}</td>
							<td>{log.summary}</td>
							<td class="mono-id" style="color: var(--muted);">{log.ip_address}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</section>
