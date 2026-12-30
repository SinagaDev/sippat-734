<script lang="ts">
	import { appService } from '$lib/api/store.svelte';
	import { CANONICAL_FIELDS, JENIS_TRANSAKSI_LABELS } from '$lib/excel-engine';
	import { formatDateTimeID, formatIDR, formatPct } from '$lib/format';
	import type { JenisTransaksiCode, MappingFieldDef } from '$lib/types';

	interface EditableField {
		key: string;
		petunjuk_no: string;
		label: string;
		required: boolean;
		aliasesText: string;
		is_custom: boolean;
	}

	const CORE_REQUIRED_KEYS = new Set<string>(CANONICAL_FIELDS.filter((f) => f.required).map((f) => f.key));

	function colIndexToLetter(index: number): string {
		let n = index + 1;
		let out = '';
		while (n > 0) {
			const rem = (n - 1) % 26;
			out = String.fromCharCode(65 + rem) + out;
			n = Math.floor((n - 1) / 26);
		}
		return out;
	}

	function slugifyKey(label: string, existing: EditableField[]): string {
		const base =
			label
				.toLowerCase()
				.replace(/[^a-z0-9]+/g, '_')
				.replace(/^_+|_+$/g, '') || 'kolom_baru';
		const used = new Set(existing.map((f) => f.key));
		let candidate = base;
		let seq = 2;
		while (used.has(candidate)) {
			candidate = `${base}_${seq}`;
			seq += 1;
		}
		return candidate;
	}

	function buildInitialFields(): EditableField[] {
		const fromTpl = appService.template.fields;
		if (fromTpl && fromTpl.length > 0) {
			return fromTpl.map((f) => ({
				key: f.key,
				petunjuk_no: f.petunjuk_no,
				label: f.label,
				required: f.required,
				aliasesText: (f.aliases ?? []).join(', '),
				is_custom: Boolean(f.is_custom)
			}));
		}
		return CANONICAL_FIELDS.map((f) => ({
			key: f.key,
			petunjuk_no: f.petunjuk_no,
			label: f.label,
			required: f.required,
			aliasesText: (appService.template.aliases[f.key] ?? []).join(', '),
			is_custom: false
		}));
	}

	let sheetName = $state(appService.template.sheet_name);
	let dataStartRow = $state(appService.template.data_start_row);
	let pphRate = $state(appService.template.pph_rate_pct);
	let pphTolerance = $state(appService.template.pph_tolerance_pct);
	let exemptCodes = $state<JenisTransaksiCode[]>([...appService.template.ntpn_exempt_codes]);
	const initialFields = buildInitialFields();
	let fields = $state<EditableField[]>(initialFields);

	let newLabel = $state('');
	let newAliases = $state('');
	let newRequired = $state(false);
	let insertAfterIdx = $state<number>(initialFields.length - 1);
	let autoRenumberOnAdd = $state(true);

	let savedBanner = $state('');
	let errorBanner = $state('');
	let confirmReset = $state(false);

	// Live preview of what current tax setting produces on a Rp100,000,000 deed
	const sampleNilai = 100_000_000;
	const expectedPph = $derived(Math.round((sampleNilai * pphRate) / 100));
	const minAcceptedPct = $derived(Math.max(0, pphRate - pphTolerance));
	const maxAcceptedPct = $derived(pphRate + pphTolerance);
	const firstPetunjuk = $derived(fields[0]?.petunjuk_no ?? '(5)');
	const lastPetunjuk = $derived(fields[fields.length - 1]?.petunjuk_no ?? '(31)');

	function toggleExempt(code: JenisTransaksiCode, checked: boolean) {
		if (checked) {
			exemptCodes = Array.from(new Set([...exemptCodes, code]));
		} else {
			exemptCodes = exemptCodes.filter((c) => c !== code);
		}
	}

	function renumberFields() {
		fields = fields.map((f, idx) => ({
			...f,
			petunjuk_no: `(${idx + 5})`
		}));
	}

	function moveField(idx: number, delta: -1 | 1) {
		const target = idx + delta;
		if (target < 0 || target >= fields.length) return;
		const next = [...fields];
		const [item] = next.splice(idx, 1);
		next.splice(target, 0, item);
		fields = next;
	}

	function removeField(idx: number) {
		if (fields.length <= 1) {
			errorBanner = 'Minimal harus ada 1 kolom dalam pemetaan.';
			return;
		}
		fields = fields.filter((_, i) => i !== idx);
		if (insertAfterIdx >= fields.length) {
			insertAfterIdx = Math.max(-1, fields.length - 1);
		}
	}

	function handleAddField() {
		errorBanner = '';
		const label = newLabel.trim();
		if (!label) {
			errorBanner = 'Isi nama kolom terlebih dahulu (contoh: JENIS DAN NOMOR HAK).';
			return;
		}
		const key = slugifyKey(label, fields);
		const pos = Math.max(0, Math.min(fields.length, Number(insertAfterIdx) + 1));
		const defaultAliasList = newAliases
			.split(',')
			.map((s) => s.trim())
			.filter(Boolean);
		if (defaultAliasList.length === 0) {
			defaultAliasList.push(label.toLowerCase());
		}
		const newEntry: EditableField = {
			key,
			petunjuk_no: `(${pos + 5})`,
			label,
			required: newRequired,
			aliasesText: defaultAliasList.join(', '),
			is_custom: true
		};
		const next = [...fields];
		next.splice(pos, 0, newEntry);
		fields = autoRenumberOnAdd
			? next.map((f, idx) => ({ ...f, petunjuk_no: `(${idx + 5})` }))
			: next;
		newLabel = '';
		newAliases = '';
		newRequired = false;
		insertAfterIdx = pos;
	}

	function handleResetDefaultColumns() {
		fields = CANONICAL_FIELDS.map((f) => ({
			key: f.key,
			petunjuk_no: f.petunjuk_no,
			label: f.label,
			required: f.required,
			aliasesText: (appService.template.aliases[f.key] ?? [f.label.toLowerCase()]).join(', '),
			is_custom: false
		}));
		insertAfterIdx = fields.length - 1;
		savedBanner = 'Susunan kolom dikembalikan ke standar PMK 261/PMK.03/2016 (klik Simpan untuk menerapkan).';
	}

	async function handleSaveSettings(e: SubmitEvent) {
		e.preventDefault();
		errorBanner = '';
		if (fields.length === 0) {
			errorBanner = 'Minimal harus ada 1 kolom dalam pemetaan.';
			return;
		}

		const payloadFields: MappingFieldDef[] = fields.map((f, idx) => {
			const cleanAliases = f.aliasesText
				.split(',')
				.map((s) => s.trim())
				.filter(Boolean);
			const petunjuk = f.petunjuk_no.trim() || `(${idx + 5})`;
			if (petunjuk && !cleanAliases.some((a) => a.toLowerCase() === petunjuk.toLowerCase())) {
				cleanAliases.push(petunjuk);
			}
			return {
				key: f.key,
				petunjuk_no: petunjuk,
				label: f.label.trim() || f.key,
				required: f.required,
				default_col: idx,
				aliases: cleanAliases,
				is_custom: f.is_custom || !CANONICAL_FIELDS.some((c) => c.key === f.key)
			};
		});

		const parsedAliases: Record<string, string[]> = Object.fromEntries(
			payloadFields.map((f) => [f.key, f.aliases])
		);

		try {
			await appService.updateMappingTemplate({
				sheet_name: sheetName.trim() || 'Format',
				data_start_row: Number(dataStartRow) || 8,
				pph_rate_pct: Number(pphRate) || 2.5,
				pph_tolerance_pct: Number(pphTolerance) || 0.05,
				ntpn_exempt_codes: exemptCodes,
				aliases: parsedAliases,
				fields: payloadFields
			});
			fields = buildInitialFields();
			savedBanner = `Konfigurasi template (${payloadFields.length} kolom) & aturan anomali berhasil disimpan (${formatDateTimeID(new Date().toISOString())}).`;
			setTimeout(() => (savedBanner = ''), 5000);
		} catch (err) {
			errorBanner = err instanceof Error ? err.message : 'Gagal menyimpan konfigurasi pemetaan.';
		}
	}

	function handleResetSimulation() {
		appService.resetDemoData();
		sheetName = appService.template.sheet_name;
		dataStartRow = appService.template.data_start_row;
		pphRate = appService.template.pph_rate_pct;
		pphTolerance = appService.template.pph_tolerance_pct;
		exemptCodes = [...appService.template.ntpn_exempt_codes];
		fields = buildInitialFields();
		insertAfterIdx = fields.length - 1;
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
		<p class="title-sub">Atur urutan, tambah/hapus kolom sesuai format Excel PPAT (default PMK 261/PMK.03/2016) dan batas toleransi PPh final.</p>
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

{#if errorBanner}
	<div
		role="alert"
		style="padding: 10px 14px; border-radius: var(--radius-card); background: var(--pill-negative-bg); color: var(--pill-negative-ink); margin-bottom: var(--gap); font-size: 13px;"
	>
		{errorBanner}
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

	<!-- SECTION 2: DYNAMIC COLUMN ORDER & ALIASES -->
	<div style="padding: 32px 0; border-bottom: 1px solid var(--border); display: grid; gap: 18px;">
		<div style="display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 12px;">
			<div style="max-width: 680px;">
				<h2 style="font-size: 16px; font-weight: 600; margin-bottom: 6px;">
					Susunan kolom & kamus alias header Excel {firstPetunjuk}–{lastPetunjuk}
				</h2>
				<p style="font-size: 14px; color: var(--muted);">
					Tambah kolom baru (mis. <strong>JENIS DAN NOMOR HAK</strong> di kolom O / <code class="mono-id">(19)</code>), hapus kolom yang tidak dipakai, atau geser urutan dengan tombol <strong>↑ / ↓</strong>. Huruf kolom Excel akan menyesuaikan otomatis.
				</p>
			</div>
			<div style="display: flex; flex-wrap: wrap; gap: 8px;">
				<button type="button" class="btn" onclick={renumberFields} title="Beri nomor (5), (6), ... berurutan">
					Urutkan nomor (5)..({fields.length + 4})
				</button>
				<button type="button" class="btn" onclick={handleResetDefaultColumns}>
					Reset standar PMK 261
				</button>
				<button type="submit" class="btn btn-primary">Simpan konfigurasi pemetaan</button>
			</div>
		</div>

		<!-- Add / Insert column panel -->
		<div
			style="background: var(--active); border: 1px solid #bfd7fb; border-radius: 14px; padding: 16px; display: grid; gap: 12px;"
		>
			<div style="font-size: 13px; font-weight: 600; color: var(--accent);">
				+ Tambah atau sisipkan kolom baru
			</div>
			<div style="display: grid; grid-template-columns: minmax(180px, 1.3fr) minmax(180px, 1.4fr) minmax(200px, 1.2fr) auto; gap: 10px; align-items: end;">
				<div class="form-field">
					<label for="new-col-label" style="font-size: 12px;">Nama kolom</label>
					<input
						id="new-col-label"
						class="form-input"
						type="text"
						placeholder="Contoh: JENIS DAN NOMOR HAK"
						bind:value={newLabel}
					/>
				</div>
				<div class="form-field">
					<label for="new-col-aliases" style="font-size: 12px;">Alias / sinonim header (pisah koma)</label>
					<input
						id="new-col-aliases"
						class="form-input"
						type="text"
						placeholder="jenis dan nomor hak, nomor hak, shm"
						bind:value={newAliases}
					/>
				</div>
				<div class="form-field">
					<label for="new-col-pos" style="font-size: 12px;">Sisipkan setelah</label>
					<select id="new-col-pos" class="control-select" style="width: 100%; height: 40px;" bind:value={insertAfterIdx}>
						<option value={-1}>Paling awal (Kolom A)</option>
						{#each fields as f, i (f.key)}
							<option value={i}>
								{colIndexToLetter(i)} · {f.petunjuk_no} {f.label}
							</option>
						{/each}
					</select>
				</div>
				<button type="button" class="btn btn-primary" style="height: 40px;" onclick={handleAddField}>
					+ Tambah
				</button>
			</div>
			<div style="display: flex; flex-wrap: wrap; gap: 18px; font-size: 12px; color: var(--text);">
				<label style="display: inline-flex; align-items: center; gap: 6px; cursor: pointer;">
					<input type="checkbox" bind:checked={autoRenumberOnAdd} />
					<span>Otomatis geser nomor indeks petunjuk <code class="mono-id">(5)..(N)</code></span>
				</label>
				<label style="display: inline-flex; align-items: center; gap: 6px; cursor: pointer;">
					<input type="checkbox" bind:checked={newRequired} />
					<span>Tandai sebagai kolom wajib</span>
				</label>
			</div>
		</div>

		<!-- Dynamic column list -->
		<div style="background: var(--raised); border: 1px solid var(--border); border-radius: 16px; overflow: hidden;">
			<div class="table-wrap">
				<table class="data-table" style="min-width: 820px;">
					<thead>
						<tr>
							<th style="width: 68px; text-align: center;">Kol.</th>
							<th style="width: 92px;">No. indeks</th>
							<th style="width: 240px;">Nama kolom</th>
							<th>Alias pencocokan fuzzy (pisah koma)</th>
							<th style="width: 72px; text-align: center;">Wajib</th>
							<th style="width: 148px; text-align: right;">Urutan / Hapus</th>
						</tr>
					</thead>
					<tbody>
						{#each fields as field, idx (field.key)}
							<tr style="background: {field.is_custom ? '#fffdf5' : 'var(--surface)'};">
								<td style="text-align: center; font-weight: 700; color: var(--accent);" class="mono-id">
									{colIndexToLetter(idx)}
								</td>
								<td>
									<input
										class="form-input mono-id"
										style="height: 34px; padding: 0 8px; font-size: 12px;"
										type="text"
										aria-label="Nomor petunjuk untuk {field.label}"
										bind:value={field.petunjuk_no}
									/>
								</td>
								<td>
									<input
										class="form-input"
										style="height: 34px; padding: 0 8px; font-size: 13px; font-weight: 500;"
										type="text"
										aria-label="Nama kolom ke-{idx + 1}"
										bind:value={field.label}
									/>
									{#if field.is_custom}
										<div style="font-size: 11px; color: var(--warning); margin-top: 2px;">Kolom tambahan</div>
									{/if}
								</td>
								<td>
									<input
										class="form-input"
										style="height: 34px; padding: 0 8px; font-size: 12px;"
										type="text"
										aria-label="Alias untuk {field.label}"
										bind:value={field.aliasesText}
									/>
								</td>
								<td style="text-align: center;">
									<input
										type="checkbox"
										aria-label="Wajib untuk {field.label}"
										bind:checked={field.required}
									/>
								</td>
								<td style="text-align: right; white-space: nowrap;">
									<div style="display: inline-flex; gap: 4px;">
										<button
											type="button"
											class="btn"
											style="height: 30px; min-height: 30px; padding: 0 8px; font-size: 12px;"
											disabled={idx === 0}
											onclick={() => moveField(idx, -1)}
											title="Geser ke atas (kolom sebelumnya)"
										>↑</button>
										<button
											type="button"
											class="btn"
											style="height: 30px; min-height: 30px; padding: 0 8px; font-size: 12px;"
											disabled={idx === fields.length - 1}
											onclick={() => moveField(idx, 1)}
											title="Geser ke bawah (kolom berikutnya)"
										>↓</button>
										<button
											type="button"
											class="btn"
											style="height: 30px; min-height: 30px; padding: 0 8px; font-size: 12px; color: var(--negative); border-color: #f5c2c4;"
											onclick={() => removeField(idx)}
											title={CORE_REQUIRED_KEYS.has(field.key) ? 'Perhatian: kolom inti diperlukan saat validasi unggahan' : 'Hapus kolom'}
										>Hapus</button>
									</div>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			<div style="display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; padding: 12px 16px; border-top: 1px solid var(--border); font-size: 12px; color: var(--muted);">
				<span>Total <strong>{fields.length}</strong> kolom aktif · Ambang kemiripan fuzzy otomatis: ≥ 76% (Dice bigram similarity).</span>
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
