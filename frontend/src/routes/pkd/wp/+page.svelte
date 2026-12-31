<script lang="ts">
	import { onMount } from 'svelte';
	import { appService } from '$lib/api/store.svelte';
	import MultiSelect from '$lib/components/MultiSelect.svelte';
	import { formatInt } from '$lib/format';
	import type { ARRecord, MultiSelectOption, WPRecord } from '$lib/types';

	let items = $state<WPRecord[]>([]);
	let total = $state(0);
	let pageNum = $state(1);
	let pageSize = 50;
	let search = $state('');
	let sectionFilter = $state<string[]>([]);
	let arFilter = $state<string[]>([]);
	let arList = $state<ARRecord[]>([]);
	let selectedIds = $state<number[]>([]);

	let noticeMsg = $state('');
	let errorMsg = $state('');
	let loading = $state(false);

	// Create/Edit modal
	let showModal = $state(false);
	let editingWpId = $state<number | undefined>(undefined);
	let wNpwp = $state('');
	let wNpwp16 = $state('');
	let wNik = $state('');
	let wNama = $state('');
	let wAlamat = $state('');
	let wKel = $state('');
	let wKec = $state('');
	let wKab = $state('Kab. Tanah Bumbu');
	let wStatusWp = $state('NORMAL');
	let wJenisWp = $state('OP');
	let wSectionId = $state<number | null>(null);
	let wArId = $state<number | null>(null);

	// Bulk assign modal
	let showBulk = $state(false);
	let bulkSectionId = $state<number | null>(null);
	let bulkArId = $state<number | null>(null);

	const pengawasanSections = $derived(
		appService.db.sections.filter((s) => s.section_type === 'PENGAWASAN' && s.is_active)
	);
	const sectionFilterOptions = $derived<MultiSelectOption<string>[]>([
		{ value: 'UNASSIGNED', label: 'Belum di-assign' },
		...pengawasanSections.map((s) => ({ value: String(s.id), label: s.name }))
	]);
	const arFilterOptions = $derived.by<MultiSelectOption<string>[]>(() => {
		const pickedSecIds = sectionFilter
			.filter((v) => v !== 'UNASSIGNED')
			.map((v) => Number(v))
			.filter((n) => Number.isFinite(n));
		const onlyUnassigned = sectionFilter.length === 1 && sectionFilter[0] === 'UNASSIGNED';
		const eligible = onlyUnassigned
			? []
			: pickedSecIds.length > 0
				? arList.filter((a) => a.section_id !== null && pickedSecIds.includes(a.section_id))
				: arList;
		return [
			{ value: 'UNASSIGNED', label: 'Belum ada AR' },
			...eligible.map((a) => ({
				value: String(a.id),
				label: a.nama,
				sublabel: a.section_name ?? (a.nip || undefined)
			}))
		];
	});
	const modalArOptions = $derived(
		wSectionId ? arList.filter((a) => a.section_id === wSectionId) : []
	);
	const bulkArOptions = $derived(
		bulkSectionId ? arList.filter((a) => a.section_id === bulkSectionId) : []
	);

	async function loadData() {
		if (!appService.isLiveApi) return;
		loading = true;
		try {
			const res = await appService.fetchWpList({
				search,
				section_id: sectionFilter.length ? sectionFilter.join(',') : undefined,
				ar_id: arFilter.length ? arFilter.join(',') : undefined,
				page: pageNum,
				page_size: pageSize
			});
			items = res.items;
			total = res.total;
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal memuat Master File WP.';
		} finally {
			loading = false;
		}
	}

	onMount(async () => {
		if (appService.isLiveApi) {
			arList = await appService.fetchArList().catch(() => []);
		}
		await loadData();
	});

	function openCreate() {
		errorMsg = '';
		editingWpId = undefined;
		wNpwp = '';
		wNpwp16 = '';
		wNik = '';
		wNama = '';
		wAlamat = '';
		wKel = '';
		wKec = '';
		wKab = 'Kab. Tanah Bumbu';
		wStatusWp = 'NORMAL';
		wJenisWp = 'OP';
		wSectionId = pengawasanSections[0]?.id ?? null;
		wArId = null;
		showModal = true;
	}

	function openEdit(wp: WPRecord) {
		errorMsg = '';
		editingWpId = wp.id;
		wNpwp = wp.npwp_nik;
		wNpwp16 = wp.npwp16 ?? '';
		wNik = wp.nik ?? '';
		wNama = wp.nama_wp;
		wAlamat = wp.alamat ?? '';
		wKel = wp.kelurahan ?? '';
		wKec = wp.kecamatan ?? '';
		wKab = wp.kabupaten ?? '';
		wStatusWp = wp.status_wp ?? 'NORMAL';
		wJenisWp = wp.jenis_wp ?? 'OP';
		wSectionId = wp.assigned_section_id;
		wArId = wp.assigned_ar_id;
		showModal = true;
	}

	async function submitWp(e: SubmitEvent) {
		e.preventDefault();
		errorMsg = '';
		try {
			await appService.saveWp({
				id: editingWpId,
				npwp_nik: wNpwp,
				npwp16: wNpwp16 || null,
				nik: wNik || null,
				nama_wp: wNama,
				alamat: wAlamat || null,
				kelurahan: wKel || null,
				kecamatan: wKec || null,
				kabupaten: wKab || null,
				status_wp: wStatusWp || null,
				jenis_wp: wJenisWp || null,
				assigned_section_id: wSectionId,
				assigned_ar_id: wArId
			});
			showModal = false;
			noticeMsg = editingWpId ? 'Data WP berhasil diperbarui.' : 'Master WP baru berhasil ditambahkan.';
			await loadData();
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal menyimpan data WP.';
		}
	}

	async function handleDelete(wp: WPRecord) {
		try {
			await appService.deleteWp(wp.id);
			noticeMsg = `WP "${wp.nama_wp}" (${wp.npwp_nik}) dihapus.`;
			selectedIds = selectedIds.filter((id) => id !== wp.id);
			await loadData();
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal menghapus WP.';
		}
	}

	async function downloadTemplateXlsx() {
		errorMsg = '';
		try {
			const fname = await appService.downloadAdminTemplate('wp');
			noticeMsg = `Contoh file diunduh: ${fname}`;
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal mengunduh contoh file Excel.';
		}
	}

	async function exportWpExcel() {
		errorMsg = '';
		try {
			const fname = await appService.downloadAdminExport('wp', {
				search,
				section_id: sectionFilter.length ? sectionFilter.join(',') : undefined,
				ar_id: arFilter.length ? arFilter.join(',') : undefined
			});
			noticeMsg = `Ekspor selesai: ${fname}`;
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal mengekspor Master File WP.';
		}
	}

	const totalPages = $derived(Math.max(1, Math.ceil(total / pageSize)));

	async function handleImport(e: Event) {
		const input = e.currentTarget as HTMLInputElement;
		const file = input.files?.[0];
		input.value = '';
		if (!file) return;
		errorMsg = '';
		try {
			const res = await appService.importWpFile(file);
			const arNote = res.ars_created ? `, ${res.ars_created} AR baru terdaftar otomatis` : '';
			noticeMsg = `Impor selesai: ${res.created} WP baru, ${res.updated} WP diperbarui${arNote}.`;
			pageNum = 1;
			arList = await appService.fetchArList().catch(() => arList);
			await loadData();
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal mengimpor file WP.';
		}
	}

	async function submitBulkAssign(e: SubmitEvent) {
		e.preventDefault();
		errorMsg = '';
		try {
			await appService.bulkAssignWp(selectedIds, bulkSectionId, bulkArId);
			noticeMsg = `${selectedIds.length} Wajib Pajak berhasil di-assign.`;
			selectedIds = [];
			showBulk = false;
			await loadData();
		} catch (err) {
			errorMsg = err instanceof Error ? err.message : 'Gagal menyimpan assign massal.';
		}
	}
</script>

<svelte:head>
	<title>Master Data File WP — SIPPAT 734</title>
</svelte:head>

<div class="title-row">
	<div>
		<h1>Master Data File WP</h1>
		<p class="title-sub">
			Assign Wajib Pajak (NPWP/NIK) ke Seksi Pengawasan dan AR. Akun Pengawasan hanya dapat melihat transaksi akta milik WP yang di-assign ke seksinya.
		</p>
	</div>
	<div class="title-actions">
		{#if selectedIds.length > 0}
			<button type="button" class="btn" onclick={() => { bulkSectionId = pengawasanSections[0]?.id ?? null; bulkArId = null; showBulk = true; }}>
				Assign {selectedIds.length} WP
			</button>
		{/if}
		<button type="button" class="btn" onclick={exportWpExcel} disabled={total === 0}>
			Ekspor Excel
		</button>
		<button type="button" class="btn" onclick={downloadTemplateXlsx}>
			Contoh Excel (.xlsx)
		</button>
		<label class="btn" style="cursor: pointer;">
			Impor Excel / CSV
			<input type="file" accept=".xlsx,.xlsm,.csv" style="display: none;" onchange={handleImport} />
		</label>
		<button type="button" class="btn btn-primary" onclick={openCreate}>+ Tambah WP</button>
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

<div class="scope-bar" style="align-items: flex-end; gap: 12px;">
	<form
		onsubmit={(e) => { e.preventDefault(); pageNum = 1; loadData(); }}
		style="display: grid; gap: 8px; flex: 1; min-width: 280px;"
	>
		<div style="display: flex; gap: 8px; align-items: center; flex-wrap: nowrap;">
			<input
				type="search"
				class="control-input"
				style="width: min(360px, 100%);"
				placeholder="Cari NPWP/NIK, nama WP, kabupaten..."
				bind:value={search}
			/>
			<button type="submit" class="btn">Cari</button>
		</div>
		<div style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap;">
			<MultiSelect
				options={sectionFilterOptions}
				selected={sectionFilter}
				placeholder="Semua Seksi"
				searchPlaceholder="Cari seksi..."
				onchange={(vals) => {
					sectionFilter = vals;
					const allowedAr = new Set(arFilterOptions.map((o) => o.value));
					arFilter = arFilter.filter((id) => allowedAr.has(id));
					pageNum = 1;
					loadData();
				}}
			/>
			<MultiSelect
				options={arFilterOptions}
				selected={arFilter}
				placeholder="Semua AR"
				searchPlaceholder="Cari nama / seksi AR..."
				onchange={(vals) => {
					arFilter = vals;
					pageNum = 1;
					loadData();
				}}
			/>
			{#if sectionFilter.length || arFilter.length || search.trim()}
				<button
					type="button"
					class="btn-link"
					onclick={() => {
						search = '';
						sectionFilter = [];
						arFilter = [];
						pageNum = 1;
						loadData();
					}}
				>
					Reset
				</button>
			{/if}
		</div>
	</form>
	<span class="scope-spacer"></span>
	<span class="stamp num">{formatInt(total)} WP terdaftar</span>
</div>

<section class="panel">
	{#if loading}
		<div class="empty-box">Memuat data Wajib Pajak…</div>
	{:else if items.length === 0}
		<div class="empty-box">
			Belum ada data Wajib Pajak. Impor langsung file Excel/CSV DJP (kolom:
			<code class="mono-id">NPWP, NPWP16, NOMOR_IDENTITAS_AKTA, NAMA_WP, ALAMAT, KELURAHAN, KECAMATAN, KOTA, STATUS_WP, JENIS_WP, NIP_AR, NAMA_AR</code>).
		</div>
	{:else}
		<div class="table-wrap">
			<table class="data-table">
				<thead>
					<tr>
						<th style="width: 36px;">
							<input
								type="checkbox"
								checked={items.length > 0 && selectedIds.length === items.length}
								onchange={(e) => {
									selectedIds = e.currentTarget.checked ? items.map((w) => w.id) : [];
								}}
								aria-label="Pilih semua WP"
							/>
						</th>
						<th>NPWP / NPWP16 / NIK</th>
						<th>Nama Wajib Pajak</th>
						<th>Status / Jenis</th>
						<th>Kota / Kabupaten</th>
						<th>Seksi &amp; AR</th>
						<th style="text-align: right;">Tindakan</th>
					</tr>
				</thead>
				<tbody>
					{#each items as wp (wp.id)}
						<tr>
							<td>
								<input
									type="checkbox"
									checked={selectedIds.includes(wp.id)}
									onchange={(e) => {
										selectedIds = e.currentTarget.checked
											? Array.from(new Set([...selectedIds, wp.id]))
											: selectedIds.filter((id) => id !== wp.id);
									}}
									aria-label="Pilih {wp.nama_wp}"
								/>
							</td>
							<td class="mono-id" style="font-weight: 500;">
								{wp.npwp_nik}
								{#if wp.npwp16 && wp.npwp16 !== wp.npwp_nik}
									<span class="cell-sub mono-id">16: {wp.npwp16}</span>
								{/if}
								{#if wp.nik && wp.nik !== wp.npwp_nik && wp.nik !== wp.npwp16}
									<span class="cell-sub mono-id">NIK: {wp.nik}</span>
								{/if}
							</td>
							<td>
								<span style="font-weight: 500;">{wp.nama_wp}</span>
								{#if wp.alamat || wp.kelurahan || wp.kecamatan}
									<span class="cell-sub">{[wp.alamat, wp.kelurahan, wp.kecamatan].filter(Boolean).join(', ')}</span>
								{/if}
							</td>
							<td>
								{#if wp.status_wp}
									<span class={wp.status_wp.toUpperCase() === 'NORMAL' ? 'pill pos' : 'pill warn'}>{wp.status_wp}</span>
								{/if}
								{#if wp.jenis_wp}
									<span class="cell-sub">{wp.jenis_wp}</span>
								{/if}
							</td>
							<td>{wp.kabupaten ?? '—'}</td>
							<td>
								{#if wp.assigned_section_name}
									<span>{wp.assigned_section_name}</span>
								{:else}
									<span class="pill warn">Belum ada seksi</span>
								{/if}
								{#if wp.assigned_ar_name}
									<span class="cell-sub">AR: {wp.assigned_ar_name}{wp.nip_ar_raw ? ` (${wp.nip_ar_raw})` : ''}</span>
								{/if}
							</td>
							<td style="text-align: right; white-space: nowrap;">
								<button type="button" class="btn-link" style="margin-right: 12px;" onclick={() => openEdit(wp)}>Ubah / Assign</button>
								<button type="button" class="btn-link" style="color: var(--negative);" onclick={() => handleDelete(wp)}>Hapus</button>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
		{#if total > pageSize}
			<div style="display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 16px; border-top: 1px solid var(--rule); flex-wrap: wrap; font-size: 13px; color: var(--muted);">
				<span class="num">
					Menampilkan {formatInt((pageNum - 1) * pageSize + 1)}–{formatInt(Math.min(pageNum * pageSize, total))} dari {formatInt(total)} WP
				</span>
				<div style="display: flex; align-items: center; gap: 8px;">
					<button
						type="button"
						class="btn"
						style="height: 32px; padding: 0 12px; font-size: 12px;"
						disabled={pageNum <= 1 || loading}
						onclick={() => { pageNum -= 1; selectedIds = []; loadData(); }}
					>
						← Sebelumnya
					</button>
					<span class="num" style="font-weight: 500; color: var(--text);">
						Hal. {pageNum} / {totalPages}
					</span>
					<button
						type="button"
						class="btn"
						style="height: 32px; padding: 0 12px; font-size: 12px;"
						disabled={pageNum >= totalPages || loading}
						onclick={() => { pageNum += 1; selectedIds = []; loadData(); }}
					>
						Berikutnya →
					</button>
				</div>
			</div>
		{/if}
	{/if}
</section>

{#if showModal}
	<div
		class="modal-backdrop"
		role="presentation"
		onclick={(e) => { if (e.target === e.currentTarget) showModal = false; }}
		onkeydown={(e) => { if (e.key === 'Escape') showModal = false; }}
	>
		<div class="modal-dialog" role="dialog" aria-modal="true" aria-label={editingWpId ? 'Ubah / Assign WP' : 'Tambah Wajib Pajak'}>
			<form onsubmit={submitWp}>
				<div class="modal-head">
					<div class="modal-head-text">
						<h2 class="modal-title">{editingWpId ? 'Ubah / Assign WP' : 'Tambah Wajib Pajak'}</h2>
						<div class="modal-sub">Data identitas, domisili, dan penempatan pengawasan Wajib Pajak.</div>
					</div>
					<button type="button" class="modal-close" aria-label="Tutup dialog" onclick={() => (showModal = false)}>
						<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
							<path d="M18 6 6 18M6 6l12 12" stroke-linecap="round" />
						</svg>
					</button>
				</div>

				<div class="modal-body">
					<div class="form-field">
						<label for="wp-npwp">NPWP (15 digit)</label>
						<input id="wp-npwp" class="form-input mono-id" type="text" required disabled={Boolean(editingWpId)} bind:value={wNpwp} />
					</div>
					<div class="modal-grid-2">
						<div class="form-field">
							<label for="wp-npwp16">NPWP16</label>
							<input id="wp-npwp16" class="form-input mono-id" type="text" bind:value={wNpwp16} />
						</div>
						<div class="form-field">
							<label for="wp-nik">NIK / No. Identitas Akta</label>
							<input id="wp-nik" class="form-input mono-id" type="text" bind:value={wNik} />
						</div>
					</div>
					<div class="form-field">
						<label for="wp-nama">Nama Wajib Pajak</label>
						<input id="wp-nama" class="form-input" type="text" required bind:value={wNama} />
					</div>
					<div class="modal-grid-2">
						<div class="form-field">
							<label for="wp-status">Status WP</label>
							<input id="wp-status" class="form-input" type="text" placeholder="NORMAL / NON EFEKTIF" bind:value={wStatusWp} />
						</div>
						<div class="form-field">
							<label for="wp-jenis">Jenis WP</label>
							<input id="wp-jenis" class="form-input" type="text" placeholder="OP / BADAN" bind:value={wJenisWp} />
						</div>
					</div>
					<div class="form-field">
						<label for="wp-alamat">Alamat (opsional)</label>
						<input id="wp-alamat" class="form-input" type="text" bind:value={wAlamat} />
					</div>
					<div class="modal-grid-2">
						<div class="form-field">
							<label for="wp-kel">Kelurahan</label>
							<input id="wp-kel" class="form-input" type="text" bind:value={wKel} />
						</div>
						<div class="form-field">
							<label for="wp-kec">Kecamatan</label>
							<input id="wp-kec" class="form-input" type="text" bind:value={wKec} />
						</div>
					</div>
					<div class="form-field">
						<label for="wp-kab">Kabupaten</label>
						<select id="wp-kab" class="form-input" bind:value={wKab}>
							<option value="">— Pilih —</option>
							<option value="Kab. Tanah Bumbu">Kab. Tanah Bumbu</option>
							<option value="Kab. Kotabaru">Kab. Kotabaru</option>
							<option value="Lainnya">Lainnya</option>
						</select>
					</div>
					<div class="modal-section-label">Penempatan pengawasan</div>
					<div class="modal-grid-2">
						<div class="form-field">
							<label for="wp-sec">Seksi Pengawasan</label>
							<select
								id="wp-sec"
								class="form-input"
								value={wSectionId ?? ''}
								onchange={(e) => {
									const v = (e.currentTarget as HTMLSelectElement).value;
									wSectionId = v === '' ? null : Number(v);
									const ar = arList.find((a) => a.id === wArId);
									if (!wSectionId || ar?.section_id !== wSectionId) wArId = null;
								}}
							>
								<option value="">— Belum di-assign —</option>
								{#each pengawasanSections as sec (sec.id)}
									<option value={sec.id}>{sec.name}</option>
								{/each}
							</select>
						</div>
						<div class="form-field">
							<label for="wp-ar">Account Representative (AR)</label>
							<select
								id="wp-ar"
								class="form-input"
								disabled={!wSectionId}
								value={wArId ?? ''}
								onchange={(e) => {
									const v = (e.currentTarget as HTMLSelectElement).value;
									wArId = v === '' ? null : Number(v);
								}}
							>
								<option value="">
									{#if !wSectionId}
										— Pilih Seksi dulu —
									{:else if modalArOptions.length === 0}
										— Tidak ada AR —
									{:else}
										— Belum ditentukan —
									{/if}
								</option>
								{#each modalArOptions as ar (ar.id)}
									<option value={ar.id}>{ar.nama}{ar.nip ? ` (${ar.nip})` : ''}</option>
								{/each}
							</select>
						</div>
					</div>
				</div>

				<div class="modal-foot">
					<button type="button" class="btn" onclick={() => (showModal = false)}>Batal</button>
					<button type="submit" class="btn btn-primary">Simpan WP</button>
				</div>
			</form>
		</div>
	</div>
{/if}

{#if showBulk}
	<div
		class="modal-backdrop"
		role="presentation"
		onclick={(e) => { if (e.target === e.currentTarget) showBulk = false; }}
		onkeydown={(e) => { if (e.key === 'Escape') showBulk = false; }}
	>
		<div class="modal-dialog" style="width: min(460px, 100%);" role="dialog" aria-modal="true" aria-label="Assign massal Wajib Pajak">
			<form onsubmit={submitBulkAssign}>
				<div class="modal-head">
					<div class="modal-head-text">
						<div class="modal-title-row">
							<h2 class="modal-title">Assign Wajib Pajak</h2>
							<span class="modal-id-tag">{selectedIds.length} WP</span>
						</div>
						<div class="modal-sub">Tetapkan Seksi Pengawasan dan AR tujuan untuk seluruh WP terpilih.</div>
					</div>
					<button type="button" class="modal-close" aria-label="Tutup dialog" onclick={() => (showBulk = false)}>
						<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
							<path d="M18 6 6 18M6 6l12 12" stroke-linecap="round" />
						</svg>
					</button>
				</div>

				<div class="modal-body">
					<div class="form-field">
						<label for="bwp-sec">Seksi Pengawasan</label>
						<select
							id="bwp-sec"
							class="form-input"
							value={bulkSectionId ?? ''}
							onchange={(e) => {
								const v = (e.currentTarget as HTMLSelectElement).value;
								bulkSectionId = v === '' ? null : Number(v);
								const ar = arList.find((a) => a.id === bulkArId);
								if (!bulkSectionId || ar?.section_id !== bulkSectionId) bulkArId = null;
							}}
						>
							<option value="">— Lepas penugasan —</option>
							{#each pengawasanSections as sec (sec.id)}
								<option value={sec.id}>{sec.name}</option>
							{/each}
						</select>
					</div>
					<div class="form-field">
						<label for="bwp-ar">AR tujuan</label>
						<select
							id="bwp-ar"
							class="form-input"
							disabled={!bulkSectionId}
							value={bulkArId ?? ''}
							onchange={(e) => {
								const v = (e.currentTarget as HTMLSelectElement).value;
								bulkArId = v === '' ? null : Number(v);
							}}
						>
							<option value="">
								{#if !bulkSectionId}
									— Pilih Seksi Pengawasan dulu —
								{:else if bulkArOptions.length === 0}
									— Tidak ada AR di seksi ini —
								{:else}
									— Kosongkan AR —
								{/if}
							</option>
							{#each bulkArOptions as ar (ar.id)}
								<option value={ar.id}>{ar.nama}{ar.nip ? ` (${ar.nip})` : ''}</option>
							{/each}
						</select>
					</div>
				</div>

				<div class="modal-foot">
					<button type="button" class="btn" onclick={() => (showBulk = false)}>Batal</button>
					<button type="submit" class="btn btn-primary">Simpan assign</button>
				</div>
			</form>
		</div>
	</div>
{/if}
