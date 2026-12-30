<script lang="ts">
	import { onMount } from 'svelte';
	import SectionFilter from '$lib/components/SectionFilter.svelte';
	import type { ARRecord, SectionKey } from '$lib/types';
	import { readSections } from '$lib/dashboard';
	import { page } from '$app/state';
	import { appService } from '$lib/api/store.svelte';
	import { formatDateTimeID, formatIDR, formatInt } from '$lib/format';
	import type { PPATAssignmentHistory, PPATRecord, PPATStatus } from '$lib/types';

	let statusTab = $state<'ALL' | 'UNASSIGNED' | 'ASSIGNED' | 'INACTIVE'>(
		page.url.searchParams.get('status') === 'UNASSIGNED' ? 'UNASSIGNED' : 'ALL'
	);
	let search = $state('');
	let sectionFilter = $state<SectionKey[]>(readSections(page.url.searchParams));
	let selectedIds = $state<number[]>([]);
	let noticeMsg = $state('');
	let errorMsg = $state('');

	// Modals
	let arList = $state<ARRecord[]>([]);
	let kabupatenFilter = $state('');
	let showCreateModal = $state(false);
	let newNik = $state('');
	let newNama = $state('');
	let newWilayah = $state('Kab. Tanah Bumbu');
	let newKabupaten = $state('Kab. Tanah Bumbu');
	let newSectionId = $state<number | null>(2);
	let newArId = $state<number | null>(null);

	let editPpat = $state<PPATRecord | null>(null);
	let editNama = $state('');
	let editWilayah = $state('');
	let editKabupaten = $state('');
	let editStatus = $state<PPATStatus>('ASSIGNED');

	let assignTargetIds = $state<number[]>([]);
	let assignSectionId = $state<number | null>(2);
	let assignArId = $state<number | null>(null);
	let assignKabupaten = $state('');
	let assignReason = $state('');

	onMount(() => {
		if (appService.isLiveApi) {
			appService.fetchArList().then((rows) => (arList = rows)).catch(() => null);
		}
	});

	let historyPpat = $state<PPATRecord | null>(null);
	let historyItems = $state<PPATAssignmentHistory[]>([]);

	const pengawasanSections = $derived(
		appService.db.sections.filter((s) => s.section_type === 'PENGAWASAN' && s.is_active)
	);
	const assignArOptions = $derived(
		assignSectionId ? arList.filter((a) => a.section_id === assignSectionId) : []
	);
	const createArOptions = $derived(
		newSectionId ? arList.filter((a) => a.section_id === newSectionId) : []
	);

	const unassignedTotal = $derived(
		appService.db.ppats.filter((p) => p.status === 'UNASSIGNED').length
	);

	const filteredPpats = $derived.by(() => {
		const q = search.trim().toLowerCase();
		return appService.db.ppats.filter((p) => {
			if (statusTab !== 'ALL' && p.status !== statusTab) return false;
			if (kabupatenFilter && (p.kabupaten ?? '') !== kabupatenFilter) return false;
			if (sectionFilter.length && !sectionFilter.includes(p.assigned_section_id ?? 'UNASSIGNED')) return false;
			if (q) {
				const hay = `${p.nik_notaris} ${p.nama_notaris} ${p.wilayah_kerja} ${p.kabupaten ?? ''} ${p.assigned_ar_name ?? ''} ${p.assigned_section_name ?? ''}`.toLowerCase();
				if (!hay.includes(q)) return false;
			}
			return true;
		});
	});

	function toggleSelectAll(checked: boolean) {
		selectedIds = checked ? filteredPpats.map((p) => p.id) : [];
	}

	function toggleSelectOne(id: number, checked: boolean) {
		if (checked) {
			selectedIds = Array.from(new Set([...selectedIds, id]));
		} else {
			selectedIds = selectedIds.filter((x) => x !== id);
		}
	}

	function openAssignModal(ids: number[], currentSectionId: number | null = null, currentArId: number | null = null, currentKab = '') {
		errorMsg = '';
		assignTargetIds = ids;
		assignSectionId = currentSectionId ?? pengawasanSections[0]?.id ?? null;
		assignArId = currentArId;
		assignKabupaten = currentKab;
		assignReason = '';
	}

	async function submitAssignment(e: SubmitEvent) {
		e.preventDefault();
		errorMsg = '';
		try {
			await appService.assignPpatsToSection(assignTargetIds, assignSectionId, assignReason, {
				assigned_ar_id: assignArId,
				kabupaten: assignKabupaten || null
			});
			const targetName =
				pengawasanSections.find((s) => s.id === assignSectionId)?.name ?? 'Belum ditugaskan';
			noticeMsg = `${assignTargetIds.length} PPAT berhasil ditempatkan ke ${targetName}.`;
			assignTargetIds = [];
			selectedIds = [];
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal menyimpan penugasan.';
		}
	}

	async function submitCreatePpat(e: SubmitEvent) {
		e.preventDefault();
		errorMsg = '';
		try {
			const created = await appService.createPpat({
				nik_notaris: newNik,
				nama_notaris: newNama,
				wilayah_kerja: newKabupaten || newWilayah,
				kabupaten: newKabupaten || null,
				assigned_section_id: newSectionId,
				assigned_ar_id: newArId
			});
			noticeMsg = `Master PPAT "${created.nama_notaris}" (NIK ${created.nik_notaris}) berhasil ditambahkan.`;
			showCreateModal = false;
			newNik = '';
			newNama = '';
			newArId = null;
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal menambah Master PPAT.';
		}
	}

	function openEditModal(p: PPATRecord) {
		errorMsg = '';
		editPpat = p;
		editNama = p.nama_notaris;
		editWilayah = p.wilayah_kerja;
		editKabupaten = p.kabupaten ?? '';
		editStatus = p.status;
	}

	async function submitEditPpat(e: SubmitEvent) {
		e.preventDefault();
		if (!editPpat) return;
		errorMsg = '';
		try {
			const updated = await appService.updatePpat(editPpat.id, {
				nama_notaris: editNama,
				wilayah_kerja: editKabupaten || editWilayah,
				kabupaten: editKabupaten || null,
				status: editStatus
			});
			noticeMsg = `Master PPAT "${updated.nama_notaris}" berhasil diperbarui.`;
			editPpat = null;
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal memperbarui PPAT.';
		}
	}

	function openHistoryModal(p: PPATRecord) {
		historyPpat = p;
		historyItems = appService.getPpatHistory(p.id);
	}
</script>

<svelte:head>
	<title>Master Data PPAT & Penugasan — SIPPAT 734</title>
</svelte:head>

<div class="title-row">
	<div>
		<h1>Penugasan PPAT</h1>
		<p class="title-sub">Kelola NIK notaris dan tetapkan satu Seksi Pengawasan untuk setiap PPAT.</p>
	</div>
	<div class="title-actions">
		{#if selectedIds.length > 0}
			<button
				type="button"
				class="btn"
				onclick={() => openAssignModal(selectedIds)}
			>
				Tugaskan {selectedIds.length} PPAT terpilih
			</button>
		{/if}
		<button
			type="button"
			class="btn btn-primary"
			onclick={() => {
				errorMsg = '';
				showCreateModal = true;
			}}
		>
			Tambah PPAT
		</button>
	</div>
</div>

{#if noticeMsg}
	<div
		role="status"
		style="padding: 10px 14px; border-radius: var(--radius-card); background: var(--pill-positive-bg); color: var(--pill-positive-ink); margin-bottom: var(--gap); font-size: 13px;"
	>
		{noticeMsg}
	</div>
{/if}

<div class="underline-tabs" role="tablist" aria-label="Filter status PPAT">
	<button
		type="button"
		role="tab"
		class="underline-tab"
		aria-selected={statusTab === 'ALL'}
		onclick={() => (statusTab = 'ALL')}
	>
		Semua PPAT ({appService.db.ppats.length})
	</button>
	<button
		type="button"
		role="tab"
		class="underline-tab"
		aria-selected={statusTab === 'UNASSIGNED'}
		onclick={() => (statusTab = 'UNASSIGNED')}
	>
		Belum ditugaskan ({unassignedTotal})
	</button>
	<button
		type="button"
		role="tab"
		class="underline-tab"
		aria-selected={statusTab === 'ASSIGNED'}
		onclick={() => (statusTab = 'ASSIGNED')}
	>
		Sudah ditugaskan ({appService.db.ppats.filter((p) => p.status === 'ASSIGNED').length})
	</button>
	<button
		type="button"
		role="tab"
		class="underline-tab"
		aria-selected={statusTab === 'INACTIVE'}
		onclick={() => (statusTab = 'INACTIVE')}
	>
		Nonaktif ({appService.db.ppats.filter((p) => p.status === 'INACTIVE').length})
	</button>
</div>

<div class="scope-bar">
	<input
		type="search"
		class="control-input"
		style="width: min(300px, 100%);"
		placeholder="Cari NIK Notaris atau Nama PPAT..."
		bind:value={search}
		aria-label="Cari Master PPAT"
	/>

	<SectionFilter selected={sectionFilter} onchange={(ids) => { sectionFilter = ids; selectedIds = []; }} />

	<select class="control-select" aria-label="Filter Kabupaten" bind:value={kabupatenFilter}>
		<option value="">Semua Kabupaten</option>
		<option value="Kab. Tanah Bumbu">Kab. Tanah Bumbu</option>
		<option value="Kab. Kotabaru">Kab. Kotabaru</option>
	</select>
</div>

<section class="panel">
	{#if filteredPpats.length === 0}
		<div class="empty-box">Tidak ditemukan data PPAT pada filter yang dipilih.</div>
	{:else}
		<div class="table-wrap">
			<table class="data-table">
				<thead>
					<tr>
						<th style="width: 36px;">
							<input
								type="checkbox"
								checked={filteredPpats.length > 0 && selectedIds.length === filteredPpats.length}
								onchange={(e) => toggleSelectAll((e.currentTarget as HTMLInputElement).checked)}
								aria-label="Pilih semua PPAT pada daftar"
							/>
						</th>
						<th>NIK Notaris</th>
						<th>Nama PPAT / Notaris</th>
						<th>Kabupaten</th>
						<th>Seksi &amp; AR</th>
						<th class="num-col">Volume &amp; Akta YTD</th>
						<th>Status</th>
						<th style="text-align: right;">Tindakan</th>
					</tr>
				</thead>
				<tbody>
					{#each filteredPpats as p (p.id)}
						<tr>
							<td>
								<input
									type="checkbox"
									checked={selectedIds.includes(p.id)}
									onchange={(e) =>
										toggleSelectOne(p.id, (e.currentTarget as HTMLInputElement).checked)}
									aria-label="Pilih {p.nama_notaris}"
								/>
							</td>
							<td class="mono-id" style="font-weight: 500;">{p.nik_notaris}</td>
							<td>
								<span style="font-weight: 500;">{p.nama_notaris}</span>
								<span class="cell-sub">
									{p.wilayah_kerja}
									{#if p.auto_created}
										· Otomatis dari Excel
									{/if}
								</span>
							</td>
							<td>
								{#if p.kabupaten}
									<span class="pill">{p.kabupaten}</span>
								{:else}
									<span style="color: var(--muted);">—</span>
								{/if}
							</td>
							<td>
								<span>{p.assigned_section_name ?? '—'}</span>
								{#if p.assigned_ar_name}
									<span class="cell-sub">AR: {p.assigned_ar_name}</span>
								{/if}
							</td>
							<td class="num-col">
								<span style="font-weight: 500;">{formatIDR(p.total_nilai_ytd)}</span>
								<span class="cell-sub num">
									{formatInt(p.total_akta_ytd)} akta · akhir {p.last_reported_period ?? '—'}
								</span>
							</td>
							<td>
								{#if p.status === 'UNASSIGNED'}
									<span class="pill warn">Belum ditugaskan</span>
								{:else if p.status === 'ASSIGNED'}
									<span class="pill pos">Aktif</span>
								{:else}
									<span class="pill">Nonaktif</span>
								{/if}
							</td>
							<td style="text-align: right; white-space: nowrap;">
								<button
									type="button"
									class="btn-link"
									style="margin-right: 10px;"
									onclick={() => openAssignModal([p.id], p.assigned_section_id, p.assigned_ar_id ?? null, p.kabupaten ?? '')}
								>
									{p.assigned_section_id ? 'Pindah seksi / AR' : 'Tugaskan seksi / AR'}
								</button>
								<button
									type="button"
									class="btn-link"
									style="margin-right: 10px;"
									onclick={() => openHistoryModal(p)}
								>
									Riwayat
								</button>
								<button type="button" class="btn-link" onclick={() => openEditModal(p)}>
									Ubah
								</button>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</section>

<!-- MODAL ASSIGN / REASSIGN SEKSI PENGAWASAN -->
{#if assignTargetIds.length > 0}
	<div
		class="modal-backdrop"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget) assignTargetIds = [];
		}}
	>
		<div class="modal-dialog" role="dialog" aria-modal="true" aria-label="Penugasan Seksi / AR">
			<h2 style="font-size: 18px; font-weight: 600; margin-bottom: 6px;">
				Penugasan Seksi / AR ({assignTargetIds.length} PPAT)
			</h2>
			<p style="font-size: 13px; color: var(--muted); margin-bottom: 16px;">
				Seluruh transaksi aktif dan arsip PPAT terkait akan langsung masuk ke ruang lingkup Seksi Pengawasan tujuan.
			</p>

			{#if errorMsg}
				<div style="padding: 10px 12px; border-radius: var(--radius-control); background: var(--pill-negative-bg); color: var(--pill-negative-ink); font-size: 13px; margin-bottom: 14px;">
					{errorMsg}
				</div>
			{/if}

			<form onsubmit={submitAssignment} style="display: grid; gap: 16px;">
				<div class="form-field">
					<label for="assign-sec">Seksi Pengawasan tujuan</label>
					<select
						id="assign-sec"
						class="form-input"
						value={assignSectionId ?? ''}
						onchange={(e) => {
							const v = (e.currentTarget as HTMLSelectElement).value;
							assignSectionId = v === '' ? null : Number(v);
							const curAr = arList.find((a) => a.id === assignArId);
							if (!assignSectionId || curAr?.section_id !== assignSectionId) assignArId = null;
						}}
					>
						{#each pengawasanSections as sec (sec.id)}
							<option value={sec.id}>{sec.name} ({sec.code})</option>
						{/each}
						<option value="">— Lepas penugasan (Belum ditugaskan) —</option>
					</select>
				</div>

				<div class="form-field">
					<label for="assign-ar">Account Representative (AR)</label>
					<select
						id="assign-ar"
						class="form-input"
						disabled={!assignSectionId}
						value={assignArId ?? ''}
						onchange={(e) => {
							const v = (e.currentTarget as HTMLSelectElement).value;
							assignArId = v === '' ? null : Number(v);
						}}
					>
						<option value="">
							{#if !assignSectionId}
								— Pilih Seksi Pengawasan dulu —
							{:else if assignArOptions.length === 0}
								— Tidak ada AR di seksi ini —
							{:else}
								— Tanpa AR / kosongkan —
							{/if}
						</option>
						{#each assignArOptions as ar (ar.id)}
							<option value={ar.id}>{ar.nama}{ar.nip ? ` (${ar.nip})` : ''}</option>
						{/each}
					</select>
				</div>

				<div class="form-field">
					<label for="assign-kab">Wilayah Kabupaten</label>
					<select id="assign-kab" class="form-input" bind:value={assignKabupaten}>
						<option value="">— Tidak diubah / kosong —</option>
						<option value="Kab. Tanah Bumbu">Kab. Tanah Bumbu</option>
						<option value="Kab. Kotabaru">Kab. Kotabaru</option>
					</select>
				</div>

				<div class="form-field">
					<label for="assign-reason">Alasan / dasar penugasan</label>
					<input
						id="assign-reason"
						class="form-input"
						type="text"
						required
						placeholder="Mis. Penetapan wilayah kerja Kecamatan Simpang Empat 2026"
						bind:value={assignReason}
					/>
				</div>

				<div style="display: flex; justify-content: flex-end; gap: 8px;">
					<button type="button" class="btn" onclick={() => (assignTargetIds = [])}>Batal</button>
					<button type="submit" class="btn btn-primary">Simpan penugasan</button>
				</div>
			</form>
		</div>
	</div>
{/if}

<!-- MODAL CREATE MASTER PPAT -->
{#if showCreateModal}
	<div
		class="modal-backdrop"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget) showCreateModal = false;
		}}
	>
		<div class="modal-dialog" role="dialog" aria-modal="true" aria-label="Tambah PPAT">
			<h2 style="font-size: 18px; font-weight: 600; margin-bottom: 16px;">Tambah PPAT Baru</h2>

			{#if errorMsg}
				<div style="padding: 10px 12px; border-radius: var(--radius-control); background: var(--pill-negative-bg); color: var(--pill-negative-ink); font-size: 13px; margin-bottom: 14px;">
					{errorMsg}
				</div>
			{/if}

			<form onsubmit={submitCreatePpat} style="display: grid; gap: 16px;">
				<div class="form-field">
					<label for="create-nik">NIK Notaris (tepat 16 digit angka)</label>
					<input
						id="create-nik"
						class="form-input mono-id"
						type="text"
						maxlength="16"
						required
						placeholder="631001xxxxxxxxxx"
						bind:value={newNik}
					/>
				</div>
				<div class="form-field">
					<label for="create-nama">Nama lengkap PPAT / Notaris</label>
					<input
						id="create-nama"
						class="form-input"
						type="text"
						required
						placeholder="Contoh: Muhammad Hendri, S.H., M.Kn."
						bind:value={newNama}
					/>
				</div>
				<div class="form-field">
					<label for="create-wilayah">Wilayah kerja</label>
					<input id="create-wilayah" class="form-input" type="text" bind:value={newWilayah} />
				</div>
				<div class="form-field">
					<label for="create-kab">Kabupaten</label>
					<select id="create-kab" class="form-input" bind:value={newKabupaten}>
						<option value="Kab. Tanah Bumbu">Kab. Tanah Bumbu</option>
						<option value="Kab. Kotabaru">Kab. Kotabaru</option>
					</select>
				</div>
				<div class="form-field">
					<label for="create-sec">Penempatan Seksi Pengawasan awal</label>
					<select
						id="create-sec"
						class="form-input"
						value={newSectionId ?? ''}
						onchange={(e) => {
							const v = (e.currentTarget as HTMLSelectElement).value;
							newSectionId = v === '' ? null : Number(v);
							const curAr = arList.find((a) => a.id === newArId);
							if (!newSectionId || curAr?.section_id !== newSectionId) newArId = null;
						}}
					>
						<option value="">Belum ditugaskan</option>
						{#each pengawasanSections as sec (sec.id)}
							<option value={sec.id}>{sec.name}</option>
						{/each}
					</select>
				</div>
				<div class="form-field">
					<label for="create-ar">Account Representative (AR)</label>
					<select
						id="create-ar"
						class="form-input"
						disabled={!newSectionId}
						value={newArId ?? ''}
						onchange={(e) => {
							const v = (e.currentTarget as HTMLSelectElement).value;
							newArId = v === '' ? null : Number(v);
						}}
					>
						<option value="">
							{#if !newSectionId}
								— Pilih Seksi Pengawasan dulu —
							{:else if createArOptions.length === 0}
								— Tidak ada AR di seksi ini —
							{:else}
								— Belum ditentukan —
							{/if}
						</option>
						{#each createArOptions as ar (ar.id)}
							<option value={ar.id}>{ar.nama}{ar.nip ? ` (${ar.nip})` : ''}</option>
						{/each}
					</select>
				</div>

				<div style="display: flex; justify-content: flex-end; gap: 8px;">
					<button type="button" class="btn" onclick={() => (showCreateModal = false)}>Batal</button>
					<button type="submit" class="btn btn-primary">Simpan Master PPAT</button>
				</div>
			</form>
		</div>
	</div>
{/if}

<!-- MODAL EDIT MASTER PPAT -->
{#if editPpat}
	<div
		class="modal-backdrop"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget) editPpat = null;
		}}
	>
		<div class="modal-dialog" role="dialog" aria-modal="true" aria-label="Ubah Master PPAT">
			<h2 style="font-size: 18px; font-weight: 600; margin-bottom: 4px;">Ubah Master PPAT</h2>
			<div class="panel-meta mono-id" style="margin-bottom: 16px;">NIK {editPpat.nik_notaris}</div>

			{#if errorMsg}
				<div style="padding: 10px 12px; border-radius: var(--radius-control); background: var(--pill-negative-bg); color: var(--pill-negative-ink); font-size: 13px; margin-bottom: 14px;">
					{errorMsg}
				</div>
			{/if}

			<form onsubmit={submitEditPpat} style="display: grid; gap: 16px;">
				<div class="form-field">
					<label for="ed-nama">Nama lengkap PPAT / Notaris</label>
					<input id="ed-nama" class="form-input" type="text" required bind:value={editNama} />
				</div>
				<div class="form-field">
					<label for="ed-wilayah">Wilayah kerja</label>
					<input id="ed-wilayah" class="form-input" type="text" bind:value={editWilayah} />
				</div>
				<div class="form-field">
					<label for="ed-kab">Kabupaten</label>
					<select id="ed-kab" class="form-input" bind:value={editKabupaten}>
						<option value="">— Kosong —</option>
						<option value="Kab. Tanah Bumbu">Kab. Tanah Bumbu</option>
						<option value="Kab. Kotabaru">Kab. Kotabaru</option>
					</select>
				</div>
				<div style="font-size: 12px; color: var(--muted); padding: 8px 10px; border-radius: var(--radius-control); background: var(--raised);">
					Untuk mengganti Seksi Pengawasan atau AR, gunakan tombol <strong>Pindah seksi / AR</strong>.
				</div>
				<div class="form-field">
					<label for="ed-status">Status keaktifan</label>
					<select id="ed-status" class="form-input" bind:value={editStatus}>
						<option value="ASSIGNED">Aktif (ditugaskan)</option>
						<option value="UNASSIGNED">Belum ditugaskan</option>
						<option value="INACTIVE">Nonaktif (Pensiun / Pindah Wilayah)</option>
					</select>
				</div>
				<div style="display: flex; justify-content: flex-end; gap: 8px;">
					<button type="button" class="btn" onclick={() => (editPpat = null)}>Batal</button>
					<button type="submit" class="btn btn-primary">Simpan perubahan</button>
				</div>
			</form>
		</div>
	</div>
{/if}

<!-- MODAL ASSIGNMENT HISTORY -->
{#if historyPpat}
	<div
		class="modal-backdrop"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget) historyPpat = null;
		}}
	>
		<div class="modal-dialog" role="dialog" aria-modal="true" aria-label="Riwayat penugasan PPAT">
			<div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 16px;">
				<div>
					<h2 style="font-size: 18px; font-weight: 600;">Riwayat perpindahan Seksi Pengawasan</h2>
					<div class="panel-meta">{historyPpat.nama_notaris} (<span class="mono-id">{historyPpat.nik_notaris}</span>)</div>
				</div>
				<button type="button" class="btn" onclick={() => (historyPpat = null)}>Tutup</button>
			</div>

			{#if historyItems.length === 0}
				<div class="empty-box">Belum ada riwayat perpindahan Seksi Pengawasan untuk PPAT ini.</div>
			{:else}
				<div style="display: grid; gap: 10px;">
					{#each historyItems as h (h.id)}
						<div class="panel" style="padding: 12px 14px; background: var(--raised);">
							<div style="font-weight: 500;">
								{h.from_section_name ?? 'Belum ditugaskan'} → {h.to_section_name ?? 'Belum ditugaskan'}
							</div>
							<div style="font-size: 13px; color: var(--text); margin-top: 2px;">{h.reason}</div>
							<div style="font-size: 12px; color: var(--muted); margin-top: 4px;">
								Oleh {h.assigned_by_name} · <span class="num">{formatDateTimeID(h.assigned_at)}</span>
							</div>
						</div>
					{/each}
				</div>
			{/if}
		</div>
	</div>
{/if}
