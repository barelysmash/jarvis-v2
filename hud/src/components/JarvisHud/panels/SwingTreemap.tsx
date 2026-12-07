import { useEffect, useRef, useState } from 'react';
import type { Data, Layout } from 'plotly.js';

export interface SwingTile {
  t: string;
  tier: string;
  sector: string;
  pct: number | null;
  cap: number;
  capSrc: string;
  price?: number;
  enabled?: boolean;
  historyReady?: boolean;
  qualityFlags?: string[];
}

const FINVIZ_SCALE: [number, string][] = [
  [0.00, '#f63538'],
  [0.25, '#bf4045'],
  [0.45, '#8b444e'],
  [0.50, '#414554'],
  [0.55, '#35764e'],
  [0.75, '#2f9e4f'],
  [1.00, '#30cc5a'],
];

function human(n: number): string {
  for (const unit of ['', 'K', 'M', 'B', 'T']) {
    if (Math.abs(n) < 1000) {
      return `${n.toFixed(1)}${unit}`;
    }
    n /= 1000;
  }
  return `${n.toFixed(1)}Q`;
}

const PERIOD_SCALE: Record<string, number> = {
  LIVE: 2,
  '1D': 2,
  '5D': 5,
  '1M': 10,
  '3M': 20,
  YTD: 30,
};

export function buildTreemap(
  tiles: SwingTile[],
  period = 'LIVE',
): Data {
  const scale = PERIOD_SCALE[period] ?? 2;
  const root = 'BarelySwingTrade';

  const ids = [root];
  const labels = [root];
  const parents = [''];
  const values = [0];
  const colors: Array<number | string> = [0];
  const hovertext = [''];

  const seen = new Set<string>([root]);

  function branch(id: string, label: string, parent: string) {
    if (seen.has(id)) return;

    seen.add(id);
    ids.push(id);
    labels.push(label);
    parents.push(parent);
    values.push(0);
    colors.push(0);
    hovertext.push('');
  }

  for (const tile of tiles) {
    if (tile.sector === 'regime_only') continue;
    if (!Number.isFinite(tile.cap) || tile.cap <= 0) continue;
    const available = tile.pct !== null
      && Number.isFinite(tile.pct);

    const tier = `${root}/${tile.tier}`;
    const sector = `${tier}/${tile.sector}`;
    const id = `${sector}/${tile.t}`;

    if (seen.has(id)) continue;

    branch(tier, tile.tier, root);
    branch(sector, tile.sector, tier);

    const proxy = tile.capSrc === 'proxy'
      || tile.capSrc.includes('proxy');

    const pct = available
      ? `${tile.pct! >= 0 ? '+' : ''}${tile.pct!.toFixed(2)}%`
      : 'N/A';

    seen.add(id);
    ids.push(id);
    labels.push(`${tile.t}${proxy ? '*' : ''}<br>${pct}`);
    parents.push(sector);
    values.push(tile.cap);
    colors.push(available ? tile.pct! : '#666666');

    const price = Number.isFinite(tile.price)
      ? `<br>price $${tile.price!.toFixed(2)}`
      : '';

    hovertext.push(
      `${tile.t} — ${pct} (${period})` +
      price +
      `<br>size $${human(tile.cap)}` +
      `<br>source: ${tile.capSrc}` +
      (tile.enabled === false ? '<br>Trading disabled' : '') +
      (tile.historyReady === false ? '<br>History warming' : '') +
      (tile.qualityFlags?.length
        ? `<br>${tile.qualityFlags.join(', ')}`
        : '')
    );
  }

  return {
    type: 'treemap',
    ids,
    labels,
    parents,
    values,
    branchvalues: 'remainder',
    marker: {
      colors,
      colorscale: FINVIZ_SCALE,
      cmid: 0,
      cmin: -scale,
      cmax: scale,
      colorbar: {
        title: { text: `% chg (${period})` },
      },
    },
    hovertext,
    hoverinfo: 'text',
    textfont: { size: 13 },
    tiling: { pad: 2 },
  } as Data;
}

export function SwingTreemap({
  tiles,
  width,
  height,
  period = 'LIVE',
}: {
  tiles: SwingTile[];
  width: number;
  height: number;
  period?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const node = ref.current;
    if (!node) return;

    let cancelled = false;
    let cleanup: (() => void) | undefined;

    setError('');

    async function render() {
      try {
        const Plotly = (await import('plotly.js-dist-min')).default;

        if (cancelled || !node) return;

        cleanup = () => Plotly.purge(node);

        const layout: Partial<Layout> = {
          width,
          height,
          margin: { t: 5, l: 5, r: 5, b: 5 },
          paper_bgcolor: '#111111',
          plot_bgcolor: '#111111',
          font: { color: '#ffffff' },
          uirevision: `swingmap-${period}`,
        };

        await Plotly.react(
          node,
          [buildTreemap(tiles, period)],
          layout,
          {
            displayModeBar: false,
            responsive: false,
            displaylogo: false,
          },
        );

        if (cancelled) cleanup();
      } catch (exc) {
        if (!cancelled) setError(String(exc));
      }
    }

    void render();

    return () => {
      cancelled = true;
      cleanup?.();
    };
  }, [tiles, width, height, period]);

  return (
    <div className="relative">
      <div ref={ref} style={{ width, height }} />
      {error && (
        <div className="absolute inset-0 flex items-center justify-center text-red-400 font-mono">
          SWING MAP ERROR: {error}
        </div>
      )}
    </div>
  );
}
