import { useEffect, useState } from "react";
import type { MouseEvent as ReactMouseEvent } from "react";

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

interface SpotifyDevice {
  id: string;
  name: string;
  type: string;
  is_active: boolean;
  volume_percent?: number;
}

interface QueueItem {
  track: string;
  artist: string;
  album_art?: string;
}

interface SpotifyWidgetProps {
  data: SpotifyData | null;
}

async function callTransport(action: "play" | "pause" | "next" | "previous") {
  try {
    await fetch(`/api/spotify/${action}`, { method: "POST" });
  } catch {
    // Swallow -- next 3s poll will reconcile actual state regardless.
  }
}

async function fetchDevices(): Promise<SpotifyDevice[]> {
  try {
    const resp = await fetch("/api/spotify/devices");
    const data = await resp.json();
    return data.devices ?? [];
  } catch {
    return [];
  }
}

async function fetchQueue(): Promise<QueueItem[]> {
  try {
    const resp = await fetch("/api/spotify/queue");
    const data = await resp.json();
    return data.queue ?? [];
  } catch {
    return [];
  }
}

async function transferDevice(deviceId: string) {
  try {
    await fetch(`/api/spotify/devices/${deviceId}/transfer`, { method: "POST" });
  } catch {
    // Swallow -- next poll will reconcile.
  }
}

function formatMs(ms: number): string {
  const totalSec = Math.floor(ms / 1000);
  const min = Math.floor(totalSec / 60);
  const sec = totalSec % 60;
  return `${min}:${sec.toString().padStart(2, "0")}`;
}

/** The .jhud root fires the shutter animation on any click that reaches it. */
const quiet = (fn: () => void) => (e: ReactMouseEvent) => {
  e.stopPropagation();
  fn();
};

/**
 * SpotifyWidget (v2.19) -- now-playing strip + popover player.
 *
 * The strip is always one row: art, track / artist, a working play-pause
 * button, and a hairline progress bar along its bottom edge. It is shaped to
 * dock on top of the SCHEDULE panel (square bottom corners, no bottom
 * border). Clicking the strip opens the full player -- transport, devices,
 * queue -- as a popover hanging below it, so the strip itself never grows.
 */
export function SpotifyWidget({ data }: SpotifyWidgetProps) {
  const [open, setOpen] = useState(false);
  const [devices, setDevices] = useState<SpotifyDevice[]>([]);
  const [queue, setQueue] = useState<QueueItem[]>([]);

  const hasTrack = !!data?.track;
  const playing = !!data?.is_playing;
  const progress =
    data?.duration_ms && data.duration_ms > 0
      ? Math.min(100, ((data.progress_ms ?? 0) / data.duration_ms) * 100)
      : 0;

  useEffect(() => {
    if (!open) return;
    fetchDevices().then(setDevices);
    fetchQueue().then(setQueue);
  }, [open]);

  const handleDeviceClick = async (deviceId: string) => {
    await transferDevice(deviceId);
    setDevices(await fetchDevices());
  };

  return (
    <div className="relative w-full font-mono">
      {/* ── strip ── */}
      <div
        onClick={quiet(() => setOpen((v) => !v))}
        title={open ? "Close player" : "Open player"}
        className="relative bg-black/30 backdrop-blur-sm border border-b-0 border-cyan-500/20
                   rounded-t-sm pl-2 pr-1 h-[34px] flex items-center gap-2 cursor-pointer
                   hover:bg-cyan-500/5 transition-colors"
      >
        {hasTrack && data?.album_art ? (
          <img
            src={data.album_art}
            alt=""
            className="w-[22px] h-[22px] rounded-sm object-cover flex-shrink-0"
          />
        ) : (
          <div className="w-[22px] h-[22px] rounded-sm bg-cyan-500/10 flex-shrink-0
                          flex items-center justify-center text-cyan-600 text-[11px]">
            ♪
          </div>
        )}
        <div className="min-w-0 flex-1 leading-tight">
          {hasTrack ? (
            <>
              <div className="text-cyan-200 text-[10px] truncate">{data!.track}</div>
              <div className="text-cyan-600 text-[9px] truncate">{data!.artist}</div>
            </>
          ) : (
            <div className="text-cyan-600 text-[10px] tracking-[0.2em]">NOTHING PLAYING</div>
          )}
        </div>
        <button
          type="button"
          onClick={quiet(() => callTransport(playing ? "pause" : "play"))}
          aria-label={playing ? "Pause" : "Play"}
          className="w-[24px] h-[24px] flex-shrink-0 flex items-center justify-center rounded-sm
                     text-cyan-400 hover:text-cyan-100 hover:bg-cyan-500/15 text-[11px]"
        >
          {playing ? "⏸" : "▶"}
        </button>
        {/* progress hairline along the seam with SCHEDULE */}
        {hasTrack && (
          <div className="absolute left-0 right-0 bottom-0 h-px bg-cyan-900/40">
            <div className="h-full bg-cyan-400/70" style={{ width: `${progress}%` }} />
          </div>
        )}
      </div>

      {/* ── popover player ── */}
      {open && (
        <div
          onClick={(e) => e.stopPropagation()}
          className="absolute left-0 top-full w-full z-30 bg-[#001018]/95 backdrop-blur-sm
                     border border-cyan-500/30 rounded-b-sm shadow-[0_0_24px_rgba(0,0,0,0.6)]
                     p-3 max-h-[250px] overflow-y-auto"
        >
          {hasTrack && (
            <>
              <div className="flex justify-between text-[9px] text-cyan-700">
                <span>{formatMs(data?.progress_ms ?? 0)}</span>
                <span className="truncate px-2 text-cyan-800">{data?.device}</span>
                <span>{formatMs(data?.duration_ms ?? 0)}</span>
              </div>
              <div className="flex justify-center items-center gap-5 mt-2">
                <button
                  type="button"
                  aria-label="Previous"
                  onClick={() => callTransport("previous")}
                  className="text-cyan-400 hover:text-cyan-200 text-sm"
                >
                  ⏮
                </button>
                <button
                  type="button"
                  aria-label={playing ? "Pause" : "Play"}
                  onClick={() => callTransport(playing ? "pause" : "play")}
                  className="text-cyan-400 hover:text-cyan-200 text-lg"
                >
                  {playing ? "⏸" : "▶"}
                </button>
                <button
                  type="button"
                  aria-label="Next"
                  onClick={() => callTransport("next")}
                  className="text-cyan-400 hover:text-cyan-200 text-sm"
                >
                  ⏭
                </button>
              </div>
            </>
          )}

          <div
            className={`text-cyan-700 text-[9px] tracking-[0.1em] ${
              hasTrack ? "mt-3 pt-2 border-t border-cyan-500/10" : ""
            }`}
          >
            DEVICES
          </div>
          <div className="mt-1 space-y-1">
            {devices.length === 0 ? (
              <div className="text-cyan-800 italic text-[10px]">No devices found</div>
            ) : (
              devices.map((d) => (
                <div
                  key={d.id}
                  onClick={() => handleDeviceClick(d.id)}
                  className={`text-[10px] px-2 py-1 rounded-sm cursor-pointer truncate ${
                    d.is_active
                      ? "bg-cyan-500/20 text-cyan-200"
                      : "text-cyan-600 hover:bg-cyan-500/10"
                  }`}
                >
                  {d.is_active ? "● " : "○ "}
                  {d.name}
                </div>
              ))
            )}
          </div>

          {hasTrack && queue.length > 0 && (
            <div className="mt-3 pt-2 border-t border-cyan-500/10">
              <div className="text-cyan-700 text-[9px] tracking-[0.1em] mb-1">UP NEXT</div>
              <div className="space-y-1">
                {queue.slice(0, 5).map((item, i) => (
                  <div key={i} className="flex items-center gap-2 text-[10px]">
                    {item.album_art && (
                      <img
                        src={item.album_art}
                        alt=""
                        className="w-4 h-4 rounded-sm object-cover flex-shrink-0"
                      />
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="text-cyan-400 truncate">{item.track}</div>
                      <div className="text-cyan-700 truncate">{item.artist}</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
