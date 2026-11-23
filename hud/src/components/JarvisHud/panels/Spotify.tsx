import { SpotifyWidget } from '../../SpotifyWidget';

interface SpotifyData {
  is_playing: boolean;
  progress_ms?: number;
  duration_ms?: number;
  track?: string;
  artist?: string;
  album?: string;
  album_art?: string;
  device?: string;
}

interface SpotifyProps {
  data: SpotifyData | null;
}

/** Spotify panel (v2.19) -- a now-playing strip docked on top of SCHEDULE.
 *
 *  Anchored by its bottom edge to the Schedule panel's top (stage y=358), so
 *  the two read as one left-column module instead of a box floating over the
 *  lens rings. The full player opens as a popover below the strip (over the
 *  schedule) and never changes this panel's own height. */
export function Spotify({ data }: SpotifyProps) {
  return (
    <div className="absolute left-[18px] bottom-[306px] w-[220px] pointer-events-auto z-20">
      <SpotifyWidget data={data} />
    </div>
  );
}
