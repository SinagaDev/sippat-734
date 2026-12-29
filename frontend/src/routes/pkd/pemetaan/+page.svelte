<script lang="ts">
	import { appService } from '$lib/api/store.svelte';
	import { CANONICAL_FIELDS, JENIS_TRANSAKSI_LABELS } from '$lib/excel-engine';
	import { formatDateTimeID, formatIDR, formatPct } from '$lib/format';
	import type { CanonicalFieldKey, JenisTransaksiCode } from '$lib/types';

	let sheetName = $state(appService.template.sheet_name);
	let dataStartRow = $state(appService.template.data_start_row);
	let pphRate = $state(appService.template.pph_rate_pct);
	let pphTolerance = $state(appService.template.pph_tolerance_pct);
	let exemptCodes = $state<JenisTransaksiCode[]>([...appService.template.ntpn_exempt_codes]);
	let aliasInputs = $state<Record<CanonicalFieldKey, string>>(
		Object.fromEntries(
			CANONICAL_FIELDS.map((f) => [
				f.key,
				(appService.template.aliases[f.key] ?? []).join(', ')
			])
		) as Record<CanonicalFieldKey, string>
	);

	let savedBanner = $state('');
	let confirmReset = $state(false);

	// Live preview of what current tax setting produces on a Rp100,000,000 deed
	const sampleNilai = 100_000_000;
	const expectedPph = $derived(Math.round((sampleNilai * pphRate) / 100));
	const minAcceptedPct = $derived(Math.max(0, pphRate - pphTolerance));
	const maxAcceptedPct = $derived(pphRate + pphTolerance);

	function toggleExempt(code: JenisTransaksiCode, checked: boolean) {
		if (checked) {
			exemptCodes = Array.from(new Set([...exemptCodes, code]));
		} else {
			exemptCodes = exemptCodes.filter((c) => c !== code);
		}
	}

	async function handleSaveSettings(e: SubmitEvent) {
		e.preventDefault();
		const parsedAliases = Object.fromEntries(
			CANONICAL_FIELDS.map((f) => [
				f.key,
				(aliasInputs[f.key] ?? '')
					.split(',')
					.map((s) => s.trim())
					.filter(Boolean)
			])
		) as Record<CanonicalFieldKey, string[]>;

		await appService.updateMappingTemplate({
			sheet_name: sheetName.trim() || 'Format',
			data_start_row: Number(dataStartRow) || 8,
			pph_rate_pct: Number(pphRate) || 2.5,
			pph_tolerance_pct: Number(pphTolerance) || 0.05,
			ntpn_exempt_codes: exemptCodes,
			aliases: parsedAliases
		});
		savedBanner = `Konfigurasi template & aturan anomali berhasil disimpan (${formatDateTimeID(new Date().toISOString())}).`;
		setTimeout(() => (savedBanner = ''), 4000);
	}

	function handleResetSimulation() {
		appService.resetDemoData();
		sheetName = appService.template.sheet_name;
		dataStartRow = appService.template.data_start_row;
		pphRate = appService.template.pph_rate_pct;
		pphTolerance = appService.template.pph_tolerance_pct;
		exemptCodes = [...appService.template.ntpn_exempt_codes];
		confirmReset = false;
		savedBanner = 'Basis data simulasi KPP Pratama Batulicin berhasil dikembalikan ke kondisi awal.';
	}
</script>

<svelte:head>
	<title>Template Pemetaan Excel — SIPPAT 734</title>
</svelte:head>

<div class="title-row">
	<div>
		<h1>Pemetaan Excel dan aturan audit</h1>
		<p class="title-sub">Atur pencocokan kolom sesuai PMK 261/PMK.03/2016 dan batas toleransi PPh final.</p>
	</div>
	<div class="stamp">
		Diperbarui oleh {appService.template.updated_by_name} · {formatDateTimeID(appService.template.updated_at)}
	</div>
</div>

{#if savedBanner}
	<div
		role="status"
		style="padding: 10px 14px; border-radius: var(--radius-card); background: var(--pill-positive-bg); color: var(--pill-positive-ink); margin-bottom: var(--gap); font-size: 13px;"
	>
		{savedBanner}
	</div>
{/if}

<form onsubmit={handleSaveSettings} style="max-width: 1152px;">
	<!-- SECTION 1: TWO-COLUMN SETTINGS FOR TAX ANOMALY RULES -->
	<div
		style="display: grid; grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr)); gap: 24px; align-items: start; padding-bottom: 32px; border-bottom: 1px solid var(--border);"
	>
		<div>
			<h2 style="font-size: 16px; font-weight: 500; margin-bottom: 6px;">
				Parameter deteksi anomali pajak
			</h2>
			<p style="font-size: 14px; color: var(--muted); margin-bottom: 16px;">
				Digunakan saat Seksi Pelayanan mengunggah berkas Excel untuk menandai akta yang memerlukan peninjauan Seksi Pengawasan tanpa menolak penyimpanan berkas.
			</p>

			<!-- Preview -->
			<div class="panel" style="background: var(--raised); padding: 14px;">
				<div style="font-size: 12px; font-weight: 500; color: var(--muted); margin-bottom: 6px;">
					Simulasi evaluasi pada akta Rp100.000.000
				</div>
				<div class="num" style="font-size: 14px; font-weight: 600;">
					Setoran PPh wajar: {formatIDR(expectedPph)}
				</div>
				<div class="num" style="font-size: 12px; color: var(--muted); margin-top: 2px;">
					Rentang bebas peringatan: {formatPct(minAcceptedPct)} s.d. {formatPct(maxAcceptedPct)}
				</div>
			</div>
		</div>

		<div style="background: var(--raised); border-radius: 16px; padding: 18px; display: grid; gap: 16px;">
			<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 14px;">
				<div class="form-field">
					<label for="cfg-sheet">Nama sheet utama Excel</label>
					<input id="cfg-sheet" class="form-input" type="text" bind:value={sheetName} />
				</div>
				<div class="form-field">
					<label for="cfg-row">Baris awal transaksi</label>
					<input id="cfg-row" class="form-input num" type="number" min="2" max="30" bind:value={dataStartRow} />
				</div>
			</div>

			<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 14px;">
				<div class="form-field">
					<label for="cfg-rate">Tarif referensi PPh final (%)</label>
					<input id="cfg-rate" class="form-input num" type="number" step="0.05" min="0" max="20" bind:value={pphRate} />
				</div>
				<div class="form-field">
					<label for="cfg-tol">Toleransi selisih rasio (%)</label>
					<input id="cfg-tol" class="form-input num" type="number" step="0.01" min="0" max="5" bind:value={pphTolerance} />
				</div>
			</div>

			<div class="form-field">
				<span style="font-size: 14px; font-weight: 500;">Jenis transaksi dikecualikan dari wajib NTPN</span>
				<div style="display: flex; flex-wrap: wrap; gap: 10px 16px; padding-top: 4px;">
					{#each Object.entries(JENIS_TRANSAKSI_LABELS) as [code, label] (code)}
						<label style="display: inline-flex; align-items: center; gap: 6px; font-size: 13px; cursor: pointer;">
							<input
								type="checkbox"
								checked={exemptCodes.includes(code as JenisTransaksiCode)}
								onchange={(e) =>
									toggleExempt(
										code as JenisTransaksiCode,
										(e.currentTarget as HTMLInputElement).checked
									)}
							/>
							<span>{label}</span>
						</label>
					{/each}
				</div>
			</div>
		</div>
	</div>

	<!-- SECTION 2: CANONICAL ALIASES DICTIONARY -->
	<div
		style="display: grid; grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr)); gap: 24px; align-items: start; padding: 32px 0; border-bottom: 1px solid var(--border);"
	>
		<div>
			<h2 style="font-size: 16px; font-weight: 500; margin-bottom: 6px;">
				Kamus alias header Excel (5)–(31)
			</h2>
			<p style="font-size: 14px; color: var(--muted); margin-bottom: 12px;">
				Apabila berkas PPAT tidak menyertakan baris indeks <code class="mono-id">(5)..(31)</code>, mesin pencocokan fuzzy membandingkan teks header Excel terhadap daftar sinonim di samping (dipisahkan tanda koma).
			</p>
			<div style="font-size: 12px; color: var(--muted);">
				Ambang kemiripan otomatis: ≥ 76% (Dice bigram similarity).
			</div>
		</div>

		<div style="background: var(--raised); border-radius: 16px; padding: 18px; display: grid; gap: 12px;">
			{#each CANONICAL_FIELDS.filter((f) => f.required || ['nop', 'ntpn', 'jumlah_setoran', 'objek_kec', 'njop_tanah', 'njop_bangunan'].includes(f.key)) as field (field.key)}
				<div class="form-field">
					<label for="alias-{field.key}">
						<span class="mono-id">{field.petunjuk_no}</span> {field.label}
						{#if field.required}
							<span style="color: var(--muted); font-weight: 400; font-size: 12px;">(wajib)</span>
						{/if}
					</label>
					<input
						id="alias-{field.key}"
						class="form-input"
						type="text"
						bind:value={aliasInputs[field.key]}
					/>
				</div>
			{/each}

			<details style="margin-top: 4px;">
				<summary style="font-size: 13px; font-weight: 500; color: var(--accent); cursor: pointer; padding: 6px 0;">
					Tampilkan 14 kolom opsional lainnya (alamat, NPWP/NIK, luas, tgl setor, ket)
				</summary>
				<div style="display: grid; gap: 12px; padding-top: 10px;">
					{#each CANONICAL_FIELDS.filter((f) => !f.required && !['nop', 'ntpn', 'jumlah_setoran', 'objek_kec', 'njop_tanah', 'njop_bangunan'].includes(f.key)) as field (field.key)}
						<div class="form-field">
							<label for="alias-{field.key}">
								<span class="mono-id">{field.petunjuk_no}</span> {field.label}
							</label>
							<input
								id="alias-{field.key}"
								class="form-input"
								type="text"
								bind:value={aliasInputs[field.key]}
							/>
						</div>
					{/each}
				</div>
			</details>

			<div style="display: flex; justify-content: flex-end; padding-top: 8px;">
				<button type="submit" class="btn btn-primary">Simpan konfigurasi pemetaan</button>
			</div>
		</div>
	</div>
</form>

<!-- SECTION 3: DESTRUCTIVE ACTION LAST (mock mode only) -->
{#if !appService.isLiveApi}
<div
	style="max-width: 1152px; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr)); gap: 24px; align-items: start; padding-top: 32px;"
>
	<div>
		<h2 style="font-size: 16px; font-weight: 500; margin-bottom: 6px;">Pemulihan data simulasi</h2>
		<p style="font-size: 14px; color: var(--muted);">
			Menghapus seluruh unggahan baru, perubahan penugasan PPAT, dan mengembalikan basis data peramban ke dataset awal KPP Pratama Batulicin.
		</p>
	</div>
	<div style="background: var(--raised); border-radius: 16px; padding: 18px;">
		{#if !confirmReset}
			<button type="button" class="btn btn-danger" onclick={() => (confirmReset = true)}>
				Kembalikan dataset simulasi awal
			</button>
		{:else}
			<p style="font-size: 13px; color: var(--negative); margin-bottom: 12px;">
				Konfirmasi: seluruh batch Excel yang baru Anda unggah pada sesi peramban ini akan dihapus permanen.
			</p>
			<div style="display: flex; gap: 8px;">
				<button type="button" class="btn" onclick={() => (confirmReset = false)}>Batal</button>
				<button type="button" class="btn btn-danger" onclick={handleResetSimulation}>
					Ya, reset basis data simulasi KPP 734
				</button>
			</div>
		{/if}
	</div>
</div>
{/if}
