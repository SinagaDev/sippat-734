<script lang="ts">
	import { onMount } from 'svelte';
	import { appService } from '$lib/api/store.svelte';
	import { formatDateTimeID, formatInt } from '$lib/format';
	import type { ARRecord, Section, SectionType, UserAccount, UserRole } from '$lib/types';

	let activeTab = $state<'users' | 'sections' | 'ar'>('users');
	let infoMsg = $state('');
	let errMsg = $state('');

	// AR master state
	let arList = $state<ARRecord[]>([]);
	let showArModal = $state(false);
	let editingArId = $state<number | undefined>(undefined);
	let arNama = $state('');
	let arNip = $state('');
	let arSectionId = $state<number | null>(null);
	let arUserId = $state<number | null>(null);
	let arActive = $state(true);

	async function reloadAr() {
		if (!appService.isLiveApi) return;
		arList = await appService.fetchArList().catch(() => []);
	}

	onMount(() => {
		reloadAr();
	});

	function openNewAr() {
		errMsg = '';
		editingArId = undefined;
		arNama = '';
		arNip = '';
		arSectionId = appService.db.sections.find((s) => s.section_type === 'PENGAWASAN')?.id ?? null;
		arUserId = null;
		arActive = true;
		showArModal = true;
	}

	function openEditAr(ar: ARRecord) {
		errMsg = '';
		editingArId = ar.id;
		arNama = ar.nama;
		arNip = ar.nip ?? '';
		arSectionId = ar.section_id;
		arUserId = ar.user_id ?? null;
		arActive = ar.is_active;
		showArModal = true;
	}

	async function submitAr(e: SubmitEvent) {
		e.preventDefault();
		errMsg = '';
		try {
			await appService.saveAr({
				id: editingArId,
				nama: arNama,
				nip: arNip || null,
				section_id: arSectionId,
				user_id: arUserId,
				is_active: arActive
			});
			await reloadAr();
			infoMsg = editingArId ? 'Data AR berhasil diperbarui.' : 'Data AR baru berhasil ditambahkan.';
			showArModal = false;
		} catch (err) {
			errMsg = err instanceof Error ? err.message : 'Gagal menyimpan data AR.';
		}
	}

	async function handleDeleteAr(ar: ARRecord) {
		try {
			await appService.deleteAr(ar.id);
			await reloadAr();
			infoMsg = `AR "${ar.nama}" berhasil dihapus.`;
		} catch (err) {
			errMsg = err instanceof Error ? err.message : 'Gagal menghapus AR.';
		}
	}

	// User modal state
	let showUserModal = $state(false);
	let editingUserId = $state<number | undefined>(undefined);
	let uUsername = $state('');
	let uFullName = $state('');
	let uNip = $state('');
	let uRole = $state<UserRole>('PENGAWASAN');
	let uSectionId = $state<number | null>(2);
	let uPassword = $state('');
	let uActive = $state(true);
	let uSelectedArId = $state<number | null>(null);

	const selectableArOptions = $derived(
		arList.filter((ar) => !ar.user_id || ar.user_id === editingUserId)
	);

	function handleSelectPegawaiAr(rawVal: string) {
		const id = rawVal === '' ? null : Number(rawVal);
		uSelectedArId = id;
		if (!id) return;
		const ar = arList.find((a) => a.id === id);
		if (!ar) return;
		uFullName = ar.nama;
		uNip = ar.nip ?? '';
		if (ar.section_id) uSectionId = ar.section_id;
		uRole = 'PENGAWASAN';
		if (!editingUserId && !uUsername.trim()) {
			const slug = ar.nama.split(',')[0].toLowerCase().replace(/[^a-z0-9]+/g, '.').replace(/^\.+|\.+$/g, '').slice(0, 24);
			if (slug) uUsername = slug;
		}
	}

	// Password modal state
	let passwordTarget = $state<UserAccount | null>(null);
	let pwNew = $state('');
	let pwConfirm = $state('');
	let pwErr = $state('');

	// Delete modal state
	let deleteTarget = $state<UserAccount | null>(null);
	let deleteErr = $state('');
	let deleteBusy = $state(false);

	// Section modal state
	let showSecModal = $state(false);
	let editingSecId = $state<number | undefined>(undefined);
	let sCode = $state('');
	let sName = $state('');
	let sType = $state<SectionType>('PENGAWASAN');
	let sActive = $state(true);

	function openNewUser() {
		errMsg = '';
		editingUserId = undefined;
		uSelectedArId = null;
		uUsername = '';
		uFullName = '';
		uNip = '';
		uRole = 'PENGAWASAN';
		uSectionId = appService.db.sections.find((s) => s.section_type === 'PENGAWASAN')?.id ?? 2;
		uPassword = '';
		uActive = true;
		showUserModal = true;
	}

	function openEditUser(u: UserAccount) {
		errMsg = '';
		editingUserId = u.id;
		const linkedAr = arList.find((a) => a.user_id === u.id);
		uSelectedArId = linkedAr?.id ?? null;
		uUsername = u.username;
		uFullName = linkedAr?.nama ?? u.full_name;
		uNip = linkedAr?.nip ?? u.nip ?? '';
		uRole = u.role;
		uSectionId = u.section_id;
		uPassword = '';
		uActive = u.is_active;
		showUserModal = true;
	}

	async function submitUser(e: SubmitEvent) {
		e.preventDefault();
		errMsg = '';
		if (uPassword.trim() && uPassword.trim().length < 6) {
			errMsg = 'Kata sandi minimal 6 karakter.';
			return;
		}
		try {
			const savedUser = await appService.saveUser({
				id: editingUserId,
				username: uUsername,
				full_name: uFullName,
				nip: uNip,
				role: uRole,
				section_id: uSectionId,
				password: uPassword,
				is_active: uActive
			});
			if (appService.isLiveApi && savedUser) {
				const prevAr = arList.find((a) => a.user_id === savedUser.id);
				if (prevAr && prevAr.id !== uSelectedArId) {
					await appService.saveAr({
						id: prevAr.id,
						nama: prevAr.nama,
						nip: prevAr.nip,
						section_id: prevAr.section_id,
						user_id: null,
						is_active: prevAr.is_active
					});
				}
				if (uSelectedArId) {
					const picked = arList.find((a) => a.id === uSelectedArId);
					if (picked && picked.user_id !== savedUser.id) {
						await appService.saveAr({
							id: picked.id,
							nama: picked.nama,
							nip: picked.nip,
							section_id: picked.section_id,
							user_id: savedUser.id,
							is_active: picked.is_active
						});
					}
				}
				await reloadAr();
			}
			infoMsg = editingUserId
				? `Akun & role pegawai "${uUsername}" berhasil diperbarui.`
				: `Akun pegawai "${uUsername}" berhasil ditambahkan.`;
			showUserModal = false;
		} catch (err) {
			errMsg = err instanceof Error ? err.message : 'Gagal menyimpan akun pegawai.';
		}
	}

	function openPasswordModal(u: UserAccount) {
		pwTargetReset();
		passwordTarget = u;
	}

	function pwTargetReset() {
		pwNew = '';
		pwConfirm = '';
		pwErr = '';
	}

	async function submitPasswordReset(e: SubmitEvent) {
		e.preventDefault();
		if (!passwordTarget) return;
		pwErr = '';
		if (pwNew.trim().length < 6) {
			pwErr = 'Kata sandi baru minimal 6 karakter.';
			return;
		}
		if (pwNew !== pwConfirm) {
			pwErr = 'Konfirmasi kata sandi tidak sama.';
			return;
		}
		try {
			await appService.saveUser({
				id: passwordTarget.id,
				username: passwordTarget.username,
				full_name: passwordTarget.full_name,
				nip: passwordTarget.nip ?? '',
				role: passwordTarget.role,
				section_id: passwordTarget.section_id,
				password: pwNew.trim(),
				is_active: passwordTarget.is_active
			});
			infoMsg = `Kata sandi akun "${passwordTarget.username}" berhasil diubah.`;
			passwordTarget = null;
		} catch (err) {
			pwErr = err instanceof Error ? err.message : 'Gagal mengubah kata sandi.';
		}
	}

	function openDeleteModal(u: UserAccount) {
		deleteErr = '';
		deleteTarget = u;
	}

	async function confirmDeleteUser() {
		if (!deleteTarget) return;
		deleteErr = '';
		deleteBusy = true;
		try {
			const uname = deleteTarget.username;
			await appService.deleteUser(deleteTarget.id);
			infoMsg = `Akun pegawai "${uname}" berhasil dihapus permanen.`;
			deleteTarget = null;
		} catch (err) {
			deleteErr = err instanceof Error ? err.message : 'Gagal menghapus akun pegawai.';
		} finally {
			deleteBusy = false;
		}
	}

	async function deactivateInsteadOfDelete() {
		if (!deleteTarget) return;
		deleteErr = '';
		deleteBusy = true;
		try {
			const target = deleteTarget;
			await appService.saveUser({
				id: target.id,
				username: target.username,
				full_name: target.full_name,
				nip: target.nip ?? '',
				role: target.role,
				section_id: target.section_id,
				is_active: false
			});
			infoMsg = `Akun pegawai "${target.username}" berhasil dinonaktifkan (riwayat audit tetap terjaga).`;
			deleteTarget = null;
		} catch (err) {
			deleteErr = err instanceof Error ? err.message : 'Gagal menonaktifkan akun pegawai.';
		} finally {
			deleteBusy = false;
		}
	}

	function openNewSection() {
		errMsg = '';
		editingSecId = undefined;
		sCode = '';
		sName = '';
		sType = 'PENGAWASAN';
		sActive = true;
		showSecModal = true;
	}

	function openEditSection(sec: Section) {
		errMsg = '';
		editingSecId = sec.id;
		sCode = sec.code;
		sName = sec.name;
		sType = sec.section_type;
		sActive = sec.is_active;
		showSecModal = true;
	}

	function countPpatForSection(sectionId: number): number {
		return appService.db.ppats.filter((p) => p.assigned_section_id === sectionId).length;
	}

	function countUserForSection(sectionId: number): number {
		return appService.db.users.filter((u) => u.section_id === sectionId).length;
	}

	async function submitSection(e: SubmitEvent) {
		e.preventDefault();
		errMsg = '';
		try {
			await appService.saveSection({
				id: editingSecId,
				code: sCode,
				name: sName,
				section_type: sType,
				is_active: sActive
			});
			infoMsg = `Data seksi "${sName}" berhasil disimpan.`;
			showSecModal = false;
		} catch (err) {
			errMsg = err instanceof Error ? err.message : 'Gagal menyimpan seksi.';
		}
	}
</script>

<svelte:head>
	<title>Akun — SIPPAT 734</title>
</svelte:head>

<div class="title-row">
	<div>
		<h1>Akun</h1>
		<p class="title-sub">Atur akun login, hak akses, dan penempatan pegawai di KPP Pratama Batulicin.</p>
	</div>
	<div class="title-actions">
		{#if activeTab === 'users'}
			<button type="button" class="btn btn-primary" onclick={openNewUser}>Tambah akun pegawai</button>
		{:else if activeTab === 'sections'}
			<button type="button" class="btn btn-primary" onclick={openNewSection}>Tambah seksi baru</button>
		{:else}
			<button type="button" class="btn btn-primary" onclick={openNewAr}>Tambah AR baru</button>
		{/if}
	</div>
</div>

{#if infoMsg}
	<div
		role="status"
		style="padding: 10px 14px; border-radius: var(--radius-card); background: var(--pill-positive-bg); color: var(--pill-positive-ink); margin-bottom: var(--gap); font-size: 13px;"
	>
		{infoMsg}
	</div>
{/if}

<div class="underline-tabs" role="tablist">
	<button
		type="button"
		role="tab"
		class="underline-tab"
		aria-selected={activeTab === 'users'}
		onclick={() => (activeTab = 'users')}
	>
		Akun pegawai ({appService.db.users.length})
	</button>
	<button
		type="button"
		role="tab"
		class="underline-tab"
		aria-selected={activeTab === 'sections'}
		onclick={() => (activeTab = 'sections')}
	>
		Daftar seksi kantor ({appService.db.sections.length})
	</button>
	<button
		type="button"
		role="tab"
		class="underline-tab"
		aria-selected={activeTab === 'ar'}
		onclick={() => (activeTab = 'ar')}
	>
		Master Data AR ({arList.length})
	</button>
</div>

{#if activeTab === 'users'}
	<section class="panel">
		<div class="table-wrap">
			<table class="data-table">
				<thead>
					<tr>
						<th>Username</th>
						<th>Nama Lengkap & NIP</th>
						<th>Peran RBAC</th>
						<th>Seksi Penempatan</th>
						<th>Login Terakhir</th>
						<th>Status</th>
						<th style="text-align: right;">Tindakan</th>
					</tr>
				</thead>
				<tbody>
					{#each appService.db.users as u (u.id)}
						<tr>
							<td class="mono-id" style="font-weight: 500;">{u.username}</td>
							<td>
								<span style="font-weight: 500;">{u.full_name}</span>
								<span class="cell-sub mono-id">NIP {u.nip ?? '—'}</span>
							</td>
							<td>
								<span class="pill">{u.role}</span>
								{#if u.role === 'PENGAWASAN'}
									{#if arList.some((a) => a.user_id === u.id)}
										<span class="cell-sub" style="color: var(--positive); font-size: 11px;">
											AR: {arList.find((a) => a.user_id === u.id)?.nama}
										</span>
									{:else}
										<span class="pill warn" style="margin-top: 4px; font-size: 10.5px;">
											Belum taut AR (se-seksi)
										</span>
									{/if}
								{/if}
							</td>
							<td>{u.section_name ?? '—'}</td>
							<td class="num">{formatDateTimeID(u.last_login_at)}</td>
							<td>
								{#if u.is_active}
									<span class="pill pos">Aktif</span>
								{:else}
									<span class="pill">Nonaktif</span>
								{/if}
							</td>
							<td style="text-align: right; white-space: nowrap;">
								<button
									type="button"
									class="btn-link"
									style="margin-right: 12px;"
									onclick={() => openEditUser(u)}
								>
									Atur role
								</button>
								<button
									type="button"
									class="btn-link"
									style="margin-right: 12px;"
									onclick={() => openPasswordModal(u)}
								>
									Ubah sandi
								</button>
								{#if u.id !== appService.currentUser?.id}
									<button
										type="button"
										class="btn-link"
										style="color: var(--negative);"
										onclick={() => openDeleteModal(u)}
									>
										Hapus
									</button>
								{/if}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</section>
{:else if activeTab === 'ar'}
	<section class="panel">
		{#if arList.length === 0}
			<div class="empty-box">Belum ada data Account Representative (AR). Klik <strong>Tambah AR baru</strong>.</div>
		{:else}
			<div class="table-wrap">
				<table class="data-table">
					<thead>
						<tr>
							<th style="width: 64px;">ID</th>
							<th>Nama AR</th>
							<th>Seksi</th>
							<th>NIP</th>
							<th>Akun User</th>
							<th>Status</th>
							<th style="text-align: right;">Tindakan</th>
						</tr>
					</thead>
					<tbody>
						{#each arList as ar (ar.id)}
							<tr>
								<td class="mono-id" style="color: var(--muted);">#{ar.id}</td>
								<td style="font-weight: 500;">{ar.nama}</td>
								<td>{ar.section_name ?? '—'}</td>
								<td class="mono-id">{ar.nip ?? '—'}</td>
								<td>
									{#if ar.user_username}
										<span class="mono-id" style="font-weight: 500;">{ar.user_username}</span>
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
									<button type="button" class="btn-link" style="margin-right: 12px;" onclick={() => openEditAr(ar)}>Ubah</button>
									<button type="button" class="btn-link" style="color: var(--negative);" onclick={() => handleDeleteAr(ar)}>Hapus</button>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</section>
{:else}
	<section class="panel">
		<div class="table-wrap">
			<table class="data-table">
				<thead>
					<tr>
						<th>Kode Seksi</th>
						<th>Nama Seksi</th>
						<th>Kategori</th>
						<th class="num-col">PPAT Naungan</th>
						<th class="num-col">Akun Pegawai</th>
						<th>Status</th>
						<th style="text-align: right;">Tindakan</th>
					</tr>
				</thead>
				<tbody>
					{#each appService.db.sections as sec (sec.id)}
						<tr>
							<td class="mono-id" style="font-weight: 500;">{sec.code}</td>
							<td style="font-weight: 500;">{sec.name}</td>
							<td>{sec.section_type}</td>
							<td class="num-col">{sec.section_type === 'PENGAWASAN' ? formatInt(countPpatForSection(sec.id)) : '—'}</td>
							<td class="num-col">{formatInt(countUserForSection(sec.id))}</td>
							<td>
								{#if sec.is_active}
									<span class="pill pos">Aktif</span>
								{:else}
									<span class="pill">Nonaktif</span>
								{/if}
							</td>
							<td style="text-align: right;">
								<button type="button" class="btn-link" onclick={() => openEditSection(sec)}>
									Ubah
								</button>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</section>
{/if}

{#if showUserModal}
	<div
		class="modal-backdrop"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget) showUserModal = false;
		}}
		onkeydown={(e) => {
			if (e.key === 'Escape') showUserModal = false;
		}}
	>
		<div class="modal-dialog" role="dialog" aria-modal="true" aria-label="Form akun pegawai">
			<form onsubmit={submitUser}>
				<div class="modal-head">
					<div class="modal-head-text">
						<div class="modal-title-row">
							<h2 class="modal-title">{editingUserId ? 'Atur Role & Data Pegawai' : 'Tambah Akun Pegawai'}</h2>
							{#if editingUserId}
								<span class="modal-id-tag">{uUsername}</span>
							{/if}
						</div>
						<div class="modal-sub">Tentukan peran akses, seksi penempatan, dan status akun.</div>
					</div>
					<button type="button" class="modal-close" aria-label="Tutup dialog" onclick={() => (showUserModal = false)}>
						<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
							<path d="M18 6 6 18M6 6l12 12" stroke-linecap="round" />
						</svg>
					</button>
				</div>

				<div class="modal-body">
					{#if errMsg}
						<div role="alert" class="modal-alert">{errMsg}</div>
					{/if}

					<div class="form-field">
						<label for="u-ar-pick">Pilih pegawai (dari Master File AR)</label>
						<select
							id="u-ar-pick"
							class="form-input"
							value={uSelectedArId ?? ''}
							onchange={(e) => handleSelectPegawaiAr((e.currentTarget as HTMLSelectElement).value)}
						>
							<option value="">— Pilih pegawai / input manual (Admin/Pelayanan) —</option>
							{#each selectableArOptions as ar (ar.id)}
								<option value={ar.id}>
									{ar.nama}{ar.nip ? ` · ${ar.nip}` : ''}{ar.section_name ? ` (${ar.section_name})` : ''}
								</option>
							{/each}
						</select>
					</div>
					{#if !editingUserId}
						<div class="form-field">
							<label for="u-uname">Username login</label>
							<input id="u-uname" class="form-input mono-id" type="text" required bind:value={uUsername} />
						</div>
					{/if}
					<div class="modal-grid-2">
						<div class="form-field">
							<label for="u-name">
								Nama lengkap
								{#if uSelectedArId}<span style="color: var(--muted); font-size: 11px; font-weight: 400;">(otomatis)</span>{/if}
							</label>
							<input
								id="u-name"
								class="form-input"
								type="text"
								required
								readonly={Boolean(uSelectedArId)}
								style={uSelectedArId ? 'background: var(--raised); color: var(--muted);' : ''}
								bind:value={uFullName}
							/>
						</div>
						<div class="form-field">
							<label for="u-nip">
								NIP <span style="color: var(--muted); font-weight: 400;">(opsional)</span>
							</label>
							<input
								id="u-nip"
								class="form-input mono-id"
								type="text"
								readonly={Boolean(uSelectedArId)}
								style={uSelectedArId ? 'background: var(--raised); color: var(--muted);' : ''}
								bind:value={uNip}
							/>
						</div>
					</div>
					<div class="modal-grid-2">
						<div class="form-field">
							<label for="u-role">Peran aplikasi (RBAC)</label>
							<select id="u-role" class="form-input" bind:value={uRole}>
								<option value="PELAYANAN">PELAYANAN (Unggah & pemetaan Excel)</option>
								<option value="PENGAWASAN">PENGAWASAN (Dashboard & Ekspor)</option>
								<option value="PKD">PKD (Admin, arsip & data PPAT)</option>
							</select>
						</div>
						<div class="form-field">
							<label for="u-sec">Seksi penempatan</label>
							<select
								id="u-sec"
								class="form-input"
								value={uSectionId ?? ''}
								onchange={(e) => {
									const v = (e.currentTarget as HTMLSelectElement).value;
									uSectionId = v === '' ? null : Number(v);
								}}
							>
								<option value="">— Pilih seksi —</option>
								{#each appService.db.sections as sec (sec.id)}
									<option value={sec.id}>{sec.name} ({sec.section_type})</option>
								{/each}
							</select>
						</div>
					</div>
					<div class="form-field">
						<label for="u-pass">
							{editingUserId ? 'Kata sandi baru (kosongkan bila tidak diganti)' : 'Kata sandi awal (min. 6 karakter)'}
						</label>
						<input id="u-pass" class="form-input" type="password" bind:value={uPassword} />
					</div>
					<label class="toggle-card">
						<span class="toggle-card-copy">
							<span class="toggle-card-title">Akun aktif diizinkan masuk</span>
							<span class="toggle-card-sub">Nonaktifkan untuk mencabut akses login tanpa menghapus riwayat.</span>
						</span>
						<input class="toggle-switch" type="checkbox" bind:checked={uActive} />
					</label>
				</div>

				<div class="modal-foot">
					<button type="button" class="btn" onclick={() => (showUserModal = false)}>Batal</button>
					<button type="submit" class="btn btn-primary">Simpan akun</button>
				</div>
			</form>
		</div>
	</div>
{/if}

{#if passwordTarget}
	<div
		class="modal-backdrop"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget) passwordTarget = null;
		}}
		onkeydown={(e) => {
			if (e.key === 'Escape') passwordTarget = null;
		}}
	>
		<div class="modal-dialog" style="width: min(440px, 100%);" role="dialog" aria-modal="true" aria-label="Ubah kata sandi pegawai">
			<form onsubmit={submitPasswordReset}>
				<div class="modal-head">
					<div class="modal-head-text">
						<div class="modal-title-row">
							<h2 class="modal-title">Ubah Kata Sandi</h2>
							<span class="modal-id-tag">{passwordTarget.username}</span>
						</div>
						<div class="modal-sub">{passwordTarget.full_name}</div>
					</div>
					<button type="button" class="modal-close" aria-label="Tutup dialog" onclick={() => (passwordTarget = null)}>
						<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
							<path d="M18 6 6 18M6 6l12 12" stroke-linecap="round" />
						</svg>
					</button>
				</div>

				<div class="modal-body">
					{#if pwErr}
						<div role="alert" class="modal-alert">{pwErr}</div>
					{/if}
					<div class="form-field">
						<label for="pw-new">Kata sandi baru</label>
						<input id="pw-new" class="form-input" type="password" required minlength="6" placeholder="Minimal 6 karakter" bind:value={pwNew} />
					</div>
					<div class="form-field">
						<label for="pw-confirm">Ulangi kata sandi baru</label>
						<input id="pw-confirm" class="form-input" type="password" required minlength="6" bind:value={pwConfirm} />
					</div>
				</div>

				<div class="modal-foot">
					<button type="button" class="btn" onclick={() => (passwordTarget = null)}>Batal</button>
					<button type="submit" class="btn btn-primary">Simpan kata sandi baru</button>
				</div>
			</form>
		</div>
	</div>
{/if}

{#if deleteTarget}
	<div
		class="modal-backdrop"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget && !deleteBusy) deleteTarget = null;
		}}
		onkeydown={(e) => {
			if (e.key === 'Escape' && !deleteBusy) deleteTarget = null;
		}}
	>
		<div class="modal-dialog" style="width: min(460px, 100%);" role="dialog" aria-modal="true" aria-label="Konfirmasi hapus akun pegawai">
			<div class="modal-head">
				<div style="display: flex; align-items: flex-start; gap: 12px; min-width: 0;">
					<div class="modal-danger-icon" aria-hidden="true">
						<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2">
							<path d="M3 6h18M8 6V4h8v2m-9 0 1 14h8l1-14M10 11v6m4-6v6" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
					</div>
					<div class="modal-head-text">
						<div class="modal-title-row">
							<h2 class="modal-title">Hapus akun pegawai</h2>
							<span class="modal-id-tag">{deleteTarget.username}</span>
						</div>
						<div class="modal-sub">Tindakan penghapusan bersifat permanen.</div>
					</div>
				</div>
				<button type="button" class="modal-close" disabled={deleteBusy} aria-label="Tutup dialog" onclick={() => (deleteTarget = null)}>
					<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
						<path d="M18 6 6 18M6 6l12 12" stroke-linecap="round" />
					</svg>
				</button>
			</div>

			<div class="modal-body">
				<p style="font-size: 14px; color: var(--muted); line-height: 21px;">
					Pegawai: <strong style="color: var(--text);">{deleteTarget.full_name}</strong> ({deleteTarget.role}). Akun yang belum memiliki riwayat unggahan atau audit akan dihapus permanen.
				</p>
				{#if deleteErr}
					<div role="alert" class="modal-alert warn">{deleteErr}</div>
				{/if}
			</div>

			<div class="modal-foot">
				<button type="button" class="btn" disabled={deleteBusy} onclick={() => (deleteTarget = null)}>
					Batal
				</button>
				{#if deleteErr}
					<button
						type="button"
						class="btn btn-primary"
						disabled={deleteBusy || !deleteTarget.is_active}
						onclick={deactivateInsteadOfDelete}
					>
						Nonaktifkan akun saja
					</button>
				{:else}
					<button
						type="button"
						class="btn btn-danger"
						disabled={deleteBusy}
						onclick={confirmDeleteUser}
					>
						{deleteBusy ? 'Menghapus...' : 'Ya, hapus permanen'}
					</button>
				{/if}
			</div>
		</div>
	</div>
{/if}

{#if showArModal}
	<div
		class="modal-backdrop"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget) showArModal = false;
		}}
		onkeydown={(e) => {
			if (e.key === 'Escape') showArModal = false;
		}}
	>
		<div class="modal-dialog" style="width: min(500px, 100%);" role="dialog" aria-modal="true" aria-label="Form Master Data AR">
			<form onsubmit={submitAr}>
				<div class="modal-head">
					<div class="modal-head-text">
						<div class="modal-title-row">
							<h2 class="modal-title">{editingArId ? 'Ubah Data AR' : 'Tambah AR Baru'}</h2>
							{#if editingArId}
								<span class="modal-id-tag">#{editingArId}</span>
							{/if}
						</div>
						<div class="modal-sub">Kelola identitas Account Representative dan penempatan seksi.</div>
					</div>
					<button type="button" class="modal-close" aria-label="Tutup dialog" onclick={() => (showArModal = false)}>
						<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
							<path d="M18 6 6 18M6 6l12 12" stroke-linecap="round" />
						</svg>
					</button>
				</div>

				<div class="modal-body">
					{#if errMsg}
						<div role="alert" class="modal-alert">{errMsg}</div>
					{/if}
					<div class="form-field">
						<label for="ar-nama">Nama lengkap AR</label>
						<input id="ar-nama" class="form-input" type="text" required bind:value={arNama} />
					</div>
					<div class="form-field">
						<label for="ar-nip">NIP <span style="color: var(--muted); font-weight: 400;">(opsional)</span></label>
						<input id="ar-nip" class="form-input mono-id" type="text" bind:value={arNip} />
					</div>
					<div class="form-field">
						<label for="ar-sec">Seksi Pengawasan</label>
						<select
							id="ar-sec"
							class="form-input"
							value={arSectionId ?? ''}
							onchange={(e) => {
								const v = (e.currentTarget as HTMLSelectElement).value;
								arSectionId = v === '' ? null : Number(v);
							}}
						>
							<option value="">— Pilih seksi —</option>
							{#each appService.db.sections.filter((s) => s.section_type === 'PENGAWASAN') as sec (sec.id)}
								<option value={sec.id}>{sec.name}</option>
							{/each}
						</select>
					</div>
					<div class="form-field">
						<label for="ar-user">Tautkan ke akun user <span style="color: var(--muted); font-weight: 400;">(opsional)</span></label>
						<select
							id="ar-user"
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
					<button type="button" class="btn" onclick={() => (showArModal = false)}>Batal</button>
					<button type="submit" class="btn btn-primary">Simpan AR</button>
				</div>
			</form>
		</div>
	</div>
{/if}

{#if showSecModal}
	<div
		class="modal-backdrop"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget) showSecModal = false;
		}}
		onkeydown={(e) => {
			if (e.key === 'Escape') showSecModal = false;
		}}
	>
		<div class="modal-dialog" style="width: min(460px, 100%);" role="dialog" aria-modal="true" aria-label="Form seksi kantor">
			<form onsubmit={submitSection}>
				<div class="modal-head">
					<div class="modal-head-text">
						<h2 class="modal-title">{editingSecId ? 'Ubah Data Seksi' : 'Tambah Seksi Kantor'}</h2>
						<div class="modal-sub">Definisikan kode, nama resmi, dan kategori fungsi seksi.</div>
					</div>
					<button type="button" class="modal-close" aria-label="Tutup dialog" onclick={() => (showSecModal = false)}>
						<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
							<path d="M18 6 6 18M6 6l12 12" stroke-linecap="round" />
						</svg>
					</button>
				</div>

				<div class="modal-body">
					{#if errMsg}
						<div role="alert" class="modal-alert">{errMsg}</div>
					{/if}
					<div class="form-field">
						<label for="s-code">Kode seksi</label>
						<input id="s-code" class="form-input mono-id" type="text" required placeholder="PENGAWASAN_5" bind:value={sCode} />
					</div>
					<div class="form-field">
						<label for="s-name">Nama resmi seksi</label>
						<input id="s-name" class="form-input" type="text" required placeholder="Seksi Pengawasan V" bind:value={sName} />
					</div>
					<div class="form-field">
						<label for="s-type">Kategori fungsi</label>
						<select id="s-type" class="form-input" bind:value={sType}>
							<option value="PENGAWASAN">PENGAWASAN</option>
							<option value="PELAYANAN">PELAYANAN</option>
							<option value="PKD">PKD</option>
						</select>
					</div>
					<label class="toggle-card">
						<span class="toggle-card-copy">
							<span class="toggle-card-title">Seksi aktif beroperasi</span>
							<span class="toggle-card-sub">Tampilkan seksi pada filter dan pilihan penugasan.</span>
						</span>
						<input class="toggle-switch" type="checkbox" bind:checked={sActive} />
					</label>
				</div>

				<div class="modal-foot">
					<button type="button" class="btn" onclick={() => (showSecModal = false)}>Batal</button>
					<button type="submit" class="btn btn-primary">Simpan seksi</button>
				</div>
			</form>
		</div>
	</div>
{/if}
