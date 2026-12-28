<script lang="ts">
	import { goto } from '$app/navigation';
	import { appService } from '$lib/api/store.svelte';

	$effect(() => {
		if (!appService.initialized) return;
		if (appService.currentUser) {
			goto(appService.defaultLandingPath(appService.currentUser.role));
		} else {
			goto('/login');
		}
	});
</script>

<div style="padding: 24px;">
	<h1>Memuat SIPPAT 734</h1>
</div>
