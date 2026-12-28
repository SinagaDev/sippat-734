<script lang="ts">
	import { formatInt, MONTH_SHORT_ID } from '$lib/format';
	import type { ComplianceRow } from '$lib/types';

	interface Props {
		rows: ComplianceRow[];
		year: number;
		selectedMonth: number | null;
		showSection?: boolean;
		onSelectCell?: (ppatId: number, month: number) => void;
	}

	let { rows, year, selectedMonth, showSection = false, onSelectCell }: Props = $props();
</script>

<section class="panel">
	<div class="panel-header">
		<div>
			<h2>Kepatuhan pelaporan PPAT · {year}</h2>
			<div class="panel-meta">Pilih sel untuk memfilter laporan bulanan</div>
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
						<th class="num-col">Bulan lapor</th>
					</tr>
				</thead>
				<tbody>
					{#each rows as row (row.ppat_id)}
						<tr>
							<td>
								<span style="font-weight: 500;">{row.nama_notaris}</span>
								<span class="cell-sub">
									<span class="mono-id">{row.nik_notaris}</span>
									{#if showSection}
										· {row.section_name ?? 'Belum ditugaskan'}
									{/if}
								</span>
							</td>
							{#each row.months as cell (cell.month)}
								<td style="text-align: center; padding: 8px 4px;">
									{#if cell.status === 'REPORTED'}
										<button
											type="button"
											onclick={() => onSelectCell?.(row.ppat_id, cell.month)}
											title="{row.nama_notaris} — {MONTH_SHORT_ID[cell.month - 1]} {year}: {cell.akta_count} akta"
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
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</section>
