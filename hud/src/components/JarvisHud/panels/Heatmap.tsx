import { useEffect, useMemo, useState } from 'react';
import { SwingTreemap } from './SwingTreemap';
import type { SwingTile } from './SwingTreemap';

interface HeatmapData {
  tiles?: SwingTile[];
}

const PERIODS = ['LIVE', '1D', '5D', '1M', '3M', 'YTD'] as const;
type Period = typeof PERIODS[number];
type HistoricalPeriod = Lowercase<Exclude<Period, 'LIVE'>>;

interface HistoricalSymbol {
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
}

interface HistoricalData {
  schema_version: number;
  as_of: string | null;
  generated_at: string;
  count: number;
  coverage: Record<HistoricalPeriod, number>;
  cap_cache_flags: string[];
  symbols: HistoricalSymbol[];
}

const API_BASE = (
  (import.meta as any).env?.VITE_API_BASE || window.location.origin
).replace(/\/$/, '');

const MAP_W = 1100;
const MAP_H = 560;

/** SwingMap (v2.13) — BarelySwingTrade universe % change treemap, sized by
 *  market cap. Collapsed: top movers card in the right column. Click ->
 *  Plotly treemap overlay grouped by tier and sector. Live-data only. */
export function Heatmap({ data }: { data?: HeatmapData }) {
  const [open, setOpen] = useState(false);
  const [period, setPeriod] = useState<Period>('LIVE');
  const [history, setHistory] = useState<HistoricalData | null>(null);
  const [historyError, setHistoryError] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open || period === 'LIVE') return;

    const controller = new AbortController();
    let active = true;

    async function loadHistory() {
      setLoading(true);
      setHistoryError('');

      try {
        const response = await fetch(
          `${API_BASE}/api/market/heatmap`,
          { signal: controller.signal, cache: 'no-store' },
        );

        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }

        const payload: HistoricalData = await response.json();

        if (
          payload.schema_version !== 2
          || !Array.isArray(payload.symbols)
        ) {
          throw new Error('Invalid historical feed');
        }

        if (active) setHistory(payload);
      } catch (error) {
        if (active) setHistoryError(String(error));
      } finally {
        if (active) setLoading(false);
      }
    }

    void loadHistory();
    const timer = window.setInterval(loadHistory, 60000);

    return () => {
      active = false;
      controller.abort();
      window.clearInterval(timer);
    };
  }, [open, period === 'LIVE']);

  const tiles = useMemo(() => {
    if (period === 'LIVE') return data?.tiles;

    const key = period.toLowerCase() as HistoricalPeriod;

    return history?.symbols.map((row): SwingTile => ({
      t: row.ticker,
      tier: row.tier,
      sector: row.sector,
      pct: row.returns[key],
      cap: row.cap ?? 0,
      capSrc: row.cap_source,
      price: row.price ?? undefined,
      enabled: row.enabled,
      historyReady: row.history_ready,
      qualityFlags: [
        ...row.quality_flags,
        ...row.cap_quality_flags,
      ],
    }));
  }, [period, data?.tiles, history]);

  const unavailable = (tiles ?? []).filter(
    (tile) => !Number.isFinite(tile.cap) || tile.cap <= 0,
  );

  const movers = tiles
    ? [...tiles]
        .filter((tile) => tile.pct !== null && Number.isFinite(tile.pct))
        .sort((a, b) => Math.abs(b.pct!) - Math.abs(a.pct!))
        .slice(0, 4)
    : null;

  return (
    <div
      className="w-[260px] pointer-events-auto cursor-pointer"
      onClick={(e) => {
        e.stopPropagation(); // don't fire the lens shutter
        setOpen((o) => !o);
      }}
    >
      <div className="text-[13px] tracking-[0.15em] text-cyan-400 font-mono mb-1.5">
        SWING MAP · {period}
      </div>
      <div className="bg-black/30 backdrop-blur-sm border border-cyan-500/20 rounded-sm px-2 py-1.5">
        {!movers || movers.length === 0 ? (
          <div className="text-[12px] text-cyan-400/50 tracking-[0.1em] py-3 text-center font-mono">
            AWAITING FEED
          </div>
        ) : (
          movers.map((r, i) => {
            const down = r.pct! < 0;
            return (
              <div
                key={r.t}
                className={
                  'flex gap-2 items-center py-[3px] font-mono leading-none ' +
                  (i < movers.length - 1 ? 'border-b border-cyan-500/10' : '')
                }
              >
                <span className="text-[11px] tracking-[0.08em] text-cyan-400/85 w-[48px]">
                  {r.t}
                </span>
                <span className="text-[10px] text-cyan-400/40 flex-1">
                  {r.tier}
                </span>
                <span
                  className={
                    'text-[11px] w-[52px] text-right ' +
                    (down ? 'text-[#ff8585]' : 'text-[#6bef9e]')
                  }
                >
                  {down ? '▼' : '▲'}
                  {Math.abs(r.pct!).toFixed(2)}%
                </span>
              </div>
            );
          })
        )}
        {movers && movers.length > 0 && (
          <div className="text-[9px] text-cyan-400/35 tracking-[0.12em] pt-1 text-center font-mono">
            {open ? 'CLICK TO CLOSE MAP' : 'CLICK TO EXPAND MAP'}
          </div>
        )}
      </div>

      {/* Overlay. `fixed` inside .jhud resolves against the transformed
          stage (transform creates the containing block), so inset-0 spans
          exactly the 1180x664 design stage regardless of viewport scale. */}
      {open && (
        <div
          className="fixed inset-0 z-40 flex items-center justify-center bg-black/50 cursor-default"
          onClick={(e) => {
            e.stopPropagation();
            setOpen(false);
          }}
        >
          <div
            className="relative bg-black/80 backdrop-blur-md border border-cyan-500/30 rounded-sm p-2 cursor-default"
            style={{ width: MAP_W + 16, height: MAP_H + 86 }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex justify-between font-mono mb-1">
              <span className="text-[12px] tracking-[0.15em] text-cyan-400">
                BARELYSWINGTRADE · {period} · AREA ∝ CAP / AUM
              </span>
              <span
                className="text-[12px] text-cyan-400/70 cursor-pointer px-1"
                onClick={(e) => {
                  e.stopPropagation();
                  setOpen(false);
                }}
              >
                ✕
              </span>
            </div>
            <div className="flex items-center gap-2 mb-1 font-mono">
              {PERIODS.map((item) => (
                <button
                  key={item}
                  onClick={() => setPeriod(item)}
                  className={
                    'px-3 py-1 border text-[11px] ' +
                    (period === item
                      ? 'border-cyan-400 bg-cyan-500/20 text-cyan-200'
                      : 'border-cyan-500/20 text-cyan-400/60')
                  }
                >
                  {item}
                </button>
              ))}
              <span className="ml-auto text-[10px] text-cyan-400/60">
                {period === 'LIVE'
                  ? 'ALPACA IEX · INTRADAY'
                  : loading
                    ? 'REFRESHING...'
                    : `COMPLETED SESSION: ${history?.as_of ?? 'N/A'}`}
              </span>
            </div>

            {period !== 'LIVE' && historyError && (
              <div className="text-red-400 font-mono text-[11px]">
                {history
                  ? 'REFRESH FAILED — SHOWING CACHED DATA'
                  : 'HISTORICAL FEED UNAVAILABLE'}
                {' · '}{historyError}
              </div>
            )}

            <div
              className="relative"
              style={{ width: MAP_W, height: MAP_H - 24 }}
            >
              {tiles?.length ? (
                <SwingTreemap
                  tiles={tiles}
                  width={MAP_W}
                  height={MAP_H - 24}
                  period={period}
                />
              ) : (
                <div className="text-cyan-400/50 text-center py-12 font-mono">
                  {loading ? 'LOADING HISTORY' : 'AWAITING FEED'}
                </div>
              )}
            </div>

            {unavailable.length > 0 && (
              <div className="flex gap-3 font-mono text-[10px] text-amber-300/80">
                <span>VALUATION UNAVAILABLE:</span>
                {unavailable.map((tile) => (
                  <span key={tile.t} title={tile.qualityFlags?.join(', ')}>
                    {tile.t} {tile.pct === null
                      ? 'N/A'
                      : `${tile.pct >= 0 ? '+' : ''}${tile.pct.toFixed(2)}%`}
                    {tile.enabled === false ? ' [DISABLED]' : ''}
                  </span>
                ))}
              </div>
            )}

            {period !== 'LIVE' && history?.cap_cache_flags?.length ? (
              <div className="text-amber-300 text-[10px] font-mono">
                {history.cap_cache_flags.join(' · ')}
              </div>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
