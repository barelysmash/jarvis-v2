interface NewsItem {
  category: string;
  headline: string;
}

interface NewsTickerProps {
  items?: NewsItem[];
}

function NewsNode({ item }: { item: NewsItem }) {
  return (
    <span className="inline-flex items-center gap-2 mr-12 font-mono text-[14px] leading-none">
      <span className="px-2 py-[3px] text-[11px] leading-none tracking-[0.12em]
                       text-cyan-400 border border-cyan-500/40 rounded-sm">
        {item.category}
      </span>
      <span className="text-cyan-100">{item.headline}</span>
    </span>
  );
}

/** NewsTicker (v2.10) — live-data only: renders a static AWAITING chip until
 *  the `news` widget event arrives (instant on connect via replay cache).
 *
 *  v2.19: the band is a 24px flex row that centres its content. Before, the
 *  headlines were an inline-flex box sitting on the baseline of a 20px
 *  block, so the line strut pushed them ~6px low and `overflow: hidden`
 *  sliced the bottom half off — the newswire looked like it ran off-screen
 *  even when the stage fit the window. */
export function NewsTicker({ items }: NewsTickerProps) {
  const list = items;
  return (
    <>
      <div className="absolute left-[18px] bottom-[5px] h-[24px] flex items-center gap-2
                      pointer-events-none z-10 font-mono">
        <span className="w-[7px] h-[7px] rounded-full bg-red-400 blink
                         shadow-[0_0_5px_rgba(248,113,113,0.8)]"/>
        <span className="text-[12px] leading-none tracking-[0.18em] text-red-300">LIVE · NEWSWIRE</span>
      </div>
      <div className="scroll-wrap left-[186px] right-[18px] bottom-[5px] h-[24px]
                      flex items-center">
        {!list || list.length === 0 ? (
          <span className="inline-flex items-center font-mono text-[12px] leading-none
                           text-cyan-400/50 tracking-[0.1em]">
            NEWS FEED · AWAITING DATA
          </span>
        ) : (
          <div
            className="scroll-inner shrink-0"
            style={{ animation: 'jhud-scroll-left 90s linear infinite' }}
          >
            {[0, 1].map((copy) => (
              <span key={copy} className="inline-flex shrink-0">
                {list.map((it, i) => <NewsNode key={`${copy}-${i}`} item={it}/>)}
              </span>
            ))}
          </div>
        )}
      </div>
    </>
  );
}
