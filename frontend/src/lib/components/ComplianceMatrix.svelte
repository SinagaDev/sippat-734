<script lang="ts">
	import { appService } from '$lib/api/store.svelte';
	import { formatIDR, formatInt, formatPct, MONTH_SHORT_ID } from '$lib/format';
	import type { ComplianceRow, SectionKey } from '$lib/types';

	interface Props {
		rows: ComplianceRow[];
		year: number;
		selectedMonth: number | null;
		showSection?: boolean;
		sectionIds?: SectionKey[];
		ppatIds?: number[];
		onSelectCell?: (ppatId: number, month: number) => void;
	}

	let {
		rows,
		year,
		selectedMonth,
		showSection = false,
		sectionIds = [],
		ppatIds = [],
		onSelectCell
	}: Props = $props();
	let expandedPpatId = $state<number | null>(null);
	let exporting = $state(false);

	function rowTotalAkta(row: ComplianceRow): number {
		if (typeof row.total_akta_year === 'number') return row.total_akta_year;
		return row.months.reduce((sum, m) => sum + (m.akta_count || 0), 0);
	}

	function rowTotalNilai(row: ComplianceRow): number {
		if (typeof row.total_nilai_pengalihan === 'number') return row.total_nilai_pengalihan;
		return row.months.reduce((sum, m) => sum + (m.nilai_pengalihan || 0), 0);
	}

	function rowTotalSetoran(row: ComplianceRow): number {
		if (typeof row.total_setoran === 'number') return row.total_setoran;
		return row.months.reduce((sum, m) => sum + (m.total_setoran || 0), 0);
	}

	function toggleExpand(ppatId: number) {
		expandedPpatId = expandedPpatId === ppatId ? null : ppatId;
	}

	async function exportComplianceExcel() {
		if (!rows.length || exporting) return;
		exporting = true;
		try {
			await appService.downloadComplianceExcel(year, sectionIds, ppatIds);
		} catch (err) {
			appService.showToast(
				err instanceof Error ? err.message : 'Gagal mengekspor Excel kepatuhan.',
				'error'
			);
		} finally {
			exporting = false;
		}
	}
</script>

<section class="panel">
	<div class="panel-header">
		<div>
			<h2>Kepatuhan pelaporan PPAT · {year}</h2>
			<div class="panel-meta">Klik nama PPAT atau jumlah akta untuk membuka rincian jenis transaksi tepat di bawahnya</div>
		</div>
		<div style="display: flex; align-items: center; gap: 14px; font-size: 12px; color: var(--muted); flex-wrap: wrap;">
			<span style="display: inline-flex; align-items: center; gap: 6px;">
				<span style="width: 12px; height: 12px; border-radius: 3px; background: var(--pill-positive-bg); border: 1px solid #b5ebd0; display: inline-block;"></span>
				<span>Sudah lapor</span>
			</span>
			<span style="display: inline-flex; align-items: center; gap: 6px;">
				<span style="width: 12px; height: 12px; border-radius: 3px; background: var(--raised); border: 1px dashed var(--control); display: inline-block;"></span>
				<span>Belum lapor</span>
			</span>
			<button
				type="button"
				class="btn"
				style="height: 32px; padding: 0 10px; font-size: 12px;"
				disabled={rows.length === 0 || exporting}
				onclick={exportComplianceExcel}
			>
				<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
					<path d="M12 3v12m-5-5 5 5 5-5M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" stroke-linecap="round" stroke-linejoin="round" />
				</svg>
				<span>{exporting ? 'Menyiapkan…' : 'Ekspor Excel'}</span>
			</button>
		</div>
	</div>

	{#if rows.length === 0}
		<div class="empty-box">Belum ada PPAT aktif pada lingkup pengawasan ini.</div>
	{:else}
		<div class="table-wrap">
			<table class="data-table">
				<thead>
					<tr>
						<th style="min-width: 240px;">PPAT / Notaris</th>
						{#each MONTH_SHORT_ID as mShort, idx (mShort)}
							<th
								class="num-col"
								style="text-align: center; min-width: 54px; {selectedMonth === idx + 1 ? 'background: var(--gold); color: var(--navy); font-weight: 700;' : ''}"
							>
								{mShort}
							</th>
						{/each}
						<th class="num-col" style="min-width: 92px;">Bulan lapor</th>
						<th class="num-col" style="min-width: 96px;">Jumlah akta</th>
						<th class="num-col" style="min-width: 142px; white-space: nowrap;">Nilai pengalihan</th>
						<th class="num-col" style="min-width: 136px; white-space: nowrap;">Setoran NTPN</th>
					</tr>
				</thead>
				<tbody>
					{#each rows as row (row.ppat_id)}
						<tr style={expandedPpatId === row.ppat_id ? 'background: var(--active);' : ''}>
							<td>
								<button
									type="button"
									class="btn-link"
									style="font-weight: 600; text-align: left; padding: 0; height: auto; min-height: 0; display: inline-flex; align-items: center; gap: 6px;"
									aria-expanded={expandedPpatId === row.ppat_id}
									onclick={() => toggleExpand(row.ppat_id)}
								>
									<span style="font-size: 11px; color: var(--muted);">{expandedPpatId === row.ppat_id ? '▾' : '▸'}</span>
									<span>{row.nama_notaris}</span>
								</button>
								<span class="cell-sub">
									<span class="mono-id">{row.nik_notaris}</span>
									{#if showSection}
										· {row.section_name ?? 'Belum ditugaskan'}
									{/if}
									{#if row.kabupaten}
										· {row.kabupaten}
									{/if}
								</span>
							</td>
							{#each row.months as cell (cell.month)}
								<td style="text-align: center; padding: 8px 4px;">
									{#if cell.status === 'REPORTED'}
										<button
											type="button"
											onclick={() => onSelectCell?.(row.ppat_id, cell.month)}
											title="{row.nama_notaris} — {MONTH_SHORT_ID[cell.month - 1]} {year}: {cell.akta_count} akta · Nilai {formatIDR(cell.nilai_pengalihan ?? 0)} · Setoran {formatIDR(cell.total_setoran ?? 0)}"
											style="width: 44px; height: 26px; border-radius: 4px; border: 1px solid #b5ebd0; background: var(--pill-positive-bg); color: var(--pill-positive-ink); font-size: 12px; font-weight: 500; cursor: pointer;"
											class="num"
										>
											{formatInt(cell.akta_count)}
										</button>
									{:else}
										<span
											title="{row.nama_notaris} — {MONTH_SHORT_ID[cell.month - 1]} {year}: Belum ada laporan"
											style="display: inline-grid; place-items: center; width: 44px; height: 26px; border-radius: 4px; border: 1px dashed var(--control); background: var(--raised); color: var(--muted); font-size: 12px;"
										>
											—
										</span>
									{/if}
								</td>
							{/each}
							<td class="num-col" style="font-weight: 500;">
								{row.reported_months}<span style="color: var(--muted); font-weight: 400;">/12</span>
							</td>
							<td class="num-col" style="font-weight: 600;">
								<button
									type="button"
									class="btn-link num"
									style="font-weight: 600; padding: 0; height: auto; min-height: 0;"
									onclick={() => toggleExpand(row.ppat_id)}
									title="Lihat rincian jenis transaksi di bawah"
								>
									{formatInt(rowTotalAkta(row))}
								</button>
							</td>
							<td class="num-col num" style="font-weight: 500; white-space: nowrap;">
								{formatIDR(rowTotalNilai(row))}
							</td>
							<td class="num-col num" style="font-weight: 500; white-space: nowrap;">
								{formatIDR(rowTotalSetoran(row))}
							</td>
						</tr>

						{#if expandedPpatId === row.ppat_id}
							<tr style="background: var(--raised);">
								<td colspan="17" style="padding: 16px 20px;">
									<div style="display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 12px;">
										<div>
											<div style="font-size: 14px; font-weight: 600; color: var(--text);">
												Rincian jenis transaksi — {row.nama_notaris} ({formatInt(rowTotalAkta(row))} akta · {year})
											</div>
											<div style="font-size: 12px; color: var(--muted); margin-top: 2px;">
												{#if row.section_name}{row.section_name}{/if}
												{#if row.ar_name} · AR: {row.ar_name}{/if}
												{#if row.kabupaten} · {row.kabupaten}{/if}
											</div>
											<div style="font-size: 12px; color: var(--text); margin-top: 4px;" class="num">
												Nilai pengalihan: <strong>{formatIDR(rowTotalNilai(row))}</strong>
												<span style="color: var(--muted);"> · </span>
												Setoran NTPN: <strong>{formatIDR(rowTotalSetoran(row))}</strong>
											</div>
										</div>
										<div style="display: flex; gap: 8px; align-items: center;">
											<a
												href="/pengawasan/transaksi?year={year}&ppat={row.ppat_id}"
												class="btn btn-primary"
												style="height: 32px; padding: 0 12px; font-size: 12px;"
											>
												Lihat semua akta PPAT →
											</a>
											<button
												type="button"
												class="btn"
												style="height: 32px; padding: 0 10px; font-size: 12px;"
												onclick={() => (expandedPpatId = null)}
											>
												Tutup
											</button>
										</div>
									</div>

									{#if !(row.jenis_breakdown?.length)}
										<div style="font-size: 13px; color: var(--muted);">
											Belum ada rincian jenis transaksi yang dapat ditampilkan pada lingkup akses ini.
										</div>
									{:else}
										<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px 18px; background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 14px;">
											{#each row.jenis_breakdown as item (item.code)}
												<div style="display: grid; gap: 4px;">
													<div style="display: flex; justify-content: space-between; font-size: 13px;">
														<span style="font-weight: 500;">{item.label}</span>
														<span class="num">
															<strong>{formatInt(item.count)}</strong> akta
															<span style="color: var(--muted);">({formatPct(rowTotalAkta(row) > 0 ? (item.count / rowTotalAkta(row)) * 100 : 0)})</span>
														</span>
													</div>
													<div style="height: 7px; background: var(--raised); border-radius: 999px; overflow: hidden;">
														<div style="height: 100%; width: {Math.min(100, rowTotalAkta(row) > 0 ? (item.count / rowTotalAkta(row)) * 100 : 0)}%; background: var(--chart-blue); border-radius: 999px;"></div>
													</div>
													<div class="num" style="display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 10px; font-size: 12px; color: var(--muted);">
														<span>Nilai: <strong style="color: var(--text); font-weight: 500;">{formatIDR(item.nilai_pengalihan ?? 0)}</strong></span>
														<span>Setoran: <strong style="color: var(--text); font-weight: 500;">{formatIDR(item.total_setoran ?? 0)}</strong></span>
													</div>
												</div>
											{/each}
										</div>
									{/if}
								</td>
							</tr>
						{/if}
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</section>
