import { useState } from 'react';
import { SwingTreemap } from './SwingTreemap';

interface Tile {
  t: string;
  tier: string;
  sector: string;
  pct: number;
  cap: number;
  capSrc: string;
}
interface HeatmapData {
  tiles?: Tile[];
}

const MAP_W = 1100;
const MAP_H = 560;

/** SwingMap (v2.13) — BarelySwingTrade universe % change treemap, sized by
 *  market cap. Collapsed: top movers card in the right column. Click ->
 *  Plotly treemap overlay grouped by tier and sector. Live-data only. */
export function Heatmap({ data }: { data?: HeatmapData }) {
  const [open, setOpen] = useState(false);
  const tiles = data?.tiles;

  const movers = tiles
    ? [...tiles].sort((a, b) => Math.abs(b.pct) - Math.abs(a.pct)).slice(0, 4)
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
        SWING MAP · 1D
      </div>
      <div className="bg-black/30 backdrop-blur-sm border border-cyan-500/20 rounded-sm px-2 py-1.5">
        {!movers || movers.length === 0 ? (
          <div className="text-[12px] text-cyan-400/50 tracking-[0.1em] py-3 text-center font-mono">
            AWAITING FEED
          </div>
        ) : (
          movers.map((r, i) => {
            const down = r.pct < 0;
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
                  {Math.abs(r.pct).toFixed(2)}%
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
      {open && tiles && tiles.length > 0 && (
        <div
          className="fixed inset-0 z-40 flex items-center justify-center bg-black/50 cursor-default"
          onClick={(e) => {
            e.stopPropagation();
            setOpen(false);
          }}
        >
          <div
            className="relative bg-black/80 backdrop-blur-md border border-cyan-500/30 rounded-sm p-2 cursor-default"
            style={{ width: MAP_W + 16, height: MAP_H + 34 }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex justify-between font-mono mb-1">
              <span className="text-[12px] tracking-[0.15em] text-cyan-400">
                BARELYSWINGTRADE · UNIVERSE · 1D · AREA ∝ MKT CAP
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
            <div
              className="relative"
              style={{ width: MAP_W, height: MAP_H }}
            >
              <SwingTreemap
                tiles={tiles}
                width={MAP_W}
                height={MAP_H}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
