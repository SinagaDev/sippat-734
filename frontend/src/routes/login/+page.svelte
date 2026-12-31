<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { appService } from '$lib/api/store.svelte';
	import Brand from '$lib/components/Brand.svelte';

	const demo = !appService.isLiveApi;
	const demoPassword = 'batulicin734';
	let username = $state(demo ? 'pkd' : '');
	let password = $state(demo ? demoPassword : '');
	let showPassword = $state(false);
	let errorMessage = $state('');
	let submitting = $state(false);

	// Restrained interactive tilt on the decorative dashboard preview (single transform owner)
	let stageEl = $state<HTMLDivElement | null>(null);
	let tiltEl = $state<HTMLDivElement | null>(null);

	onMount(() => {
		if (!stageEl || !tiltEl) return;
		const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
		const finePointer = window.matchMedia('(pointer: fine)').matches;
		if (reduced || !finePointer) return;

		let rafId = 0;
		let targetRx = 0;
		let targetRy = 0;
		const el = stageEl;
		const target = tiltEl;

		const apply = () => {
			rafId = 0;
			target.style.transform = `perspective(1100px) rotateX(${targetRx.toFixed(2)}deg) rotateY(${targetRy.toFixed(2)}deg)`;
		};

		const onMove = (e: PointerEvent) => {
			const rect = el.getBoundingClientRect();
			const nx = (e.clientX - rect.left) / rect.width - 0.5;
			const ny = (e.clientY - rect.top) / rect.height - 0.5;
			targetRy = nx * 6;
			targetRx = -ny * 5;
			if (!rafId) rafId = requestAnimationFrame(apply);
		};

		const onLeave = () => {
			targetRx = 0;
			targetRy = 0;
			if (!rafId) rafId = requestAnimationFrame(apply);
		};

		el.addEventListener('pointermove', onMove);
		el.addEventListener('pointerleave', onLeave);
		return () => {
			el.removeEventListener('pointermove', onMove);
			el.removeEventListener('pointerleave', onLeave);
			if (rafId) cancelAnimationFrame(rafId);
		};
	});

	async function signIn() {
		if (submitting) return;
		errorMessage = '';
		submitting = true;
		try {
			const user = await appService.login(username, password);
			await goto(appService.defaultLandingPath(user.role));
		} catch (err) {
			errorMessage = err instanceof Error ? err.message : 'Gagal masuk ke sistem.';
		} finally {
			submitting = false;
		}
	}
</script>

<svelte:head>
	<title>Masuk — SIPPAT 734 KPP Pratama Batulicin</title>
</svelte:head>

<main class="login">
	<div class="scene">
		<Brand />
		<div class="intro">
			<h1>Pengelolaan laporan<br />bulanan <span>PPAT</span></h1>
			<p>Validasi berkas, pantau transaksi, dan kelola arsip laporan PPAT di KPP Pratama Batulicin.</p>
		</div>
		<div class="preview-entrance" bind:this={stageEl}>
			<div class="preview-tilt" bind:this={tiltEl}>
				<div class="preview-frame">
					<img
						class="dashboard-preview"
						src="/dashboard-pengawasan.webp"
						alt="Contoh dashboard Pengawasan SIPPAT dengan data simulasi dan grafik tren pelaporan bulanan PPAT"
						width="1788"
						height="1088"
					/>
					<span class="preview-sheen" aria-hidden="true"></span>
				</div>
			</div>
		</div>
	</div>

	<section class="access" aria-labelledby="login-title">
		<div class="credentials">
			<h2 id="login-title">Masuk ke SIPPAT</h2>
			<p>Gunakan akun pegawai yang terdaftar di Seksi PKD.</p>
			{#if errorMessage}
				<div role="alert">{errorMessage}</div>
			{/if}

			<form onsubmit={(event) => { event.preventDefault(); signIn(); }}>
				<div class="form-field">
					<label for="login-username">Nama pengguna</label>
					<div class="input-row">
						<svg viewBox="0 0 24 24" aria-hidden="true">
							<circle cx="12" cy="8" r="4" /><path d="M4.5 21v-1a6 6 0 0 1 6-5h3a6 6 0 0 1 6 5v1" />
						</svg>
						<input id="login-username" name="username" type="text" autocomplete="username"
							placeholder="Masukkan nama pengguna" required bind:value={username} />
					</div>
				</div>
				<div class="form-field">
					<label for="login-password">Kata sandi</label>
					<div class="input-row">
						<svg viewBox="0 0 24 24" aria-hidden="true">
							<rect x="4.5" y="10" width="15" height="11" rx="2.5" />
							<path d="M7.5 10V7a4.5 4.5 0 1 1 9 0v3M12 14.5v2" />
						</svg>
						<input id="login-password" name="password" type={showPassword ? 'text' : 'password'}
							autocomplete="current-password" placeholder="Masukkan kata sandi" required bind:value={password} />
						<button class="reveal" type="button" aria-label={showPassword ? 'Sembunyikan kata sandi' : 'Tampilkan kata sandi'}
							onclick={() => (showPassword = !showPassword)}>
							<svg viewBox="0 0 24 24" aria-hidden="true">
								<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" />
								<circle cx="12" cy="12" r="3" />
								{#if showPassword}<path d="M3 3l18 18" />{/if}
							</svg>
						</button>
					</div>
				</div>
				<button class="submit" type="submit" disabled={submitting}>
					{submitting ? 'Memverifikasi akun…' : 'Masuk'}
					<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12h16m-7-7 7 7-7 7" /></svg>
				</button>
			</form>
			{#if demo}
				<details>
					<summary>Masuk cepat dengan akun simulasi</summary>
					<p>Kata sandi simulasi <code>{demoPassword}</code></p>
					{#each appService.db.users.filter((u) => u.is_active && appService.db.passwords[u.username] === demoPassword) as account (account.id)}
						<button type="button" class="btn" disabled={submitting} onclick={() => {
							username = account.username;
							password = demoPassword;
							signIn();
						}}>
							{account.section_name ?? account.role} <span>{account.username}</span>
						</button>
					{/each}
				</details>
			{:else}
				<div class="help">Kendala masuk? Hubungi <strong>Seksi PKD</strong></div>
			{/if}
		</div>
		<footer>
			<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2 4 5v6c0 5 3 8 8 11 5-3 8-6 8-11V5L12 2Z"/><path d="m8.5 12 2.5 2.5 4.5-5"/></svg>
			Akses internal KPP Pratama Batulicin
		</footer>
	</section>
</main>

<style>
	.login {
		display: grid;
		grid-template-columns: 52fr 48fr;
		min-height: 100svh;
		background: white;
	}
	.scene {
		position: relative;
		overflow: hidden;
		background: var(--navy);
		color: white;
		display: flex;
		flex-direction: column;
		justify-content: space-between;
		gap: 32px;
		min-width: 0;
		padding: clamp(28px, 5svh, 64px) 5vw;
		min-height: 640px;
		--logo-size: 44px;
	}
	.intro {
		animation: introRise 560ms cubic-bezier(0.22, 1, 0.36, 1) both;
	}
	.preview-entrance {
		width: min(100%, 76svh);
		align-self: center;
		animation: previewRise 720ms cubic-bezier(0.22, 1, 0.36, 1) 120ms both;
	}
	.preview-tilt {
		transition: transform 280ms cubic-bezier(0.22, 1, 0.36, 1);
		will-change: transform;
	}
	.preview-frame {
		position: relative;
		border-radius: 14px;
		overflow: hidden;
		box-shadow: 0 0 0 5px #ffffff24, 0 18px 42px #00112b66;
		animation: previewFloat 6.5s ease-in-out 900ms infinite;
		will-change: transform;
	}
	.dashboard-preview {
		display: block;
		width: 100%;
		height: auto;
	}
	.preview-sheen {
		position: absolute;
		inset: 0;
		pointer-events: none;
		background: linear-gradient(
			115deg,
			transparent 34%,
			rgba(255, 255, 255, 0.16) 48%,
			rgba(255, 255, 255, 0.04) 54%,
			transparent 66%
		);
		transform: translateX(-120%);
		animation: previewSheen 7.5s ease-in-out 1.2s infinite;
	}
	@keyframes introRise {
		from { opacity: 0; transform: translateY(14px); }
		to { opacity: 1; transform: translateY(0); }
	}
	@keyframes previewRise {
		from { opacity: 0; transform: translateY(22px) scale(0.975); }
		to { opacity: 1; transform: translateY(0) scale(1); }
	}
	@keyframes previewFloat {
		0%, 100% { transform: translateY(0); }
		50% { transform: translateY(-7px); }
	}
	@keyframes previewSheen {
		0%, 18% { transform: translateX(-120%); }
		55%, 100% { transform: translateX(120%); }
	}
	@media (prefers-reduced-motion: reduce) {
		.intro, .preview-entrance, .preview-frame, .preview-sheen {
			animation: none;
			opacity: 1;
			transform: none;
		}
		.preview-tilt { transition: none; transform: none !important; }
		.preview-sheen { display: none; }
	}
	h1 {
		font-size: min(4vw, 6svh, 72px);
		line-height: 1.16;
		letter-spacing: -.04em;
		font-weight: 700;
	}
	h1 span { color: var(--gold); }
	.intro p {
		max-width: 44ch;
		margin-top: 20px;
		color: #d2e1fc;
		font-size: clamp(16px, 1.3vw, 20px);
		line-height: 1.6;
	}
	.access {
		padding: 40px 5vw;
		display: grid;
		grid-template-rows: 1fr auto 1fr;
		justify-items: center;
	}
	.credentials { grid-row: 2; width: min(100%, 412px); min-width: 0; }
	h2 {
		font-size: clamp(30px, 2.5vw, 40px);
		line-height: 1.25;
		font-weight: 700;
		letter-spacing: -.035em;
		color: var(--navy);
	}
	.credentials p { margin-top: 12px; color: var(--muted); line-height: 1.6; }
	[role=alert] {
		background: var(--pill-negative-bg);
		color: var(--pill-negative-ink);
		padding: 12px; margin-top: 20px;
		border-radius: var(--radius-control);
	}
	form { display: grid; margin-top: 36px; gap: 24px; }
	label { font-weight: 600; }
	.input-row, .submit {
		display: flex;
		align-items: center;
		gap: 12px;
		height: 52px;
		border-radius: 10px;
	}
	.input-row { border: 1px solid var(--control); padding-left: 16px; color: var(--muted); }
	.input-row:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--active); }
	input { flex: 1; color: var(--text); min-width: 0; height: 100%; outline: none; }
	input::placeholder { color: var(--faint); }
	svg {
		width: 20px; height: 20px; fill: none; stroke: currentColor;
		stroke-width: 1.7; stroke-linejoin: round; stroke-linecap: round; flex: none;
	}
	button, summary { cursor: pointer; }
	.reveal { width: 48px; height: 44px; display: grid; place-items: center; }
	.reveal:hover { color: var(--navy); }
	.submit {
		justify-content: center; margin-top: 4px;
		background: var(--gold); color: var(--navy);
		font-size: 16px; font-weight: 700;
		transition: background-color var(--t-hover);
	}
	.submit:hover { background: #ffbe0e; }
	.submit:disabled { opacity: .7; cursor: wait; }
	.help, details { margin-top: 24px; text-align: center; color: var(--muted); font-size: 13px; }
	strong { color: var(--text); font-weight: 600; }
	details .btn { width: 100%; margin-top: 8px; justify-content: space-between; }
	details span { color: var(--muted); }
	footer {
		grid-row: 3; align-self: end; display: flex; align-items: center; gap: 8px;
		color: var(--faint); font-size: 13px; padding-top: 32px;
	}
	footer svg { width: 16px; height: 16px; }
	@media (min-width: 821px) and (min-aspect-ratio: 19/10) {
		.login { grid-template-columns: min(52vw, 100svh) auto; }
	}
	@media (min-width: 821px) and (max-height: 760px) {
		.scene { gap: 24px; }
		h1 { font-size: min(4vw, 42px); }
		.intro p { margin-top: 12px; font-size: 16px; }
	}
	@media (max-width: 820px) {
		.login { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto 1fr; }
		.scene {
			min-height: 0;
			padding: 24px max(24px, (100vw - 412px) / 2);
			gap: 20px;
			--logo-size: 36px;
		}
		.preview-entrance { width: 100%; }
		.preview-frame { border-radius: 8px; }
		.intro { display: none; }
		.access { padding: 36px 24px 24px; }
		form { margin-top: 28px; gap: 20px; }
		input { font-size: 16px; }
		footer { font-size: 12px; }
	}
	@media (max-width: 480px) {
		.access { grid-template-rows: 0 auto 1fr; padding-block: 28px 16px; }
		footer { padding-top: 20px; }
		details .btn { flex-wrap: wrap; }
	}
</style>
