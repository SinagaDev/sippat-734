<script lang="ts" generics="T extends string | number">
	import type { MultiSelectOption } from '$lib/types';

	let {
		options,
		selected,
		placeholder = 'Semua',
		searchPlaceholder = 'Cari...',
		searchable = options.length > 6,
		onchange
	}: {
		options: MultiSelectOption<T>[];
		selected: T[];
		placeholder?: string;
		searchPlaceholder?: string;
		searchable?: boolean;
		onchange: (values: T[]) => void;
	} = $props();

	let menu: HTMLDetailsElement;
	let query = $state('');

	const filtered = $derived.by(() => {
		const q = query.trim().toLowerCase();
		if (!q) return options;
		return options.filter(
			(o) => o.label.toLowerCase().includes(q) || (o.sublabel?.toLowerCase().includes(q) ?? false)
		);
	});

	const label = $derived.by(() => {
		if (!selected.length) return placeholder;
		const matched = options.filter((o) => selected.includes(o.value)).map((o) => o.label);
		if (matched.length === 1) return matched[0];
		if (matched.length === 2) return matched.join(', ');
		return `${matched.length} dipilih`;
	});

	function toggleValue(value: T, checked: boolean) {
		const next = checked
			? Array.from(new Set([...selected, value]))
			: selected.filter((v) => v !== value);
		onchange(next);
	}
</script>

<svelte:window
	onpointerdown={(e) => { if (menu && !menu.contains(e.target as Node)) menu.open = false; }}
	onkeydown={(e) => {
		if (menu?.open && e.key === 'Escape') {
			menu.open = false;
			menu.querySelector('summary')?.focus();
		}
	}}
/>

<details
	bind:this={menu}
	onfocusout={(e) => { if (e.relatedTarget && !menu.contains(e.relatedTarget as Node)) menu.open = false; }}
>
	<summary class={selected.length > 0 ? 'control-select active' : 'control-select'} title={label}>
		<span class="summary-text">{label}</span>
		{#if selected.length > 0}
			<span class="badge num">{selected.length}</span>
		{/if}
	</summary>
	<div class="options">
		{#if searchable}
			<div class="search-wrap">
				<input
					type="search"
					class="control-input"
					style="width: 100%; height: 32px; font-size: 12px;"
					placeholder={searchPlaceholder}
					bind:value={query}
				/>
			</div>
		{/if}
		<div class="actions-row">
			<button type="button" class="btn-link" disabled={!selected.length} onclick={() => onchange([])}>
				Semua / Reset
			</button>
			{#if filtered.length > 0 && filtered.length <= 50}
				<button
					type="button"
					class="btn-link"
					onclick={() => onchange(Array.from(new Set([...selected, ...filtered.map((o) => o.value)])))}
				>
					Pilih hasil ({filtered.length})
				</button>
			{/if}
		</div>
		<div class="list">
			{#if filtered.length === 0}
				<div class="empty">Tidak ada opsi cocok</div>
			{:else}
				{#each filtered as opt (opt.value)}
					<label>
						<input
							type="checkbox"
							checked={selected.includes(opt.value)}
							onchange={(e) => toggleValue(opt.value, e.currentTarget.checked)}
						/>
						<span class="opt-text">
							<span>{opt.label}</span>
							{#if opt.sublabel}
								<span class="opt-sub">{opt.sublabel}</span>
							{/if}
						</span>
					</label>
				{/each}
			{/if}
		</div>
	</div>
</details>

<style>
	details { position: relative; max-width: 100%; }
	summary {
		display: inline-flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		min-width: 148px;
		max-width: 240px;
		min-height: var(--control-height);
		padding-block: 4px;
	}
	summary.active {
		border-color: var(--accent);
		background: var(--active);
		color: var(--primary);
		font-weight: 500;
	}
	summary::-webkit-details-marker { display: none; }
	summary::after {
		content: '';
		width: 7px;
		height: 7px;
		border: solid currentColor;
		border-width: 0 1.5px 1.5px 0;
		transform: rotate(45deg);
		flex: none;
		margin-left: 2px;
	}
	.summary-text {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
		flex: 1;
	}
	.badge {
		display: inline-grid;
		place-items: center;
		min-width: 18px;
		height: 18px;
		padding: 0 5px;
		border-radius: 999px;
		background: var(--primary);
		color: #fff;
		font-size: 11px;
		font-weight: 600;
	}
	.options {
		position: absolute;
		z-index: 25;
		top: calc(100% + 6px);
		left: 0;
		width: max(100%, 260px);
		max-width: 340px;
		padding: 6px;
		background: #fff;
		border: 1px solid var(--border);
		border-radius: 10px;
		box-shadow: 0 8px 24px rgba(16, 39, 72, 0.14);
	}
	.search-wrap { padding: 2px 2px 6px; }
	.actions-row {
		display: flex;
		justify-content: space-between;
		align-items: center;
		padding: 4px 6px 6px;
		border-bottom: 1px solid var(--rule);
		font-size: 12px;
	}
	.actions-row :global(.btn-link) { font-size: 12px; }
	.actions-row :global(.btn-link:disabled) { color: var(--faint); cursor: default; text-decoration: none; }
	.list { max-height: 260px; overflow-y: auto; padding-top: 4px; }
	label {
		display: flex;
		gap: 8px;
		align-items: flex-start;
		padding: 7px 8px;
		border-radius: 6px;
		font-size: 13px;
		cursor: pointer;
	}
	label:hover, label:has(:checked) { background: var(--raised); }
	input { width: 15px; height: 15px; margin-top: 2px; flex: none; }
	.opt-text { display: grid; gap: 1px; min-width: 0; }
	.opt-sub { font-size: 11px; color: var(--muted); }
	.empty { padding: 14px 8px; text-align: center; font-size: 12px; color: var(--muted); }
	@media (max-width: 740px) {
		details, summary, .options { width: 100%; max-width: 100%; }
	}
</style>
