import type { AnomalyFilterType, DashboardFilter, JenisTransaksiCode, SectionKey } from './types';

export function readSections(params: URLSearchParams): SectionKey[] {
	return (params.get('section') || '').split(',').filter(Boolean)
		.map((key) => key === 'UNASSIGNED' ? key : Number(key));
}

export function readIntList(params: URLSearchParams, ...keys: string[]): number[] {
	for (const k of keys) {
		const raw = params.get(k);
		if (raw) {
			return raw.split(',').map((s) => Number(s.trim())).filter((n) => Number.isInteger(n) && n > 0);
		}
	}
	return [];
}

export function readStrList<T extends string = string>(params: URLSearchParams, ...keys: string[]): T[] {
	for (const k of keys) {
		const raw = params.get(k);
		if (raw) {
			return raw.split(',').map((s) => s.trim()).filter(Boolean) as T[];
		}
	}
	return [];
}

export function detailUrl(filter: DashboardFilter, view: 'akta' | 'nilai' | 'setoran' | 'kepatuhan' = 'akta') {
	const p = new URLSearchParams({ year: String(filter.year) });
	if (filter.months?.length) p.set('months', filter.months.join(','));
	else if (filter.month) p.set('month', String(filter.month));
	if (filter.section_ids?.length) p.set('section', filter.section_ids.join(','));
	if (filter.ppat_ids?.length) p.set('ppats', filter.ppat_ids.join(','));
	else if (filter.ppat_id) p.set('ppat', String(filter.ppat_id));
	if (filter.ar_ids?.length) p.set('ar', filter.ar_ids.join(','));
	if (view === 'kepatuhan') return '/pengawasan/kepatuhan?' + p;
	if (filter.jenis_codes?.length) p.set('jenis', filter.jenis_codes.join(','));
	else if (filter.jenis_transaksi_code) p.set('jenis', filter.jenis_transaksi_code);
	if (filter.objek_kecs?.length) p.set('kec', filter.objek_kecs.join(','));
	else if (filter.objek_kec) p.set('kec', filter.objek_kec);
	if (filter.objek_desa_kels?.length) p.set('kel', filter.objek_desa_kels.join(','));
	else if (filter.objek_desa_kel) p.set('kel', filter.objek_desa_kel);
	if (filter.anomaly_types?.length) p.set('anomaly', filter.anomaly_types.join(','));
	else if (filter.anomaly_type) p.set('anomaly', filter.anomaly_type);
	if (filter.date_from) p.set('date_from', filter.date_from);
	if (filter.date_to) p.set('date_to', filter.date_to);
	if (filter.min_nilai !== null && filter.min_nilai !== undefined) p.set('min_nilai', String(filter.min_nilai));
	if (filter.max_nilai !== null && filter.max_nilai !== undefined) p.set('max_nilai', String(filter.max_nilai));
	if (filter.search?.trim()) p.set('q', filter.search.trim());
	if (view === 'nilai' || view === 'setoran') p.set('sort', view);
	return '/pengawasan/transaksi?' + p;
}

export type { AnomalyFilterType, JenisTransaksiCode };
