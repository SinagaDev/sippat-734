<script lang="ts">
	import { appService } from '$lib/api/store.svelte';
	import type { SectionKey } from '$lib/types';

	let { selected, onchange }: { selected: SectionKey[]; onchange: (ids: SectionKey[]) => void } = $props();
	let menu: HTMLDetailsElement;
	const options = $derived([
		...appService.db.sections.filter((s) => s.section_type === 'PENGAWASAN')
			.sort((a, b) => a.code.localeCompare(b.code, 'id', { numeric: true })),
		{ id: 'UNASSIGNED' as const, name: 'PPAT tanpa seksi' }
	]);
	const names = $derived(options.filter((s) => selected.includes(s.id)).map((s) => s.name));
	const label = $derived(names.length > 1
		? names.map((name, i) => i ? name.replace(/^Seksi Pengawasan /, '') : name).join(', ')
		: names[0] ?? 'Semua Seksi Pengawasan');
</script>

<svelte:window
	onpointerdown={(e) => { if (!menu.contains(e.target as Node)) menu.open = false; }}
	onkeydown={(e) => {
		if (menu.open && e.key === 'Escape') {
			menu.open = false;
			menu.querySelector('summary')?.focus();
		}
	}}
/>
<details bind:this={menu} onfocusout={(e) => { if (e.relatedTarget && !menu.contains(e.relatedTarget as Node)) menu.open = false; }}>
	<summary class="control-select" title={label}>{label}</summary>
	<div class="options">
		<label><input type="checkbox" checked={!selected.length} disabled={!selected.length} onchange={() => onchange([])} />Semua Seksi Pengawasan</label>
		{#each options as option (option.id)}
			<label>
				<input type="checkbox" checked={selected.includes(option.id)}
					onchange={(e) => onchange(options.map((s) => s.id).filter((id) => id === option.id ? e.currentTarget.checked : selected.includes(id)))} />
				{option.name}
			</label>
		{/each}
	</div>
</details>

<style>
	details { position: relative; max-width: 100%; }
	summary { display: flex; align-items: center; justify-content: space-between; gap: 16px; min-width: min(220px, 100%); min-height: var(--control-height); height: auto; padding-block: 6px; }
	summary::-webkit-details-marker { display: none; }
	summary::after { content: ''; width: 8px; height: 8px; border: solid currentColor; border-width: 0 1.5px 1.5px 0; transform: rotate(45deg); flex: none; }
	.options { position: absolute; z-index: 10; top: calc(100% + 6px); width: max(100%, 244px); max-height: 48svh; overflow: auto; padding: 6px; background: white; border: 1px solid var(--border); border-radius: 10px; box-shadow: 0 6px 20px #1027481a; }
	label { display: flex; gap: 10px; align-items: center; padding: 10px; font-size: 13px; cursor: pointer; }
	label:first-child { border-bottom: 1px solid var(--border); }
	label:hover, label:has(:checked) { background: var(--raised); }
	input { width: 16px; height: 16px; }
	@media (max-width: 740px) { details, .options { width: 100%; } }
</style>
