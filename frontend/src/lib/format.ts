const idNumber = new Intl.NumberFormat('id-ID', {
	maximumFractionDigits: 0
});

const idDecimal1 = new Intl.NumberFormat('id-ID', {
	minimumFractionDigits: 1,
	maximumFractionDigits: 1
});

const idDecimal2 = new Intl.NumberFormat('id-ID', {
	minimumFractionDigits: 2,
	maximumFractionDigits: 2
});

export const MONTH_NAMES_ID = [
	'Januari',
	'Februari',
	'Maret',
	'April',
	'Mei',
	'Juni',
	'Juli',
	'Agustus',
	'September',
	'Oktober',
	'November',
	'Desember'
] as const;

export const MONTH_SHORT_ID = [
	'Jan',
	'Feb',
	'Mar',
	'Apr',
	'Mei',
	'Jun',
	'Jul',
	'Agu',
	'Sep',
	'Okt',
	'Nov',
	'Des'
] as const;

export function monthLabel(month: number, short = false): string {
	const idx = month - 1;
	if (idx < 0 || idx > 11) return '-';
	return short ? MONTH_SHORT_ID[idx] : MONTH_NAMES_ID[idx];
}

export function periodLabel(month: number | null, year: number): string {
	if (!month) return `Tahun ${year}`;
	return `${monthLabel(month)} ${year}`;
}

export function parseMonthInput(raw: unknown): number | null {
	if (raw === null || raw === undefined) return null;
	if (typeof raw === 'number' && Number.isInteger(raw) && raw >= 1 && raw <= 12) {
		return raw;
	}
	const text = String(raw).trim().toLowerCase();
	if (!text) return null;
	const asNum = Number(text);
	if (Number.isInteger(asNum) && asNum >= 1 && asNum <= 12) return asNum;

	const map: Record<string, number> = {
		januari: 1,
		jan: 1,
		january: 1,
		februari: 2,
		feb: 2,
		february: 2,
		maret: 3,
		mar: 3,
		march: 3,
		april: 4,
		apr: 4,
		mei: 5,
		may: 5,
		juni: 6,
		jun: 6,
		june: 6,
		juli: 7,
		jul: 7,
		july: 7,
		agustus: 8,
		agu: 8,
		ags: 8,
		aug: 8,
		august: 8,
		september: 9,
		sep: 9,
		sept: 9,
		oktober: 10,
		okt: 10,
		oct: 10,
		october: 10,
		november: 11,
		nov: 11,
		nopember: 11,
		desember: 12,
		des: 12,
		dec: 12,
		december: 12
	};
	return map[text] ?? null;
}

export function formatIDR(value: number | null | undefined): string {
	if (value === null || value === undefined || Number.isNaN(value)) return '—';
	const rounded = Math.round(value);
	if (rounded < 0) {
		return `-Rp${idNumber.format(Math.abs(rounded))}`;
	}
	return `Rp${idNumber.format(rounded)}`;
}

export function formatCompactIDR(value: number | null | undefined): string {
	if (value === null || value === undefined || Number.isNaN(value)) return '—';
	const abs = Math.abs(value);
	const sign = value < 0 ? '-' : '';
	if (abs >= 1_000_000_000) {
		return `${sign}Rp${idDecimal2.format(abs / 1_000_000_000)} M`;
	}
	if (abs >= 1_000_000) {
		return `${sign}Rp${idDecimal1.format(abs / 1_000_000)} jt`;
	}
	return `${sign}Rp${idNumber.format(Math.round(abs))}`;
}

export function formatInt(value: number | null | undefined): string {
	if (value === null || value === undefined || Number.isNaN(value)) return '—';
	return idNumber.format(Math.round(value));
}

export function formatArea(value: number | null | undefined): string {
	if (value === null || value === undefined || Number.isNaN(value)) return '—';
	return `${idNumber.format(Math.round(value))} m²`;
}

export function formatPct(value: number | null | undefined, digits: 1 | 2 = 2): string {
	if (value === null || value === undefined || Number.isNaN(value)) return '—';
	return `${(digits === 1 ? idDecimal1 : idDecimal2).format(value)}%`;
}

export function formatDelta(current: number, baseline: number | null, windowText: string): {
	text: string;
	tone: 'good' | 'bad' | 'neutral';
} {
	if (baseline === null || baseline === undefined) {
		return { text: '—', tone: 'neutral' };
	}
	if (baseline === 0) {
		if (current === 0) return { text: `0 (${windowText})`, tone: 'neutral' };
		return { text: `+${formatInt(current)} baru (${windowText})`, tone: 'neutral' };
	}
	const diff = current - baseline;
	if (diff === 0) {
		return { text: `0,0% ${windowText}`, tone: 'neutral' };
	}
	const pct = (diff / baseline) * 100;
	const sign = pct > 0 ? '+' : '';
	return {
		text: `${sign}${idDecimal1.format(pct)}% ${windowText}`,
		tone: pct > 0 ? 'good' : 'neutral'
	};
}

export function formatBytes(bytes: number): string {
	if (bytes < 1024) return `${bytes} B`;
	if (bytes < 1024 * 1024) return `${idDecimal1.format(bytes / 1024)} KB`;
	return `${idDecimal2.format(bytes / (1024 * 1024))} MB`;
}

const witaFormatter = new Intl.DateTimeFormat('en-GB', {
	timeZone: 'Asia/Makassar',
	year: 'numeric',
	month: '2-digit',
	day: '2-digit',
	hour: '2-digit',
	minute: '2-digit',
	second: '2-digit',
	hour12: false
});

export function formatDateID(raw: string | null | undefined): string {
	if (!raw) return '—';
	const text = raw.trim();
	const m = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
	if (m) return `${m[3]}-${m[2]}-${m[1]}`;
	const d = new Date(text);
	if (Number.isNaN(d.getTime())) return raw;
	const parts = Object.fromEntries(witaFormatter.formatToParts(d).map((p) => [p.type, p.value]));
	return `${parts.day}-${parts.month}-${parts.year}`;
}

export function formatDateTimeID(iso: string | null | undefined): string {
	if (!iso) return '—';
	const normalized = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(iso.trim())
		? `${iso.trim()}Z`
		: iso;
	const d = new Date(normalized);
	if (Number.isNaN(d.getTime())) return iso;
	const parts = Object.fromEntries(witaFormatter.formatToParts(d).map((p) => [p.type, p.value]));
	return `${parts.day}-${parts.month}-${parts.year} ${parts.hour}:${parts.minute}:${parts.second} WITA`;
}

export function colIndexToLetter(colIdx: number): string {
	let n = colIdx + 1;
	let out = '';
	while (n > 0) {
		const mod = (n - 1) % 26;
		out = String.fromCharCode(65 + mod) + out;
		n = Math.floor((n - mod) / 26);
	}
	return out;
}

export function availableYears(
	batches: { period_year: number }[],
	extraYear?: number | null
): number[] {
	const currentYear = new Date().getFullYear();
	const years = new Set<number>([currentYear - 1, currentYear, currentYear + 1]);
	for (const b of batches) {
		if (Number.isInteger(b.period_year) && b.period_year >= 2000 && b.period_year <= 2100) {
			years.add(b.period_year);
		}
	}
	if (extraYear && Number.isInteger(extraYear) && extraYear >= 2000 && extraYear <= 2100) {
		years.add(extraYear);
	}
	return Array.from(years).sort((a, b) => b - a);
}

export function latestReportedMonth(
	batches: { status?: string; is_active_version?: boolean; period_year: number; period_month: number }[],
	year: number
): number | null {
	let best = 0;
	for (const b of batches) {
		if (b.status && b.status !== 'COMMITTED') continue;
		if (b.is_active_version === false) continue;
		if (b.period_year === year && b.period_month > best) {
			best = b.period_month;
		}
	}
	return best > 0 ? best : null;
}
