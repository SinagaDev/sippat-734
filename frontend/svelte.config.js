import adapterNode from '@sveltejs/adapter-node';
import adapterStatic from '@sveltejs/adapter-static';
import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';

const useStatic = process.env.SVELTE_ADAPTER === 'static';

/** @type {import('@sveltejs/kit').Config} */
const config = {
	preprocess: vitePreprocess(),
	kit: {
		adapter: useStatic
			? adapterStatic({
					pages: 'build-static',
					assets: 'build-static',
					fallback: 'index.html'
				})
			: adapterNode({
					out: 'build'
				})
	}
};

export default config;
