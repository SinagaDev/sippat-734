<script lang="ts">
	import { MONTH_NAMES_ID, MONTH_SHORT_ID } from '$lib/format';

	let {
		year,
		months,
		mode = 'range',
		align = 'left',
		onchange
	}: {
		year: number;
		/** Empty array = full year (YTD). Sorted 1..12. */
		months: number[];
		mode?: 'range' | 'year';
		align?: 'left' | 'right';
		onchange: (next: { year: number; months: number[] }) => void;
	} = $props();

	let open = $state(false);
	let pickerYear = $state(new Date().getFullYear());
	let rangeAnchor = $state<number | null>(null);
	let wrapEl: HTMLDivElement;

	function toggle() {
		if (!open) {
			pickerYear = year;
			rangeAnchor = null;
		}
		open = !open;
	}

	const rangeLabel = $derived.by(() => {
		if (mode === 'year' || months.length === 0 || months.length === 12) {
			return `YTD ${year}`;
		}
		if (months.length === 1) {
			return `${MONTH_NAMES_ID[months[0] - 1]} ${year}`;
		}
		const sorted = [...months].sort((a, b) => a - b);
		const isContiguous = sorted.every((m, i) => i === 0 || m === sorted[i - 1] + 1);
		if (isContiguous) {
			return `${MONTH_SHORT_ID[sorted[0] - 1]} – ${MONTH_SHORT_ID[sorted[sorted.length - 1] - 1]} ${year}`;
		}
		return `${sorted.length} bln · ${year}`;
	});

	const hintLabel = $derived.by(() => {
		if (rangeAnchor !== null) {
			return `Mulai ${MONTH_SHORT_ID[rangeAnchor - 1]} ${pickerYear} · pilih bulan akhir`;
		}
		if (pickerYear !== year) return `Tahun ${pickerYear}`;
		return rangeLabel;
	});

	function isSelected(monthNo: number): boolean {
		if (mode === 'year') return false;
		if (rangeAnchor !== null && pickerYear === year) return monthNo === rangeAnchor;
		if (pickerYear !== year) return false;
		if (months.length === 0) return false;
		return months.includes(monthNo);
	}

	function isEndpoint(monthNo: number): boolean {
		if (mode === 'year') return false;
		if (rangeAnchor !== null) return monthNo === rangeAnchor;
		if (pickerYear !== year || months.length === 0) return false;
		const sorted = [...months].sort((a, b) => a - b);
		return monthNo === sorted[0] || monthNo === sorted[sorted.length - 1];
	}

	function isInRange(monthNo: number): boolean {
		if (mode === 'year' || rangeAnchor !== null) return false;
		if (pickerYear !== year || months.length < 2) return false;
		const sorted = [...months].sort((a, b) => a - b);
		return monthNo > sorted[0] && monthNo < sorted[sorted.length - 1];
	}

	function clickMonth(monthNo: number) {
		if (mode === 'year') {
			onchange({ year: pickerYear, months: [] });
			open = false;
			return;
		}
		if (rangeAnchor === null) {
			rangeAnchor = monthNo;
			return;
		}
		const a = Math.min(rangeAnchor, monthNo);
		const b = Math.max(rangeAnchor, monthNo);
		const nextMonths = Array.from({ length: b - a + 1 }, (_, i) => a + i);
		const isFullYear = nextMonths.length === 12;
		onchange({ year: pickerYear, months: isFullYear ? [] : nextMonths });
		rangeAnchor = null;
		open = false;
	}

	function applySingleAndClose() {
		if (rangeAnchor !== null) {
			onchange({ year: pickerYear, months: [rangeAnchor] });
			rangeAnchor = null;
			open = false;
		}
	}

	function selectYtd() {
		onchange({ year: pickerYear, months: [] });
		rangeAnchor = null;
		open = false;
	}

	function selectCurrentMonth() {
		const now = new Date();
		onchange({ year: now.getFullYear(), months: [now.getMonth() + 1] });
		rangeAnchor = null;
		open = false;
	}
</script>

<svelte:window
	onpointerdown={(e) => {
		if (open && wrapEl && !wrapEl.contains(e.target as Node)) {
			rangeAnchor = null;
			open = false;
		}
	}}
	onkeydown={(e) => {
		if (open && e.key === 'Escape') {
			rangeAnchor = null;
			open = false;
		}
	}}
/>

<div class="period-picker-wrap" bind:this={wrapEl}>
	<button
		type="button"
		class={open ? 'control-select period-trigger open' : 'control-select period-trigger'}
		aria-expanded={open}
		aria-haspopup="dialog"
		aria-label="Pilih periode laporan"
		onclick={toggle}
	>
		<!-- Material Symbols: calendar_month -->
		<svg class="cal-icon" viewBox="0 -960 960 960" aria-hidden="true">
			<path d="M200-80q-33 0-56.5-23.5T120-160v-560q0-33 23.5-56.5T200-800h40v-80h80v80h320v-80h80v80h40q33 0 56.5 23.5T840-720v560q0 33-23.5 56.5T760-80H200Zm0-80h560v-400H200v400Zm0-480h560v-80H200v80Zm0 0v-80 80Zm280 240q-17 0-28.5-11.5T440-440q0-17 11.5-28.5T480-480q17 0 28.5 11.5T520-440q0 17-11.5 28.5T480-400Zm-160 0q-17 0-28.5-11.5T280-440q0-17 11.5-28.5T320-480q17 0 28.5 11.5T360-440q0 17-11.5 28.5T320-400Zm320 0q-17 0-28.5-11.5T600-440q0-17 11.5-28.5T640-480q17 0 28.5 11.5T680-440q0 17-11.5 28.5T640-400ZM480-240q-17 0-28.5-11.5T440-280q0-17 11.5-28.5T480-320q17 0 28.5 11.5T520-280q0 17-11.5 28.5T480-240Zm-160 0q-17 0-28.5-11.5T280-280q0-17 11.5-28.5T320-320q17 0 28.5 11.5T360-280q0 17-11.5 28.5T320-240Zm320 0q-17 0-28.5-11.5T600-280q0-17 11.5-28.5T640-320q17 0 28.5 11.5T680-280q0 17-11.5 28.5T640-240Z"/>
		</svg>
		<span class="num period-trigger-label">{rangeLabel}</span>
	</button>

	{#if open}
		<div class={align === 'right' ? 'month-picker align-right' : 'month-picker'} role="dialog" aria-label="Pilih rentang bulan dan tahun">
			<div class="month-picker-head">
				<div class="head-meta">
					<span class="section-kicker">{mode === 'year' ? 'Pilih tahun' : 'Pilih rentang periode'}</span>
					<strong class="num">{pickerYear}</strong>
				</div>
				<div class="month-year-actions">
					<button type="button" aria-label="Tahun sebelumnya" onclick={() => { pickerYear -= 1; rangeAnchor = null; }}>
						<svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
							<path d="m12 4-6 6 6 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
					</button>
					<button type="button" aria-label="Tahun berikutnya" onclick={() => { pickerYear += 1; rangeAnchor = null; }}>
						<svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
							<path d="m8 4 6 6-6 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
						</svg>
					</button>
				</div>
			</div>

			{#if mode === 'range'}
				<div class="month-grid">
					{#each MONTH_NAMES_ID as mName, idx (mName)}
						<button
							type="button"
							class={isEndpoint(idx + 1) || (isSelected(idx + 1) && rangeAnchor === null && months.length === 1) ? 'selected' : isInRange(idx + 1) ? 'in-range' : ''}
							aria-pressed={isEndpoint(idx + 1) || isSelected(idx + 1) || isInRange(idx + 1)}
							onclick={() => clickMonth(idx + 1)}
						>
							{mName}
						</button>
					{/each}
				</div>
			{/if}

			<div class="month-picker-foot">
				<span class="foot-hint">{hintLabel}</span>
				<div class="foot-actions">
					{#if mode === 'range' && rangeAnchor !== null}
						<button type="button" class="foot-btn" onclick={applySingleAndClose}>
							1 bulan saja
						</button>
					{:else if mode === 'range'}
						<button type="button" class="foot-btn subtle" onclick={selectCurrentMonth}>
							Bulan ini
						</button>
					{/if}
					<button type="button" class="foot-btn" onclick={selectYtd}>
						{mode === 'year' ? `Pilih ${pickerYear}` : `YTD ${pickerYear}`}
					</button>
				</div>
			</div>
		</div>
	{/if}
</div>

<style>
	.period-picker-wrap { position: relative; width: max-content; max-width: 100%; }
	.period-trigger {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		min-width: 150px;
		padding-inline: 12px;
		font-weight: 500;
	}
	.period-trigger.open {
		border-color: var(--accent);
		box-shadow: 0 0 0 2px #1157b01f;
	}
	.cal-icon {
		width: 18px;
		height: 18px;
		fill: var(--accent);
		flex: none;
	}
	.period-trigger-label { white-space: nowrap; }

	.month-picker {
		position: absolute;
		top: calc(100% + 8px);
		left: 0;
		z-index: 30;
		width: min(388px, calc(100vw - 32px));
		padding: 18px 20px;
		color: var(--text);
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: 12px;
		box-shadow: 0 12px 32px rgba(6, 31, 73, 0.16);
	}
	.month-picker.align-right {
		left: auto;
		right: 0;
	}
	.month-picker-head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 16px;
	}
	.head-meta { display: flex; flex-direction: column; gap: 2px; }
	.section-kicker { font-size: 11px; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }
	.month-picker-head strong { color: var(--text); font-size: 26px; font-weight: 700; line-height: 1.15; }
	.month-year-actions { display: flex; gap: 6px; }
	.month-year-actions button {
		width: 36px;
		height: 36px;
		display: grid;
		place-items: center;
		color: var(--text);
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: 8px;
		cursor: pointer;
	}
	.month-year-actions button:hover { background: var(--raised); }
	.month-year-actions svg { width: 18px; height: 18px; }

	.month-grid {
		margin: 14px 0 12px;
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 6px;
	}
	.month-grid button {
		min-height: 40px;
		padding: 6px 4px;
		color: var(--text);
		background: transparent;
		border: 1px solid transparent;
		border-radius: 8px;
		font-size: 13px;
		font-weight: 500;
		cursor: pointer;
		transition: background-color var(--t-hover), color var(--t-hover);
	}
	.month-grid button:hover { background: var(--raised); }
	.month-grid button.in-range {
		background: var(--active);
		color: var(--primary);
		font-weight: 600;
	}
	.month-grid button.selected {
		color: #ffffff;
		background: var(--primary);
		font-weight: 600;
	}

	.month-picker-foot {
		padding-top: 12px;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 10px;
		border-top: 1px solid var(--rule);
		font-size: 12px;
		color: var(--muted);
	}
	.foot-hint { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.foot-actions { display: flex; align-items: center; gap: 10px; flex: none; }
	.foot-btn {
		padding: 4px 8px;
		border: 0;
		border-radius: 6px;
		background: transparent;
		color: var(--accent);
		font-size: 12px;
		font-weight: 600;
		cursor: pointer;
	}
	.foot-btn:hover { background: var(--active); }
	.foot-btn.subtle { color: var(--muted); font-weight: 500; }
	.foot-btn.subtle:hover { color: var(--text); background: var(--raised); }

	@media (max-width: 740px) {
		.period-picker-wrap, .period-trigger { width: 100%; }
	}
</style>
