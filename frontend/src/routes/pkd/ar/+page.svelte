<script lang="ts">
	import { onMount } from 'svelte';
	import { appService } from '$lib/api/store.svelte';
	import { formatInt } from '$lib/format';
	import type { ARRecord } from '$lib/types';

	let arList = $state<ARRecord[]>([]);
	let search = $state('');
	let sectionFilter = $state('');
	let statusFilter = $state('');
	let loading = $state(false);
	let noticeMsg = $state('');
	let errorMsg = $state('');

	// Create/Edit modal state
	let showModal = $state(false);
	let editingArId = $state<number | undefined>(undefined);
	let arNama = $state('');
	let arNip = $state('');
	let arSectionId = $state<number | null>(null);
	let arUserId = $state<number | null>(null);
	let arActive = $state(true);

	const pengawasanSections = $derived(
		appService.db.sections.filter((s) => s.section_type === 'PENGAWASAN' && s.is_active)
	);

	const filtered = $derived.by(() => {
		const q = search.trim().toLowerCase();
		return arList.filter((ar) => {
			if (sectionFilter === 'NONE' && ar.section_id !== null) return false;
			if (sectionFilter && sectionFilter !== 'NONE' && String(ar.section_id ?? '') !== sectionFilter) return false;
			if (statusFilter === 'ACTIVE' && !ar.is_active) return false;
			if (statusFilter === 'INACTIVE' && ar.is_active) return false;
			if (q) {
				const hay = `${ar.id} ${ar.nama} ${ar.nip ?? ''} ${ar.section_name ?? ''} ${ar.user_username ?? ''}`.toLowerCase();
				if (!hay.includes(q)) return false;
			}
			return true;
		});
	});

	async function loadData() {
		if (!appService.isLiveApi) return;
		loading = true;
		try {
			arList = await appService.fetchArList();
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal memuat Master File AR.';
		} finally {
			loading = false;
		}
	}

	onMount(() => {
		loadData();
	});

	function openCreate() {
		errorMsg = '';
		editingArId = undefined;
		arNama = '';
		arNip = '';
		arSectionId = pengawasanSections[0]?.id ?? null;
		arUserId = null;
		arActive = true;
		showModal = true;
	}

	function openEdit(ar: ARRecord) {
		errorMsg = '';
		editingArId = ar.id;
		arNama = ar.nama;
		arNip = ar.nip ?? '';
		arSectionId = ar.section_id;
		arUserId = ar.user_id ?? null;
		arActive = ar.is_active;
		showModal = true;
	}

	async function submitAr(e: SubmitEvent) {
		e.preventDefault();
		errorMsg = '';
		try {
			await appService.saveAr({
				id: editingArId,
				nama: arNama,
				nip: arNip || null,
				section_id: arSectionId,
				user_id: arUserId,
				is_active: arActive
			});
			showModal = false;
			noticeMsg = editingArId ? 'Data AR berhasil diperbarui.' : 'Master AR baru berhasil ditambahkan.';
			await loadData();
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal menyimpan data AR.';
		}
	}

	async function handleDelete(ar: ARRecord) {
		if (!confirm(`Hapus AR "${ar.nama}"? Relasi AR pada PPAT/WP terkait akan dikosongkan.`)) return;
		errorMsg = '';
		try {
			await appService.deleteAr(ar.id);
			noticeMsg = `AR "${ar.nama}" berhasil dihapus.`;
			await loadData();
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal menghapus AR.';
		}
	}

	async function handleImport(e: Event) {
		const input = e.currentTarget as HTMLInputElement;
		const file = input.files?.[0];
		input.value = '';
		if (!file) return;
		errorMsg = '';
		try {
			const res = await appService.importArFile(file);
			const skipNote = res.skipped ? `, ${res.skipped} dilewati` : '';
			noticeMsg = `Impor selesai: ${res.created} AR baru, ${res.updated} diperbarui${skipNote}.`;
			await loadData();
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal mengimpor file AR.';
		}
	}

	async function downloadTemplateXlsx() {
		errorMsg = '';
		try {
			const fname = await appService.downloadAdminTemplate('ar');
			noticeMsg = `Contoh file diunduh: ${fname}`;
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal mengunduh contoh file Excel.';
		}
	}

	async function exportArExcel() {
		errorMsg = '';
		try {
			const fname = await appService.downloadAdminExport('ar');
			noticeMsg = `Ekspor selesai: ${fname}`;
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal mengekspor Master File AR.';
		}
	}
</script>

<svelte:head>
	<title>Master File AR — SIPPAT 734</title>
</svelte:head>

<div class="title-row">
	<div>
		<h1>Master File AR</h1>
		<p class="title-sub">
			Kelola data Account Representative (ID, Nama, Seksi, NIP, dan tautan akun user opsional). Bisa impor CSV / Excel dan edit langsung.
		</p>
	</div>
	<div class="title-actions">
		<button type="button" class="btn" onclick={exportArExcel} disabled={arList.length === 0}>
			Ekspor Excel
		</button>
		<button type="button" class="btn" onclick={downloadTemplateXlsx}>
			Contoh Excel (.xlsx)
		</button>
		<label class="btn" style="cursor: pointer;">
			Impor Excel / CSV
			<input type="file" accept=".xlsx,.xlsm,.csv" style="display: none;" onchange={handleImport} />
		</label>
		<button type="button" class="btn btn-primary" onclick={openCreate}>+ Tambah AR</button>
	</div>
</div>

{#if noticeMsg}
	<div role="status" style="padding: 10px 14px; border-radius: var(--radius-card); background: var(--pill-positive-bg); color: var(--pill-positive-ink); margin-bottom: var(--gap); font-size: 13px;">
		{noticeMsg}
	</div>
{/if}

{#if errorMsg}
	<div role="alert" style="padding: 10px 14px; border-radius: var(--radius-card); background: var(--pill-negative-bg); color: var(--pill-negative-ink); margin-bottom: var(--gap); font-size: 13px;">
		{errorMsg}
	</div>
{/if}

<div class="scope-bar">
	<input
		type="search"
		class="control-input"
		style="width: min(300px, 100%);"
		placeholder="Cari nama, NIP, seksi, atau akun user..."
		bind:value={search}
		aria-label="Cari Master AR"
	/>
	<select class="control-select" aria-label="Filter seksi" bind:value={sectionFilter}>
		<option value="">Semua Seksi</option>
		<option value="NONE">Belum ada seksi</option>
		{#each pengawasanSections as sec (sec.id)}
			<option value={String(sec.id)}>{sec.name}</option>
		{/each}
	</select>
	<select class="control-select" aria-label="Filter status" bind:value={statusFilter}>
		<option value="">Semua Status</option>
		<option value="ACTIVE">Aktif</option>
		<option value="INACTIVE">Nonaktif</option>
	</select>
	<span class="scope-spacer"></span>
	<span class="stamp num">{formatInt(filtered.length)} dari {formatInt(arList.length)} AR</span>
</div>

<section class="panel">
	{#if loading}
		<div class="empty-box">Memuat data Account Representative…</div>
	{:else if filtered.length === 0}
		<div class="empty-box">
			Belum ada data AR yang cocok. Klik <strong>+ Tambah AR</strong> atau impor CSV / Excel dengan header:
			<code class="mono-id">nip, nama, section_code, username, is_active</code>.
		</div>
	{:else}
		<div class="table-wrap">
			<table class="data-table">
				<thead>
					<tr>
						<th style="width: 68px;">ID</th>
						<th>Nama AR</th>
						<th>Seksi</th>
						<th>NIP</th>
						<th>Akun User</th>
						<th>Status</th>
						<th style="text-align: right;">Tindakan</th>
					</tr>
				</thead>
				<tbody>
					{#each filtered as ar (ar.id)}
						<tr>
							<td class="mono-id" style="color: var(--muted);">#{ar.id}</td>
							<td style="font-weight: 500;">{ar.nama}</td>
							<td>{ar.section_name ?? '—'}</td>
							<td class="mono-id">{ar.nip ?? '—'}</td>
							<td>
								{#if ar.user_username}
									<span class="mono-id" style="font-weight: 500;">{ar.user_username}</span>
									{#if ar.user_full_name && ar.user_full_name !== ar.nama}
										<span class="cell-sub">{ar.user_full_name}</span>
									{/if}
								{:else}
									<span style="color: var(--muted);">Belum tertaut</span>
								{/if}
							</td>
							<td>
								{#if ar.is_active}
									<span class="pill pos">Aktif</span>
								{:else}
									<span class="pill">Nonaktif</span>
								{/if}
							</td>
							<td style="text-align: right; white-space: nowrap;">
								<button type="button" class="btn-link" style="margin-right: 12px;" onclick={() => openEdit(ar)}>Edit</button>
								<button type="button" class="btn-link" style="color: var(--negative);" onclick={() => handleDelete(ar)}>Hapus</button>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</section>

{#if showModal}
	<div
		class="modal-backdrop"
		role="presentation"
		onclick={(e) => { if (e.target === e.currentTarget) showModal = false; }}
		onkeydown={(e) => { if (e.key === 'Escape') showModal = false; }}
	>
		<div class="modal-dialog" style="width: min(500px, 100%);" role="dialog" aria-modal="true" aria-label={editingArId ? 'Edit Data AR' : 'Tambah Account Representative'}>
			<form onsubmit={submitAr}>
				<div class="modal-head">
					<div class="modal-head-text">
						<div class="modal-title-row">
							<h2 class="modal-title">{editingArId ? 'Edit Data AR' : 'Tambah AR Baru'}</h2>
							{#if editingArId}
								<span class="modal-id-tag">#{editingArId}</span>
							{/if}
						</div>
						<div class="modal-sub">Kelola identitas Account Representative, penempatan seksi, dan tautan akun.</div>
					</div>
					<button type="button" class="modal-close" aria-label="Tutup dialog" onclick={() => (showModal = false)}>
						<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
							<path d="M18 6 6 18M6 6l12 12" stroke-linecap="round" />
						</svg>
					</button>
				</div>

				<div class="modal-body">
					{#if errorMsg}
						<div role="alert" class="modal-alert">{errorMsg}</div>
					{/if}
					<div class="form-field">
						<label for="mar-nama">Nama lengkap AR</label>
						<input id="mar-nama" class="form-input" type="text" required placeholder="Contoh: Budi Hartono, S.E." bind:value={arNama} />
					</div>
					<div class="form-field">
						<label for="mar-nip">NIP <span style="color: var(--muted); font-weight: 400;">(opsional)</span></label>
						<input id="mar-nip" class="form-input mono-id" type="text" placeholder="18 digit NIP" bind:value={arNip} />
					</div>
					<div class="form-field">
						<label for="mar-sec">Seksi Pengawasan</label>
						<select
							id="mar-sec"
							class="form-input"
							value={arSectionId ?? ''}
							onchange={(e) => {
								const v = (e.currentTarget as HTMLSelectElement).value;
								arSectionId = v === '' ? null : Number(v);
							}}
						>
							<option value="">— Pilih seksi —</option>
							{#each pengawasanSections as sec (sec.id)}
								<option value={sec.id}>{sec.name} ({sec.code})</option>
							{/each}
						</select>
					</div>
					<div class="form-field">
						<label for="mar-user">Tautkan ke akun user <span style="color: var(--muted); font-weight: 400;">(opsional)</span></label>
						<select
							id="mar-user"
							class="form-input"
							value={arUserId ?? ''}
							onchange={(e) => {
								const v = (e.currentTarget as HTMLSelectElement).value;
								arUserId = v === '' ? null : Number(v);
								const u = appService.db.users.find((x) => x.id === arUserId);
								if (u) {
									if (!arNama.trim()) arNama = u.full_name;
									if (!arNip.trim() && u.nip) arNip = u.nip;
									if (u.section_id) arSectionId = u.section_id;
								}
							}}
						>
							<option value="">— Belum punya akun / tidak ditautkan —</option>
							{#each appService.db.users as u (u.id)}
								<option value={u.id}>{u.username} — {u.full_name} ({u.role})</option>
							{/each}
						</select>
					</div>
					<label class="toggle-card">
						<span class="toggle-card-copy">
							<span class="toggle-card-title">Status AR aktif</span>
							<span class="toggle-card-sub">AR aktif dapat dipilih saat penugasan PPAT dan Wajib Pajak.</span>
						</span>
						<input class="toggle-switch" type="checkbox" bind:checked={arActive} />
					</label>
				</div>

				<div class="modal-foot">
					<button type="button" class="btn" onclick={() => (showModal = false)}>Batal</button>
					<button type="submit" class="btn btn-primary">Simpan AR</button>
				</div>
			</form>
		</div>
	</div>
{/if}
