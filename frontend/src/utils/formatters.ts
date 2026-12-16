export function formatUtcTimestamp(iso: string | null | undefined): string {
  if (!iso) return 'UNKNOWN';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return String(iso);
  return dt.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function formatRelativeAge(iso: string | null | undefined): string {
  if (!iso) return 'Unknown time';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return 'Invalid timestamp';
  const diffSec = Math.round((Date.now() - dt.getTime()) / 1000);
  if (diffSec < 60) return `${Math.max(diffSec, 0)}s ago`;
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
  return `${Math.floor(diffSec / 86400)}d ago`;
}

export function formatCoords(lat: number | null | undefined, lon: number | null | undefined): string {
  if (lat === null || lat === undefined || lon === null || lon === undefined) {
    return 'GPS Unavailable';
  }
  if (Number.isNaN(lat) || Number.isNaN(lon)) return 'Invalid GPS';
  return `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
}

export function formatPercent(score: number | null | undefined): string {
  if (score === null || score === undefined || Number.isNaN(score)) return 'N/A';
  const normalized = score <= 1 ? score * 100 : score;
  return `${Math.round(normalized)}%`;
}

export function humanizeLabel(value: string | null | undefined): string {
  if (!value) return 'UNKNOWN';
  return value
    .replace(/_/g, ' ')
    .toLowerCase()
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function hasValidCoords(
  lat: number | null | undefined,
  lon: number | null | undefined
): boolean {
  return (
    typeof lat === 'number' &&
    typeof lon === 'number' &&
    !Number.isNaN(lat) &&
    !Number.isNaN(lon) &&
    lat >= -90 &&
    lat <= 90 &&
    lon >= -180 &&
    lon <= 180 &&
    !(lat === 0 && lon === 0)
  );
}
