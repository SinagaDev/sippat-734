<script lang="ts">
	import { MONTH_NAMES_ID, MONTH_SHORT_ID } from '$lib/format';

	let {
		id = undefined,
		value = $bindable(''),
		required = false,
		placeholder = 'Pilih tanggal',
		align = 'left',
		dropUp = false
	}: {
		id?: string;
		/** ISO date string YYYY-MM-DD, or empty string. */
		value?: string;
		required?: boolean;
		placeholder?: string;
		align?: 'left' | 'right';
		dropUp?: boolean;
	} = $props();

	const WEEKDAYS = ['Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab', 'Min'];

	let open = $state(false);
	let view = $state<'month' | 'date'>('month');
	let pickerYear = $state(new Date().getFullYear());
	let pickerMonth = $state(new Date().getMonth() + 1);
	let wrapEl: HTMLDivElement;

	function parseIso(s: string): { y: number; m: number; d: number } | null {
		const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s ?? '');
		if (!m) return null;
		const y = Number(m[1]);
		const mo = Number(m[2]);
		const d = Number(m[3]);
		if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
		return { y, m: mo, d };
	}

	function toIso(y: number, m: number, d: number): string {
		return `${String(y).padStart(4, '0')}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
	}

	const parsed = $derived(parseIso(value));
	const today = new Date();
	const todayIso = toIso(today.getFullYear(), today.getMonth() + 1, today.getDate());

	const displayLabel = $derived(
		parsed ? `${String(parsed.d).padStart(2, '0')} ${MONTH_SHORT_ID[parsed.m - 1]} ${parsed.y}` : placeholder
	);

	const daysInGrid = $derived.by(() => {
		const first = new Date(pickerYear, pickerMonth - 1, 1);
		// Monday-first offset: Sun(0) -> 6, Mon(1) -> 0, ...
		const startOffset = (first.getDay() + 6) % 7;
		const totalDays = new Date(pickerYear, pickerMonth, 0).getDate();
		const cells: { day: number; inMonth: boolean; iso: string }[] = [];

		const prevMonthYear = pickerMonth === 1 ? pickerYear - 1 : pickerYear;
		const prevMonth = pickerMonth === 1 ? 12 : pickerMonth - 1;
		const prevMonthDays = new Date(prevMonthYear, prevMonth, 0).getDate();
		for (let i = startOffset - 1; i >= 0; i--) {
			const d = prevMonthDays - i;
			cells.push({ day: d, inMonth: false, iso: toIso(prevMonthYear, prevMonth, d) });
		}
		for (let d = 1; d <= totalDays; d++) {
			cells.push({ day: d, inMonth: true, iso: toIso(pickerYear, pickerMonth, d) });
		}
		const nextMonthYear = pickerMonth === 12 ? pickerYear + 1 : pickerYear;
		const nextMonth = pickerMonth === 12 ? 1 : pickerMonth + 1;
		let nextDay = 1;
		while (cells.length % 7 !== 0) {
			cells.push({ day: nextDay, inMonth: false, iso: toIso(nextMonthYear, nextMonth, nextDay) });
			nextDay += 1;
		}
		return cells;
	});

	function toggle() {
		if (!open) {
			const p = parseIso(value);
			pickerYear = p ? p.y : today.getFullYear();
			pickerMonth = p ? p.m : today.getMonth() + 1;
			view = 'month';
		}
		open = !open;
	}

	function selectMonth(m: number) {
		pickerMonth = m;
		view = 'date';
	}

	function stepMonth(delta: number) {
		let m = pickerMonth + delta;
		let y = pickerYear;
		if (m < 1) {
			m = 12;
			y -= 1;
		} else if (m > 12) {
			m = 1;
			y += 1;
		}
		pickerMonth = m;
		pickerYear = y;
	}

	function selectDay(iso: string) {
		value = iso;
		open = false;
	}

	function pickToday() {
		value = todayIso;
		open = false;
	}

	function clearValue() {
		value = '';
		open = false;
	}
</script>

<svelte:window
	onpointerdown={(e) => {
		if (open && wrapEl && !wrapEl.contains(e.target as Node)) {
			open = false;
		}
	}}
	onkeydown={(e) => {
		if (open && e.key === 'Escape') {
			e.stopPropagation();
			open = false;
		}
	}}
/>

<div class="date-picker-wrap" bind:this={wrapEl}>
	{#if required}
		<input
			type="text"
			tabindex="-1"
			required
			{value}
			aria-hidden="true"
			class="sr-required"
		/>
	{/if}
	<button
		{id}
		type="button"
		class={['form-input date-trigger', open && 'open', !parsed && 'is-empty']}
		aria-expanded={open}
		aria-haspopup="dialog"
		onclick={toggle}
	>
		<span class="num date-trigger-label">{displayLabel}</span>
		<svg class="cal-icon" viewBox="0 -960 960 960" aria-hidden="true">
			<path d="M200-80q-33 0-56.5-23.5T120-160v-560q0-33 23.5-56.5T200-800h40v-80h80v80h320v-80h80v80h40q33 0 56.5 23.5T840-720v560q0 33-23.5 56.5T760-80H200Zm0-80h560v-400H200v400Zm0-480h560v-80H200v80Zm0 0v-80 80Z"/>
		</svg>
	</button>

	{#if open}
		<div
			class={['picker-pop', align === 'right' && 'align-right', dropUp && 'drop-up']}
			role="dialog"
			aria-label={view === 'month' ? 'Pilih bulan dan tahun' : 'Pilih tanggal'}
		>
			{#if view === 'month'}
				<div class="picker-head">
					<div class="head-meta">
						<span class="section-kicker">Pilih bulan &amp; tahun</span>
						<strong class="num">{pickerYear}</strong>
					</div>
					<div class="head-actions">
						<button type="button" aria-label="Tahun sebelumnya" onclick={() => (pickerYear -= 1)}>
							<svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
								<path d="m12 4-6 6 6 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
							</svg>
						</button>
						<button type="button" aria-label="Tahun berikutnya" onclick={() => (pickerYear += 1)}>
							<svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
								<path d="m8 4 6 6-6 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
							</svg>
						</button>
					</div>
				</div>

				<div class="month-grid">
					{#each MONTH_NAMES_ID as mName, idx (mName)}
						<button
							type="button"
							class={parsed?.y === pickerYear && parsed?.m === idx + 1 ? 'selected' : ''}
							aria-pressed={parsed?.y === pickerYear && parsed?.m === idx + 1}
							onclick={() => selectMonth(idx + 1)}
						>
							{mName}
						</button>
					{/each}
				</div>
			{:else}
				<div class="picker-head">
					<div class="head-meta">
						<button type="button" class="back-btn" onclick={() => (view = 'month')}>
							← Ganti bulan
						</button>
						<strong class="num">{MONTH_NAMES_ID[pickerMonth - 1]} {pickerYear}</strong>
					</div>
					<div class="head-actions">
						<button type="button" aria-label="Bulan sebelumnya" onclick={() => stepMonth(-1)}>
							<svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
								<path d="m12 4-6 6 6 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
							</svg>
						</button>
						<button type="button" aria-label="Bulan berikutnya" onclick={() => stepMonth(1)}>
							<svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
								<path d="m8 4 6 6-6 6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
							</svg>
						</button>
					</div>
				</div>

				<div class="weekday-row" aria-hidden="true">
					{#each WEEKDAYS as wd (wd)}
						<span>{wd}</span>
					{/each}
				</div>

				<div class="day-grid">
					{#each daysInGrid as cell (cell.iso)}
						<button
							type="button"
							class={[
								'day-cell num',
								!cell.inMonth && 'outside',
								todayIso === cell.iso && value !== cell.iso && 'today',
								value === cell.iso && 'selected'
							]}
							aria-pressed={value === cell.iso}
							onclick={() => selectDay(cell.iso)}
						>
							{cell.day}
						</button>
					{/each}
				</div>
			{/if}

			<div class="picker-foot">
				<span class="foot-hint num">
					{parsed ? displayLabel : view === 'month' ? 'Pilih bulan lalu tanggal' : 'Pilih tanggal'}
				</span>
				<div class="foot-actions">
					{#if !required && value}
						<button type="button" class="foot-btn subtle" onclick={clearValue}>Kosongkan</button>
					{/if}
					<button type="button" class="foot-btn" onclick={pickToday}>Hari ini</button>
				</div>
			</div>
		</div>
	{/if}
</div>

<style>
	.date-picker-wrap { position: relative; width: 100%; }
	.sr-required {
		position: absolute;
		width: 1px;
		height: 1px;
		opacity: 0;
		pointer-events: none;
		bottom: 0;
		left: 50%;
	}
	.date-trigger {
		width: 100%;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		text-align: left;
		cursor: pointer;
		background: var(--surface);
		font-weight: 500;
	}
	.date-trigger.is-empty { color: var(--muted); font-weight: 400; }
	.date-trigger.open {
		border-color: var(--accent);
		box-shadow: 0 0 0 2px #1157b01f;
	}
	.date-trigger-label {
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.cal-icon {
		width: 17px;
		height: 17px;
		fill: var(--accent);
		flex: none;
	}

	.picker-pop {
		position: absolute;
		top: calc(100% + 6px);
		left: 0;
		z-index: 60;
		width: min(336px, calc(100vw - 32px));
		padding: 16px 18px;
		color: var(--text);
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: 12px;
		box-shadow: 0 12px 32px rgba(6, 31, 73, 0.16);
	}
	.picker-pop.align-right { left: auto; right: 0; }
	.picker-pop.drop-up { top: auto; bottom: calc(100% + 6px); }

	.picker-head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
	}
	.head-meta { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
	.section-kicker {
		font-size: 11px;
		font-weight: 600;
		color: var(--muted);
		text-transform: uppercase;
		letter-spacing: 0.04em;
	}
	.back-btn {
		padding: 0;
		border: 0;
		background: transparent;
		color: var(--accent);
		font-size: 11px;
		font-weight: 600;
		text-align: left;
		cursor: pointer;
	}
	.back-btn:hover { text-decoration: underline; }
	.picker-head strong {
		color: var(--text);
		font-size: 20px;
		font-weight: 700;
		line-height: 1.2;
	}
	.head-actions { display: flex; gap: 6px; flex: none; }
	.head-actions button {
		width: 32px;
		height: 32px;
		display: grid;
		place-items: center;
		color: var(--text);
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: 8px;
		cursor: pointer;
	}
	.head-actions button:hover { background: var(--raised); }
	.head-actions svg { width: 16px; height: 16px; }

	.month-grid {
		margin: 12px 0 10px;
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 6px;
	}
	.month-grid button {
		min-height: 36px;
		padding: 4px;
		color: var(--text);
		background: transparent;
		border: 1px solid transparent;
		border-radius: 8px;
		font-size: 12.5px;
		font-weight: 500;
		cursor: pointer;
	}
	.month-grid button:hover { background: var(--raised); }
	.month-grid button.selected {
		color: #ffffff;
		background: var(--primary);
		font-weight: 600;
	}

	.weekday-row {
		margin-top: 12px;
		display: grid;
		grid-template-columns: repeat(7, minmax(0, 1fr));
		gap: 2px;
		text-align: center;
		font-size: 11px;
		font-weight: 600;
		color: var(--muted);
	}
	.day-grid {
		margin: 6px 0 10px;
		display: grid;
		grid-template-columns: repeat(7, minmax(0, 1fr));
		gap: 2px;
	}
	.day-cell {
		height: 34px;
		border: 1px solid transparent;
		border-radius: 8px;
		background: transparent;
		color: var(--text);
		font-size: 12.5px;
		font-weight: 500;
		cursor: pointer;
	}
	.day-cell:hover { background: var(--raised); }
	.day-cell.outside { color: var(--muted); opacity: 0.45; }
	.day-cell.today {
		border-color: var(--accent);
		color: var(--accent);
		font-weight: 600;
	}
	.day-cell.selected {
		background: var(--primary);
		color: #ffffff;
		font-weight: 600;
	}

	.picker-foot {
		padding-top: 10px;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		border-top: 1px solid var(--rule);
		font-size: 12px;
		color: var(--muted);
	}
	.foot-hint {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.foot-actions { display: flex; align-items: center; gap: 6px; flex: none; }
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
</style>
