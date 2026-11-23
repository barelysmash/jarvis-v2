import type { MouseEvent as ReactMouseEvent } from 'react';

interface CockpitToggleProps {
  open: boolean;
  onToggle: () => void;
}

/** CockpitToggle (v2.19) — top-right corner chip that swaps this window
 *  between the HUD and the full-detail cockpit. The cockpit's own header
 *  carries the matching "HUD" button for the way back. */
export function CockpitToggle({ open, onToggle }: CockpitToggleProps) {
  const click = (e: ReactMouseEvent) => {
    // The .jhud root fires the shutter on any click; don't for this one.
    e.stopPropagation();
    onToggle();
  };
  return (
    <button
      type="button"
      onClick={click}
      aria-pressed={open}
      title="Switch this window to the cockpit (full conversation, tool, schedule and agent detail)"
      className="absolute right-[18px] top-[8px] h-[22px] px-2 flex items-center gap-2
                 font-mono text-[10px] leading-none tracking-[0.2em]
                 text-cyan-300 border border-cyan-500/40 rounded-sm bg-black/30
                 hover:text-cyan-100 hover:border-cyan-300 hover:bg-cyan-500/10
                 focus-visible:outline focus-visible:outline-1 focus-visible:outline-cyan-200
                 transition-colors cursor-pointer pointer-events-auto z-20"
    >
      <span
        className={`w-[6px] h-[6px] rounded-full ${
          open ? 'bg-cyan-200 shadow-[0_0_5px_rgba(0,229,255,0.9)]' : 'border border-cyan-500/70'
        }`}
      />
      COCKPIT
    </button>
  );
}
