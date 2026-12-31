<script lang="ts">
	import '../app.css';
	import Brand from '$lib/components/Brand.svelte';
	import SelectMenu from '$lib/components/SelectMenu.svelte';
	import { tick } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { appService } from '$lib/api/store.svelte';
	import type { UserRole } from '$lib/types';

	let { children } = $props();
	let mobileMenuOpen = $state(false);
	let sidebarCollapsed = $state(false);
	let searchText = $state('');
	let showPwModal = $state(false);
	let pwCurrent = $state('');
	let pwNew = $state('');
	let pwConfirm = $state('');
	let pwError = $state('');
	let pwSaving = $state(false);

	async function submitChangePassword(e: SubmitEvent) {
		e.preventDefault();
		pwError = '';
		if (pwNew.trim().length < 6) {
			pwError = 'Password baru minimal 6 karakter.';
			return;
		}
		if (pwNew !== pwConfirm) {
			pwError = 'Konfirmasi password baru tidak sama.';
			return;
		}
		pwSaving = true;
		try {
			await appService.changePassword(pwCurrent, pwNew);
			showPwModal = false;
			pwCurrent = '';
			pwNew = '';
			pwConfirm = '';
			await appService.logout();
			appService.showToast('Password berhasil diperbarui. Silakan masuk kembali dengan password baru.', 'success');
			await goto('/login');
		} catch (err) {
			pwError = err instanceof Error ? err.message : 'Gagal mengganti password.';
		} finally {
			pwSaving = false;
		}
	}
	let openMenuButton = $state<HTMLButtonElement>();
	let closeMenuButton = $state<HTMLButtonElement>();

	$effect(() => {
		if (typeof localStorage !== 'undefined') {
			sidebarCollapsed = localStorage.getItem('sippat734_sidebar_collapsed') === '1';
		}
	});

	function toggleSidebarCollapse() {
		sidebarCollapsed = !sidebarCollapsed;
		if (typeof localStorage !== 'undefined') {
			localStorage.setItem('sippat734_sidebar_collapsed', sidebarCollapsed ? '1' : '0');
		}
	}

	async function toggleMenu(open: boolean) {
		mobileMenuOpen = open;
		await tick();
		(open ? closeMenuButton : openMenuButton)?.focus();
	}

	const pathname = $derived(page.url.pathname);
	const user = $derived(appService.currentUser);
	const unassignedCount = $derived(
		appService.db.ppats.filter((p) => p.status === 'UNASSIGNED').length
	);

	function allowedRolesForPath(path: string): UserRole[] | null {
		if (path === '/login') return null;
		if (path.startsWith('/pelayanan')) return ['PELAYANAN', 'PKD'];
		if (path.startsWith('/pengawasan')) return ['PENGAWASAN', 'PKD'];
		if (path.startsWith('/pkd')) return ['PKD'];
		return ['PELAYANAN', 'PENGAWASAN', 'PKD'];
	}

	const requiredRoles = $derived(allowedRolesForPath(pathname));
	const isForbidden = $derived(
		Boolean(user && requiredRoles && !requiredRoles.includes(user.role))
	);

	$effect(() => {
		if (!appService.initialized) return;
		const uatParam = !appService.isLiveApi ? page.url.searchParams.get('uat_user') : null;
		if (uatParam) {
			// Consume the simulation link so switching roles cannot reapply the old account.
			if (user?.username !== uatParam && appService.db.users.some((u) => u.is_active && u.username === uatParam)) {
				appService.quickSwitchRole(uatParam);
			}
			const url = new URL(page.url);
			url.searchParams.delete('uat_user');
			goto(url, { replaceState: true, noScroll: true });
			return;
		}
		if (!user && pathname !== '/login') {
			goto('/login');
		} else if (user && (pathname === '/login' || pathname === '/')) {
			goto(appService.defaultLandingPath(user.role));
		}
	});

	$effect(() => {
		// Close the mobile menu even when the current link is selected again.
		void page.url;
		mobileMenuOpen = false;
	});

	function handleGlobalSearch(e: SubmitEvent) {
		e.preventDefault();
		appService.globalSearch = searchText.trim();
		const target = '/pengawasan/transaksi';
		if (pathname !== target) {
			goto(target);
		}
	}

	function handleQuickRoleChange(e: Event) {
		const uname = (e.currentTarget as HTMLSelectElement).value;
		if (!uname) return;
		const switched = appService.quickSwitchRole(uname);
		goto(appService.defaultLandingPath(switched.role));
	}

	async function handleLogout() {
		await appService.logout();
		goto('/login');
	}
</script>

<svelte:window onkeydown={(event) => { if (mobileMenuOpen && event.key === 'Escape') toggleMenu(false); }} />

{#if pathname === '/login'}
	{@render children()}
{:else if user}
	<div class={sidebarCollapsed ? 'frame-shell sidebar-collapsed' : 'frame-shell'}>
		<aside id="main-menu" class={mobileMenuOpen ? 'frame-sidebar open' : 'frame-sidebar'} aria-label="Navigasi utama">
			<div class="frame-brand">
				<Brand />
				<button
					type="button"
					class="mobile-menu-btn"
					style="margin-left: auto;"
					bind:this={closeMenuButton}
					onclick={() => toggleMenu(false)}
					aria-label="Tutup menu navigasi"
				>
					<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M6 18 18 6"/></svg>
				</button>
			</div>

			{#if user.role === 'PELAYANAN'}
				<div class="nav-group-label">Pelayanan PPAT</div>
				<a
					href="/pelayanan"
					class="nav-link"
					aria-current={pathname === '/pelayanan' ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M12 16V4m0 0-4 4m4-4 4 4M4 17v2a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-2" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
						<span>Unggah laporan Excel</span>
					</span>
				</a>
			{/if}

			{#if user.role === 'PENGAWASAN'}
				<div class="nav-group-label">Pengawasan Pajak</div>
				<a
					href="/pengawasan"
					class="nav-link"
					aria-current={pathname === '/pengawasan' ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
						<span>Ikhtisar pengawasan</span>
					</span>
				</a>
				<a
					href="/pengawasan/transaksi"
					class="nav-link"
					aria-current={pathname.startsWith('/pengawasan/transaksi') ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M4 7h16M4 12h16M4 17h11" stroke-linecap="round" />
						</svg>
						<span>Transaksi akta</span>
					</span>
				</a>
			{/if}

			{#if user.role === 'PKD'}
				<div class="nav-group-label">Administrasi PKD</div>
				<a
					href="/pkd"
					class="nav-link"
					aria-current={pathname === '/pkd' ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
						<span>Dashboard</span>
					</span>
				</a>
				<a
					href="/pkd/arsip"
					class="nav-link"
					aria-current={pathname.startsWith('/pkd/arsip') ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M4 7h16v12a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7Zm0 0 2-3h12l2 3M10 12h4" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
						<span>Arsip laporan</span>
					</span>
				</a>
				<a
					href="/pkd/ppat"
					class="nav-link"
					aria-current={pathname.startsWith('/pkd/ppat') ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m13-10a4 4 0 1 0 0-8m-6 4a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
						<span>Penugasan PPAT</span>
					</span>
					{#if unassignedCount > 0}
						<span class="nav-count" title="{unassignedCount} PPAT belum ditugaskan">{unassignedCount}</span>
					{/if}
				</a>

				<div class="nav-group-label">Operasional</div>
				<a
					href="/pengawasan/transaksi"
					class="nav-link"
					aria-current={pathname.startsWith('/pengawasan/transaksi') ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M4 7h16M4 12h16M4 17h11" stroke-linecap="round" />
						</svg>
						<span>Transaksi akta</span>
					</span>
				</a>
				<a
					href="/pelayanan"
					class="nav-link"
					aria-current={pathname === '/pelayanan' ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M12 16V4m0 0-4 4m4-4 4 4M4 17v2a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-2" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
						<span>Unggah laporan</span>
					</span>
				</a>

				<div class="nav-group-label">Pengaturan</div>
				<a
					href="/pkd/ar"
					class="nav-link"
					aria-current={pathname === '/pkd/ar' || pathname.startsWith('/pkd/ar/') ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm14 10v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
						<span>Master File AR</span>
					</span>
				</a>
				<a
					href="/pkd/wp"
					class="nav-link"
					aria-current={pathname.startsWith('/pkd/wp') ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm11-2h4m-2-2v4" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
						<span>Master File WP</span>
					</span>
				</a>
				<a
					href="/pkd/pengguna"
					class="nav-link"
					aria-current={pathname.startsWith('/pkd/pengguna') ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm7.4-3a7.4 7.4 0 0 0-.1-1l2-1.6-2-3.4-2.4 1a7.5 7.5 0 0 0-1.7-1L14.8 3h-5.6l-.4 3a7.5 7.5 0 0 0-1.7 1l-2.4-1-2 3.4 2 1.6a7.4 7.4 0 0 0 0 2l-2 1.6 2 3.4 2.4-1a7.5 7.5 0 0 0 1.7 1l.4 3h5.6l.4-3a7.5 7.5 0 0 0 1.7-1l2.4 1 2-3.4-2-1.6c.1-.3.1-.7.1-1Z" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
						<span>Akun</span>
					</span>
				</a>
				<a
					href="/pkd/pemetaan"
					class="nav-link"
					aria-current={pathname.startsWith('/pkd/pemetaan') ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M3 4h18v16H3zM3 10h18M10 10v10M3 15h18" stroke-linecap="round" />
						</svg>
						<span>Pemetaan Excel</span>
					</span>
				</a>
				<a
					href="/pkd/audit"
					class="nav-link"
					aria-current={pathname.startsWith('/pkd/audit') ? 'page' : undefined}
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<path d="M12 8v4l2.5 2.5M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
						<span>Log audit</span>
					</span>
				</a>
			{/if}

			{#if appService.isLiveApi}
				<button
					type="button"
					class="nav-link"
					style="width: 100%; border: 0; background: transparent; cursor: pointer; text-align: left;"
					onclick={() => {
						pwError = '';
						pwCurrent = '';
						pwNew = '';
						pwConfirm = '';
						showPwModal = true;
						mobileMenuOpen = false;
					}}
					title="Ganti password akun"
				>
					<span class="nav-link-main">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true">
							<rect x="4" y="11" width="16" height="9" rx="2" />
							<path d="M8 11V8a4 4 0 0 1 8 0v3" stroke-linecap="round" />
						</svg>
						<span>Ganti password</span>
					</span>
				</button>
			{/if}

			<div class="sidebar-footer">
				<div class="sidebar-access" title={user.section_name ?? user.role}>
					<svg viewBox="0 0 24 24" aria-hidden="true">
						<path d="m2 9 10-6 10 6H2ZM5 12v6m5-6v6m4-6v6m5-6v6M3 21h18" />
					</svg>
					<span>{user.section_name ?? user.role}</span>
				</div>
			</div>
		</aside>

		<header class="frame-topbar">
			<div style="display: flex; align-items: center; gap: 10px; min-width: 0; flex: 1;">
				<button
					type="button"
					class="mobile-menu-btn"
					bind:this={openMenuButton}
					onclick={() => toggleMenu(true)}
					aria-controls="main-menu"
					aria-expanded={mobileMenuOpen}
					aria-label="Buka menu navigasi"
				>
					<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M3 12h18M3 18h18"/></svg>
				</button>
				<button
					type="button"
					class="desktop-only sidebar-toggle-btn"
					onclick={toggleSidebarCollapse}
					aria-expanded={!sidebarCollapsed}
					aria-label={sidebarCollapsed ? 'Perluas sidebar' : 'Ciutkan sidebar'}
					title={sidebarCollapsed ? 'Perluas sidebar' : 'Ciutkan sidebar'}
				>
					{#if sidebarCollapsed}
						<!-- Material Symbols: menu -->
						<svg class="mat-icon" viewBox="0 -960 960 960" aria-hidden="true">
							<path d="M120-240v-80h720v80H120Zm0-200v-80h720v80H120Zm0-200v-80h720v80H120Z"/>
						</svg>
					{:else}
						<!-- Material Symbols: menu_open -->
						<svg class="mat-icon" viewBox="0 -960 960 960" aria-hidden="true">
							<path d="M120-240v-80h520v80H120Zm664-40L584-480l200-200 56 56-144 144 144 144-56 56ZM120-440v-80h400v80H120Zm0-200v-80h520v80H120Z"/>
						</svg>
					{/if}
				</button>
				<span class="mobile-title">SIPPAT 734</span>

				{#if user.role === 'PENGAWASAN' || user.role === 'PKD'}
					<form class="topbar-search desktop-only" onsubmit={handleGlobalSearch}>
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
							<circle cx="11" cy="11" r="7" />
							<path d="m20 20-3.5-3.5" stroke-linecap="round" />
						</svg>
						<input
							type="search"
							bind:value={searchText}
							placeholder="Cari nomor akta, NOP, NTPN, penjual, atau PPAT"
							aria-label="Pencarian cepat transaksi akta"
						/>
					</form>
				{:else}
					<span class="stamp desktop-only">Penerimaan laporan PPAT</span>
				{/if}
			</div>

			<div class="topbar-account">
				{#if !appService.isLiveApi}
					<label for="uat-role-switch" class="stamp desktop-only" style="white-space: nowrap;">Peran uji:</label>
					<select
						id="uat-role-switch"
						class="control-select topbar-role-select"
						value={user.username}
						onchange={handleQuickRoleChange}
						aria-label="Beralih akun peran uji"
					>
						{#each appService.db.users.filter((u) => u.is_active) as acc (acc.id)}
							<option value={acc.username}>
								{acc.role} · {acc.section_name ?? acc.username}
							</option>
						{/each}
					</select>
				{/if}
				<div class="topbar-profile">
					<span class="topbar-avatar" aria-hidden="true">
						<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
							<circle cx="12" cy="8" r="4" />
							<path d="M5 20a7 7 0 0 1 14 0" stroke-linecap="round" />
						</svg>
					</span>
					<div class="topbar-identity">
						<strong>{user.full_name}</strong>
						<span>{user.nip ?? user.username}</span>
					</div>
				</div>
				<button type="button" class="topbar-logout" onclick={handleLogout} title="Keluar dari akun">
					<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true">
						<path d="M9 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4m1-8h11m-4-4 4 4-4 4" stroke-linecap="round" stroke-linejoin="round"/>
					</svg>
					<span>Keluar</span>
				</button>
			</div>
		</header>

		<div class="frame-sheet-wrap">
			<main class="work-sheet">
				{#if showPwModal}
					<div
						class="modal-backdrop"
						role="presentation"
						onclick={(e) => {
							if (e.target === e.currentTarget) showPwModal = false;
						}}
						onkeydown={(e) => {
							if (e.key === 'Escape') showPwModal = false;
						}}
					>
						<form
							class="modal-dialog"
							style="width: min(440px, 100%);"
							onsubmit={submitChangePassword}
						>
							<div class="modal-head">
								<div class="modal-head-text">
									<h2 class="modal-title">Ganti kata sandi</h2>
									<div class="modal-sub">Setelah disimpan, Anda akan diminta masuk ulang.</div>
								</div>
								<button type="button" class="modal-close" aria-label="Tutup dialog" onclick={() => (showPwModal = false)}>
									<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
										<path d="M18 6 6 18M6 6l12 12" stroke-linecap="round" />
									</svg>
								</button>
							</div>
							<div class="modal-body">
								{#if pwError}
									<div role="alert" class="modal-alert">{pwError}</div>
								{/if}
								<div class="form-field">
									<label for="pw-cur">Password lama</label>
									<input id="pw-cur" class="form-input" type="password" required bind:value={pwCurrent} />
								</div>
								<div class="form-field">
									<label for="pw-new">Password baru</label>
									<input id="pw-new" class="form-input" type="password" required minlength="6" placeholder="Minimal 6 karakter" bind:value={pwNew} />
								</div>
								<div class="form-field">
									<label for="pw-cfm">Ulangi password baru</label>
									<input id="pw-cfm" class="form-input" type="password" required minlength="6" bind:value={pwConfirm} />
								</div>
							</div>
							<div class="modal-foot">
								<button type="button" class="btn" onclick={() => (showPwModal = false)}>Batal</button>
								<button type="submit" class="btn btn-primary" disabled={pwSaving}>
									{pwSaving ? 'Menyimpan…' : 'Simpan password'}
								</button>
							</div>
						</form>
					</div>
				{/if}
				{#if isForbidden}
					<div class="panel" style="max-width: 540px;">
						<div class="panel-header">
							<h1>Akses dibatasi (403)</h1>
						</div>
						<p style="color: var(--muted); margin-bottom: 16px;">
							Akun Anda terdaftar sebagai <strong>{user.role}</strong> ({user.section_name ?? '-'}) dan tidak memiliki izin untuk membuka halaman ini.
						</p>
						<div>
							<a href={appService.defaultLandingPath(user.role)} class="btn btn-primary">
								Kembali ke beranda peran Anda
							</a>
						</div>
					</div>
				{:else}
					{@render children()}
				{/if}
			</main>
		</div>
	</div>
{:else}
	<div style="min-height: 100svh; display: grid; place-items: center; background: var(--canvas); color: var(--muted); font-size: 14px;">
		<div style="text-align: center; display: grid; gap: 10px;">
			<div>Memuat sesi SIPPAT 734…</div>
			{#if appService.initialized}
				<a href="/login" class="btn-link">Kembali ke halaman masuk</a>
			{/if}
		</div>
	</div>
{/if}

<SelectMenu />

{#if appService.toast}
	<div
		role={appService.toast.tone === 'error' ? 'alert' : 'status'}
		style="position: fixed; right: 20px; bottom: 20px; z-index: 90; max-width: min(420px, calc(100vw - 32px)); display: flex; align-items: center; gap: 12px; padding: 12px 16px; border-radius: 10px; box-shadow: 0 10px 30px rgba(6, 31, 73, 0.18); background: {appService.toast.tone === 'error' ? 'var(--pill-negative-bg)' : 'var(--navy)'}; color: {appService.toast.tone === 'error' ? 'var(--pill-negative-ink)' : '#ffffff'}; font-size: 13px; font-weight: 500;"
	>
		<span>{appService.toast.message}</span>
		<button
			type="button"
			aria-label="Tutup notifikasi"
			onclick={() => appService.clearToast()}
			style="margin-left: auto; background: transparent; color: inherit; font-size: 16px; line-height: 1; cursor: pointer; padding: 2px 4px; opacity: 0.85;"
		>×</button>
	</div>
{/if}
