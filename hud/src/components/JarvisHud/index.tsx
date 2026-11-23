import { useCallback, useEffect, useRef, useState } from 'react';
import { useShutter } from './hooks/useShutter';
import { useViewportScale } from './hooks/useViewportScale';
import { useLensState } from './hooks/useLensState';
import { useAgentActivity } from './hooks/useAgentActivity';
import { useJarvisState } from '../../hooks/useJarvisState';
import { Lens } from './Lens';
import { DateClock } from './panels/DateClock';
import { DateTicker } from './panels/DateTicker';
import { Wordmark } from './panels/Wordmark';
import { Schedule } from './panels/Schedule';
import { Spotify } from './panels/Spotify';
import { Chat } from './panels/Chat';
import { ToolFeedPanel } from './panels/ToolFeedPanel';
import { WeatherForecast } from './panels/WeatherForecast';
import { MarketCharts } from './panels/MarketCharts';
import { Heatmap } from './panels/Heatmap';
import { StocksTicker } from './panels/StocksTicker';
import { NewsTicker } from './panels/NewsTicker';
import { MuseReview } from './panels/MuseReview';
import { CPURamRings } from './panels/CPURamRings';
import { DiskEnergy } from './panels/DiskEnergy';
import { AgentConstellation } from './panels/AgentConstellation';
import { CockpitToggle } from './panels/CockpitToggle';
import { Scanline } from './effects/Scanline';
import { Vignette } from './effects/Vignette';
import { Flash } from './effects/Flash';
import { JARVIS_VERSION } from './version';
import type { MuseReviewContext } from '../../lib/museReview';
import './JarvisHud.css';

/**
 * JarvisHud — top-level HUD container.
 *
 * Fixed 1180×664 design stage. A viewport wrapper applies a uniform CSS
 * `transform: scale()` calculated from window size so the HUD fills any
 * window. Maximize → JARVIS fills the screen.
 */
export function JarvisHud() {
  const { firing, fire, bladeFireRef } = useShutter();
  const scale = useViewportScale();
  const j = useJarvisState();
  const lens = useLensState(j);
  const agents = useAgentActivity(j);
  const museReview = j.widgets.muse_review;
  const [museReviewContext, setMuseReviewContext] =
    useState<MuseReviewContext | null>(null);

  // Cockpit toggle (v2.19): the cockpit page is mounted in a full-window
  // iframe over the HUD, so the HUD (and its socket) stays alive underneath
  // and flipping back is instant. The frame only exists while it is open.
  const [cockpitOpen, setCockpitOpen] = useState(false);
  const cockpitFrame = useRef<HTMLIFrameElement>(null);
  const toggleCockpit = useCallback(() => setCockpitOpen((v) => !v), []);

  useEffect(() => {
    if (!cockpitOpen) return;
    // The embedded cockpit's HUD / pop-out buttons ask us to close it.
    const onMessage = (e: MessageEvent) => {
      if (e.source !== cockpitFrame.current?.contentWindow) return;
      if (e.data?.type === 'jarvis:cockpit-close') setCockpitOpen(false);
    };
    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, [cockpitOpen]);

  useEffect(() => {
    setMuseReviewContext((current) => {
      if (!current) {
        return null;
      }

      if (
        !museReview?.project_id ||
        current.project_id !== museReview.project_id
      ) {
        return null;
      }

      const artifactStillPresent =
        Array.isArray(museReview?.artifacts) &&
        museReview.artifacts.some(
          (artifact: { artifact_id?: string }) =>
            artifact.artifact_id === current.artifact_id,
        );

      return artifactStillPresent ? current : null;
    });
  }, [museReview]);

  return (
    <div className="jhud-viewport">
      <div
        className={`jhud ${firing ? 'firing' : ''}`}
        onClick={fire}
        data-version={JARVIS_VERSION}
        data-lens={lens}
        style={{ transform: `scale(${scale})` }}
      >
        {/* MAIN SVG — lens centerpiece + SVG-based panels */}
        <svg
          className="jhud-svg"
          viewBox="-700 -394 1400 788"
          preserveAspectRatio="xMidYMid meet"
        >
          {/* Subagent constellation sits under the lens; drawn first so the
              lens halo/particles paint over the spoke roots (v2.17). */}
          <AgentConstellation agents={agents} />
          <Lens bladeFireRef={bladeFireRef} audioLevel={j.audioLevel} />
          <DateClock />
          <CPURamRings data={j.widgets.system} />
          <DiskEnergy data={j.widgets.system} />
          <Wordmark />
        </svg>

        {/* HTML OVERLAY PANELS */}
        <DateTicker />
        <CockpitToggle open={cockpitOpen} onToggle={toggleCockpit} />
        <StocksTicker items={j.widgets.stocks} />
        {/* Weather bar — centered under the ticker, above the iris (v2.14) */}
        <div className="absolute left-1/2 top-[68px] -translate-x-1/2
                        pointer-events-none">
          <WeatherForecast now={j.widgets.weather} days={j.widgets.forecast} horizontal />
        </div>
        {/* Right column — markets + swing map flow in a flex stack so
            panel heights can vary without overlapping (weather moved
            to the top bar in v2.14). */}
        <div className="absolute right-[18px] top-[64px] flex flex-col gap-3
                        pointer-events-none">
          <MarketCharts data={j.widgets.markets} />
          <Heatmap data={j.widgets.heatmap} />
        </div>
        <Schedule events={j.widgets.schedule?.events ?? null} />
        <Spotify data={j.widgets.spotify ?? null} />
        <ToolFeedPanel events={j.toolEvents} />
        <Chat
          messages={j.messages}
          museReviewContext={museReviewContext}
          onMessageSent={() => setMuseReviewContext(null)}
        />
        <NewsTicker items={j.widgets.news} />
        <MuseReview
          data={museReview}
          selectedArtifactId={museReviewContext?.artifact_id}
          onSelectionChange={(artifactId) => {
            if (!artifactId || !museReview?.project_id) {
              setMuseReviewContext(null);
              return;
            }

            setMuseReviewContext({
              project_id: museReview.project_id,
              artifact_id: artifactId,
            });
          }}
        />

        {/* EFFECTS LAYER */}
        <Scanline />
        <Vignette />
        <Flash />
      </div>

      {cockpitOpen && (
        <iframe
          ref={cockpitFrame}
          className="jhud-cockpit-frame"
          src="cockpit.html?embedded=1"
          title="JARVIS Cockpit"
        />
      )}
    </div>
  );
}
