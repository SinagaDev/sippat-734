import type { DashboardFilter, SectionKey } from './types';

export function readSections(params: URLSearchParams): SectionKey[] {
	return (params.get('section') || '').split(',').filter(Boolean)
		.map((key) => key === 'UNASSIGNED' ? key : Number(key));
}

export function detailUrl(filter: DashboardFilter, view: 'akta' | 'nilai' | 'setoran' | 'kepatuhan' = 'akta') {
	const p = new URLSearchParams({ year: String(filter.year) });
	if (filter.month) p.set('month', String(filter.month));
	if (filter.section_ids?.length) p.set('section', filter.section_ids.join(','));
	if (filter.ppat_id) p.set('ppat', String(filter.ppat_id));
	if (view === 'kepatuhan') return '/pengawasan/kepatuhan?' + p;
	if (filter.jenis_transaksi_code) p.set('jenis', filter.jenis_transaksi_code);
	if (filter.objek_kec) p.set('kec', filter.objek_kec);
	if (filter.anomaly_type) p.set('anomaly', filter.anomaly_type);
	if (view === 'nilai' || view === 'setoran') p.set('sort', view);
	return '/pengawasan/transaksi?' + p;
}
