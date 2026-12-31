<script lang="ts">
	import { onDestroy, onMount, tick } from 'svelte';

	interface OptionItem {
		index: number;
		value: string;
		label: string;
		disabled: boolean;
		selected: boolean;
		isPlaceholder: boolean;
		groupLabel: string | null;
	}

	let activeSelect = $state<HTMLSelectElement | null>(null);
	let options = $state<OptionItem[]>([]);
	let query = $state('');
	let activeIdx = $state(0);
	let open = $state(false);
	let menuEl = $state<HTMLDivElement | null>(null);
	let searchEl = $state<HTMLInputElement | null>(null);
	let listEl = $state<HTMLDivElement | null>(null);
	let menuStyle = $state('');
	let placement = $state<'bottom' | 'top'>('bottom');
	let observer: MutationObserver | null = null;

	const searchable = $derived(options.length > 7);

	const filtered = $derived.by(() => {
		const q = query.trim().toLowerCase();
		if (!q) return options;
		return options.filter(
			(o) =>
				o.label.toLowerCase().includes(q) ||
				(o.groupLabel?.toLowerCase().includes(q) ?? false)
		);
	});

	function isEnhanceable(el: EventTarget | null): el is HTMLSelectElement {
		if (!(el instanceof HTMLSelectElement)) return false;
		if (el.disabled || el.multiple || el.size > 1) return false;
		if (el.dataset.nativeSelect !== undefined) return false;
		return true;
	}

	function readOptions(select: HTMLSelectElement): OptionItem[] {
		const out: OptionItem[] = [];
		const list = select.options;
		for (let i = 0; i < list.length; i++) {
			const opt = list[i];
			const parent = opt.parentElement;
			const groupLabel = parent instanceof HTMLOptGroupElement ? parent.label : null;
			const text = (opt.textContent ?? opt.label ?? '').replace(/\s+/g, ' ').trim();
			out.push({
				index: i,
				value: opt.value,
				label: text || opt.value || '—',
				disabled: opt.disabled || (parent instanceof HTMLOptGroupElement && parent.disabled),
				selected: opt.selected,
				isPlaceholder: opt.value === '' && (text.startsWith('—') || text.startsWith('-')),
				groupLabel
			});
		}
		return out;
	}

	function positionMenu(select: HTMLSelectElement) {
		const rect = select.getBoundingClientRect();
		const vw = window.innerWidth;
		const vh = window.innerHeight;
		const margin = 8;
		const gap = 6;
		const minWidth = Math.min(Math.max(rect.width, 220), vw - margin * 2);
		const maxWidth = Math.min(Math.max(rect.width, 320), vw - margin * 2);

		const spaceBelow = vh - rect.bottom - margin - gap;
		const spaceAbove = rect.top - margin - gap;
		const estHeight = Math.min(340, options.length * 36 + (searchable ? 52 : 16));
		const openTop = spaceBelow < Math.min(estHeight, 220) && spaceAbove > spaceBelow;
		placement = openTop ? 'top' : 'bottom';

		const maxH = Math.max(140, Math.min(320, (openTop ? spaceAbove : spaceBelow)));
		let left = rect.left;
		if (left + minWidth > vw - margin) {
			left = Math.max(margin, vw - margin - minWidth);
		}
		if (left < margin) left = margin;

		const availableRight = vw - margin - left;
		const clampedMaxW = Math.min(maxWidth, availableRight);

		if (openTop) {
			menuStyle = `left:${Math.round(left)}px;bottom:${Math.round(vh - rect.top + gap)}px;min-width:${Math.round(minWidth)}px;max-width:${Math.round(clampedMaxW)}px;--sel-max-h:${Math.round(maxH)}px;`;
		} else {
			menuStyle = `left:${Math.round(left)}px;top:${Math.round(rect.bottom + gap)}px;min-width:${Math.round(minWidth)}px;max-width:${Math.round(clampedMaxW)}px;--sel-max-h:${Math.round(maxH)}px;`;
		}
	}

	function scrollActiveIntoView() {
		if (!listEl) return;
		const btn = listEl.querySelector<HTMLButtonElement>(`[data-opt-pos="${activeIdx}"]`);
		btn?.scrollIntoView({ block: 'nearest' });
	}

	async function openFor(select: HTMLSelectElement) {
		if (activeSelect === select && open) {
			closeMenu(true);
			return;
		}
		if (activeSelect) {
			delete activeSelect.dataset.selectOpen;
		}
		activeSelect = select;
		select.dataset.selectOpen = 'true';
		query = '';
		options = readOptions(select);
		const selIdx = options.findIndex((o) => o.selected && !o.disabled);
		activeIdx = selIdx >= 0 ? selIdx : Math.max(0, options.findIndex((o) => !o.disabled));
		open = true;
		positionMenu(select);
		await tick();
		if (activeSelect !== select || !open) return;
		positionMenu(select);
		if (searchable && searchEl) {
			searchEl.focus({ preventScroll: true });
		} else {
			menuEl?.focus({ preventScroll: true });
		}
		scrollActiveIntoView();
	}

	function closeMenu(returnFocus = false) {
		const prev = activeSelect;
		open = false;
		activeSelect = null;
		query = '';
		if (prev) {
			delete prev.dataset.selectOpen;
			if (returnFocus && document.body.contains(prev)) {
				prev.focus({ preventScroll: true });
			}
		}
	}

	function selectOption(item: OptionItem) {
		if (!activeSelect || item.disabled) return;
		const select = activeSelect;
		const changed = select.selectedIndex !== item.index;
		select.selectedIndex = item.index;
		if (changed) {
			select.dispatchEvent(new Event('input', { bubbles: true }));
			select.dispatchEvent(new Event('change', { bubbles: true }));
		}
		closeMenu(true);
	}

	function moveActive(step: number) {
		if (!filtered.length) return;
		let next = activeIdx;
		for (let i = 0; i < filtered.length; i++) {
			next = (next + step + filtered.length) % filtered.length;
			if (!filtered[next].disabled) {
				activeIdx = next;
				scrollActiveIntoView();
				return;
			}
		}
	}

	function onDocumentMouseDown(e: MouseEvent) {
		if (e.button !== 0) return;
		const target = e.target as Node | null;
		if (open && menuEl && target && menuEl.contains(target)) {
			return;
		}
		if (isEnhanceable(target)) {
			e.preventDefault();
			target.focus({ preventScroll: true });
			openFor(target);
			return;
		}
		if (open) {
			closeMenu(false);
		}
	}

	function onDocumentKeyDown(e: KeyboardEvent) {
		if (open) {
			if (e.key === 'Escape') {
				e.preventDefault();
				e.stopPropagation();
				closeMenu(true);
				return;
			}
			if (e.key === 'ArrowDown') {
				e.preventDefault();
				e.stopPropagation();
				moveActive(1);
				return;
			}
			if (e.key === 'ArrowUp') {
				e.preventDefault();
				e.stopPropagation();
				moveActive(-1);
				return;
			}
			if (e.key === 'Home') {
				e.preventDefault();
				const first = filtered.findIndex((o) => !o.disabled);
				if (first >= 0) {
					activeIdx = first;
					scrollActiveIntoView();
				}
				return;
			}
			if (e.key === 'End') {
				e.preventDefault();
				for (let i = filtered.length - 1; i >= 0; i--) {
					if (!filtered[i].disabled) {
						activeIdx = i;
						scrollActiveIntoView();
						break;
					}
				}
				return;
			}
			if (e.key === 'Enter' || (e.key === ' ' && e.target !== searchEl)) {
				e.preventDefault();
				e.stopPropagation();
				const item = filtered[activeIdx];
				if (item) selectOption(item);
				return;
			}
			if (e.key === 'Tab') {
				closeMenu(false);
			}
			return;
		}

		if (
			isEnhanceable(e.target) &&
			(e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === ' ' || e.key === 'Enter')
		) {
			if (e.altKey || e.ctrlKey || e.metaKey) return;
			e.preventDefault();
			openFor(e.target);
		}
	}

	function onDocumentScroll(e: Event) {
		if (!open || !activeSelect) return;
		if (menuEl && e.target instanceof Node && menuEl.contains(e.target)) return;
		if (!document.body.contains(activeSelect)) {
			closeMenu(false);
			return;
		}
		positionMenu(activeSelect);
	}

	function onWindowResize() {
		if (!open || !activeSelect) return;
		positionMenu(activeSelect);
	}

	$effect(() => {
		// Reset highlighted item whenever filter changes
		query;
		if (!open) return;
		const firstSel = filtered.findIndex((o) => o.selected && !o.disabled);
		const firstEn = filtered.findIndex((o) => !o.disabled);
		activeIdx = firstSel >= 0 ? firstSel : Math.max(0, firstEn);
	});

	onMount(() => {
		document.addEventListener('mousedown', onDocumentMouseDown, true);
		document.addEventListener('keydown', onDocumentKeyDown, true);
		document.addEventListener('scroll', onDocumentScroll, true);
		window.addEventListener('resize', onWindowResize);
		observer = new MutationObserver(() => {
			if (activeSelect && !document.body.contains(activeSelect)) {
				closeMenu(false);
			}
		});
		observer.observe(document.body, { childList: true, subtree: true });
	});

	onDestroy(() => {
		if (typeof document !== 'undefined') {
			document.removeEventListener('mousedown', onDocumentMouseDown, true);
			document.removeEventListener('keydown', onDocumentKeyDown, true);
			document.removeEventListener('scroll', onDocumentScroll, true);
			window.removeEventListener('resize', onWindowResize);
		}
		observer?.disconnect();
		if (activeSelect) delete activeSelect.dataset.selectOpen;
	});
</script>

{#if open && activeSelect}
	<div
		bind:this={menuEl}
		class="sel-popover {placement === 'top' ? 'from-top' : 'from-bottom'}"
		style={menuStyle}
		role="listbox"
		tabindex="-1"
		aria-label={activeSelect.getAttribute('aria-label') ?? 'Pilihan'}
	>
		{#if searchable}
			<div class="sel-search-wrap">
				<svg class="sel-search-icon" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
					<circle cx="11" cy="11" r="7" />
					<path d="m20 20-3.5-3.5" stroke-linecap="round" />
				</svg>
				<input
					bind:this={searchEl}
					type="search"
					class="sel-search-input"
					placeholder="Cari pilihan..."
					aria-label="Cari pilihan"
					bind:value={query}
				/>
			</div>
		{/if}

		<div bind:this={listEl} class="sel-list">
			{#if filtered.length === 0}
				<div class="sel-empty">Tidak ada pilihan yang cocok</div>
			{:else}
				{#each filtered as item, pos (item.index)}
					{#if item.groupLabel && (pos === 0 || filtered[pos - 1].groupLabel !== item.groupLabel)}
						<div class="sel-group-label">{item.groupLabel}</div>
					{/if}
					<button
						type="button"
						role="option"
						class={[
							'sel-option',
							item.selected && 'is-selected',
							pos === activeIdx && 'is-active',
							item.isPlaceholder && 'is-placeholder'
						]}
						disabled={item.disabled}
						aria-selected={item.selected}
						data-opt-pos={pos}
						onmouseenter={() => { if (!item.disabled) activeIdx = pos; }}
						onclick={() => selectOption(item)}
					>
						<span class="sel-option-label">{item.label}</span>
						{#if item.selected}
							<svg class="sel-check" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.4" aria-hidden="true">
								<path d="m5 12 5 5L20 7" stroke-linecap="round" stroke-linejoin="round" />
							</svg>
						{/if}
					</button>
				{/each}
			{/if}
		</div>
	</div>
{/if}

<style>
	.sel-popover {
		position: fixed;
		z-index: 120;
		display: flex;
		flex-direction: column;
		padding: 6px;
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: 12px;
		box-shadow:
			0 18px 40px -10px rgba(6, 31, 73, 0.2),
			0 4px 12px -2px rgba(6, 31, 73, 0.08);
		outline: none;
		animation: sel-enter 160ms var(--ease-out);
	}
	.sel-popover.from-top {
		animation-name: sel-enter-top;
	}
	@keyframes sel-enter {
		from { opacity: 0; transform: translateY(-4px) scale(0.985); }
		to { opacity: 1; transform: translateY(0) scale(1); }
	}
	@keyframes sel-enter-top {
		from { opacity: 0; transform: translateY(4px) scale(0.985); }
		to { opacity: 1; transform: translateY(0) scale(1); }
	}
	.sel-search-wrap {
		position: relative;
		padding: 2px 2px 6px;
		border-bottom: 1px solid var(--rule);
		margin-bottom: 4px;
	}
	.sel-search-icon {
		position: absolute;
		left: 11px;
		top: 11px;
		color: var(--faint);
		pointer-events: none;
	}
	.sel-search-input {
		width: 100%;
		height: 32px;
		padding: 0 10px 0 30px;
		border: 1px solid var(--border);
		border-radius: 8px;
		background: var(--raised);
		color: var(--text);
		font-size: 13px;
		outline: none;
		transition: border-color var(--t-hover) ease, background-color var(--t-hover) ease, box-shadow var(--t-hover) ease;
	}
	.sel-search-input:focus {
		background: var(--surface);
		border-color: var(--accent);
		box-shadow: 0 0 0 3px rgba(17, 87, 176, 0.12);
	}
	.sel-list {
		overflow-y: auto;
		max-height: var(--sel-max-h, 280px);
		display: grid;
		gap: 2px;
		scrollbar-width: thin;
		scrollbar-color: #cbd5e1 transparent;
	}
	.sel-group-label {
		padding: 6px 10px 4px;
		font-size: 11px;
		font-weight: 600;
		color: var(--faint);
	}
	.sel-option {
		width: 100%;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		min-height: 36px;
		padding: 7px 10px;
		border: 0;
		border-radius: 7px;
		background: transparent;
		color: var(--text);
		font-size: 13px;
		line-height: 18px;
		text-align: left;
		cursor: pointer;
		transition: background-color 110ms ease, color 110ms ease;
	}
	.sel-option.is-placeholder {
		color: var(--muted);
	}
	.sel-option.is-active {
		background: var(--raised);
	}
	.sel-option.is-selected {
		background: var(--active);
		color: var(--primary);
		font-weight: 500;
	}
	.sel-option.is-selected.is-active {
		background: #d8e7ff;
	}
	.sel-option:disabled {
		color: var(--faint);
		opacity: 0.6;
		cursor: not-allowed;
		background: transparent;
	}
	.sel-option-label {
		min-width: 0;
		overflow-wrap: anywhere;
	}
	.sel-check {
		flex: none;
		color: var(--accent);
	}
	.sel-empty {
		padding: 16px 10px;
		text-align: center;
		font-size: 12px;
		color: var(--muted);
	}
	@media (prefers-reduced-motion: reduce) {
		.sel-popover {
			animation: none;
		}
	}
</style>
