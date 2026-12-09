import type { SwingTile } from './SwingTreemap';

export type HistoricalPeriod =
  '1d' | '5d' | '1m' | '3m' | 'ytd';

export interface HistoricalSymbol {
  ticker: string;
  tier: string;
  sector: string;
  price: number | null;
  cap: number | null;
  cap_source: string;
  enabled: boolean;
  history_ready: boolean;
  returns: Record<HistoricalPeriod, number | null>;
  quality_flags: string[];
  cap_quality_flags: string[];
  history_integrity_ok?: boolean;
  history_integrity_reasons?: string[];
}

export interface HistoricalData {
  schema_version: number;
  as_of: string | null;
  generated_at: string;
  count: number;
  coverage: Record<HistoricalPeriod, number>;
  cap_cache_flags: string[];
  symbols: HistoricalSymbol[];
  required_session?: string;
  benchmark_integrity_ok?: boolean;
  benchmark_integrity_reasons?: string[];
  integrity_coverage?: number;
}

const PERIODS: HistoricalPeriod[] = [
  '1d', '5d', '1m', '3m', 'ytd',
];

function stringArray(value: unknown): value is string[] {
  return Array.isArray(value)
    && value.every((item) => typeof item === 'string');
}

function nullableNumber(value: unknown): boolean {
  return value === null || Number.isFinite(value);
}

export function parseHistoricalFeed(
  payload: unknown,
): HistoricalData {
  const p = payload as HistoricalData;

  if (
    !p
    || p.schema_version !== 2
    || !Array.isArray(p.symbols)
    || !(p.as_of === null || typeof p.as_of === 'string')
    || !stringArray(p.cap_cache_flags)
  ) {
    throw new Error('Invalid historical feed');
  }

  const seen = new Set<string>();

  for (const row of p.symbols) {
    if (
      !row
      || typeof row.ticker !== 'string'
      || seen.has(row.ticker)
      || typeof row.tier !== 'string'
      || typeof row.sector !== 'string'
      || typeof row.cap_source !== 'string'
      || !nullableNumber(row.cap)
      || !nullableNumber(row.price)
      || !row.returns
      || !PERIODS.every(
        (key) => nullableNumber(row.returns[key])
      )
      || !stringArray(row.quality_flags)
      || !stringArray(row.cap_quality_flags)
      || (
        row.history_integrity_reasons !== undefined
        && !stringArray(row.history_integrity_reasons)
      )
    ) {
      throw new Error('Invalid historical symbol');
    }

    seen.add(row.ticker);
  }

  if (
    p.benchmark_integrity_reasons !== undefined
    && !stringArray(p.benchmark_integrity_reasons)
  ) {
    throw new Error('Invalid benchmark integrity metadata');
  }

  return p;
}

export function hasIntegrityMetadata(
  history: HistoricalData,
): boolean {
  return (
    history.required_session !== undefined
    || history.benchmark_integrity_ok !== undefined
    || history.integrity_coverage !== undefined
    || history.symbols.some(
      (row) => row.history_integrity_ok !== undefined
    )
  );
}

export function benchmarkAllowed(
  history: HistoricalData,
): boolean {
  if (!history.as_of) return false;

  if (!hasIntegrityMetadata(history)) {
    return true;
  }

  return (
    history.benchmark_integrity_ok === true
    && typeof history.required_session === 'string'
    && history.as_of === history.required_session
  );
}

export function historicalTiles(
  history: HistoricalData,
  period: HistoricalPeriod,
): SwingTile[] {
  const modern = hasIntegrityMetadata(history);
  const benchmarkOK = benchmarkAllowed(history);

  return history.symbols.map((row) => {
    const symbolOK = !modern
      || row.history_integrity_ok === true;

    const flags = [
      ...row.quality_flags,
      ...row.cap_quality_flags,
      ...(row.history_integrity_reasons ?? []),
    ];

    if (!benchmarkOK) {
      flags.push(
        'benchmark_history_unavailable',
        ...(history.benchmark_integrity_reasons ?? []),
      );
    }

    if (!symbolOK) {
      flags.push('symbol_history_unavailable');
    }

    if (!modern) {
      flags.push('legacy_integrity_contract');
    }

    return {
      t: row.ticker,
      tier: row.tier,
      sector: row.sector,
      pct: symbolOK && benchmarkOK
        ? row.returns[period]
        : null,
      cap: row.cap ?? 0,
      capSrc: row.cap_source,
      price: symbolOK
        ? row.price ?? undefined
        : undefined,
      enabled: row.enabled,
      historyReady: row.history_ready,
      qualityFlags: [...new Set(flags)],
    };
  });
}

export function integrityLabel(
  history: HistoricalData,
): string {
  if (!benchmarkAllowed(history)) {
    return 'BENCHMARK HISTORY UNAVAILABLE';
  }

  if (!hasIntegrityMetadata(history)) {
    return 'LEGACY FEED';
  }

  const valid = history.symbols.filter(
    (row) => row.history_integrity_ok === true
  ).length;

  return `INTEGRITY ${valid}/${history.symbols.length}`;
}
