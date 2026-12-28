<script module lang="ts">
	import * as echarts from 'echarts/core';
	import { BarChart } from 'echarts/charts';
	import { GridComponent, TooltipComponent } from 'echarts/components';
	import { SVGRenderer } from 'echarts/renderers';

	echarts.use([BarChart, GridComponent, TooltipComponent, SVGRenderer]);
</script>

<script lang="ts">
	import type { EChartsOption } from 'echarts';

	interface Props {
		option: EChartsOption;
		height?: number;
		ariaLabel: string;
		onSelect?: (params: { name: string; dataIndex: number }) => void;
	}

	let { option, height = 220, ariaLabel, onSelect }: Props = $props();
	let container = $state<HTMLDivElement | null>(null);
	let instance: echarts.ECharts | null = null;

	$effect(() => {
		if (!container) return;
		const chart = echarts.init(container, undefined, { renderer: 'svg' });
		instance = chart;

		if (onSelect) {
			chart.on('click', (params) => {
				onSelect({
					name: String(params.name ?? ''),
					dataIndex: typeof params.dataIndex === 'number' ? params.dataIndex : 0
				});
			});
		}

		const ro = new ResizeObserver(() => {
			chart.resize();
		});
		ro.observe(container);

		return () => {
			ro.disconnect();
			chart.dispose();
			instance = null;
		};
	});

	$effect(() => {
		if (instance && option) {
			instance.setOption({
				...option,
				textStyle: { fontFamily: 'Plus Jakarta Sans Variable, sans-serif' },
				animation: !window.matchMedia('(prefers-reduced-motion: reduce)').matches
			}, { notMerge: true });
		}
	});
</script>

<div
	bind:this={container}
	role="img"
	aria-label={ariaLabel}
	style="width: 100%; height: {height}px;"
></div>
