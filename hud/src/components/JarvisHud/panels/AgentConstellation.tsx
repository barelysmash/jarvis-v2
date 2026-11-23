import type { AgentActivity, AgentLiveState } from '../hooks/useAgentActivity';

/**
 * AgentConstellation — the JAM star pattern, drawn literally.
 *
 * Every subagent declared in agents.yaml is a satellite node on an arc
 * beneath the lens, spoked to the iris. JARVIS is the hub; the engines are
 * the spokes. A node lights and its spoke carries energy outward while one
 * of that agent's tools is running, flashes red on failure, and sits dim
 * with a dashed ring when the registry reports it never loaded (missing
 * key, disabled, crashed on start).
 *
 * Stage geometry (SVG units, viewBox -700..700 × -394..394): the lens
 * reaches r≈215; the arc sits at r=272 so nodes stay left of the Chat panel
 * (starts x≈+180) and above the wordmark at y=345.
 *
 * v2.19 declutter: with 11 agents the nodes sit ~30 units apart, and a full
 * name plus a status caption under every node (up to ~75 units wide each)
 * smeared into one unreadable band. Now each node carries only a 3-letter
 * tag, and a single readout line under the arc says what matters: which
 * agent is running what, what just failed, or the roster count when quiet.
 * Full name, transport, call count and tool list stay on hover.
 */

const HUB_R = 222;      // where spokes leave the lens
const ARC_R = 272;      // node ring
const NODE_R = 8;
// Bare `ui-monospace` has no fallback in an SVG attribute and resolves to a
// serif face on Windows/Linux; give it the same stack the stage CSS uses.
const MONO = "ui-monospace, 'SF Mono', Menlo, Consolas, monospace";
const MAX_SPREAD = 64;  // degrees across the whole arc
const MAX_STEP = 16;    // degrees between neighbours

const COLORS: Record<AgentLiveState, { ring: string; dot: string; spoke: string; text: string }> = {
  offline: { ring: '#005566', dot: '#003844', spoke: '#003844', text: '#3a6b76' },
  idle:    { ring: '#4dd0e1', dot: '#0096b8', spoke: '#004d5c', text: '#80deea' },
  active:  { ring: '#00e5ff', dot: '#e0f7fa', spoke: '#00e5ff', text: '#e0f7fa' },
  error:   { ring: '#ff5252', dot: '#ff8a80', spoke: '#ff5252', text: '#ff8a80' },
};

function polar(deg: number, r: number): [number, number] {
  const rad = (deg * Math.PI) / 180;
  return [r * Math.cos(rad), r * Math.sin(rad)];
}

function arcPath(fromDeg: number, toDeg: number, r: number): string {
  const [x1, y1] = polar(fromDeg, r);
  const [x2, y2] = polar(toDeg, r);
  return `M ${x1.toFixed(1)} ${y1.toFixed(1)} A ${r} ${r} 0 0 1 ${x2.toFixed(1)} ${y2.toFixed(1)}`;
}

function offlineReason(a: AgentActivity): string {
  const r = a.info.reason ?? '';
  if (a.info.status === 'disabled') return 'PARKED';
  if (/missing env/i.test(r)) return 'NO KEY';
  if (a.info.status === 'failed') return 'FAILED';
  return 'OFFLINE';
}

/** Unique 3-letter tag per agent: first three letters, falling back to
 *  first-two-plus-last, then first-two-plus-digit, when names collide
 *  (`barelyswing` / `barelyday` → BAR / BAY). */
export function agentTags(names: string[]): string[] {
  const used = new Set<string>();
  return names.map((raw) => {
    const n = raw.replace(/[^a-z0-9]/gi, '').toUpperCase() || '?';
    const candidates = [n.slice(0, 3), n.slice(0, 2) + n.slice(-1)];
    for (let d = 2; d <= 9; d++) candidates.push(n.slice(0, 2) + d);
    const tag = candidates.find((c) => !used.has(c)) ?? n.slice(0, 3);
    used.add(tag);
    return tag;
  });
}

const clip = (s: string, max: number) => (s.length > max ? s.slice(0, max - 1) + '…' : s);

/** The one line of text under the arc. Priority: running > failed > roster. */
function readout(agents: AgentActivity[]): { text: string; tone: AgentLiveState } {
  const active = agents.filter((a) => a.state === 'active');
  if (active.length) {
    const first = active[0];
    const more = active.length > 1 ? `  +${active.length - 1}` : '';
    return {
      text: `${first.info.name.toUpperCase()} ▸ ${clip(first.currentTool ?? 'working', 26)}${more}`,
      tone: 'active',
    };
  }
  const failed = agents.filter((a) => a.state === 'error');
  if (failed.length) {
    return {
      text: `${failed.map((a) => a.info.name.toUpperCase()).join(' · ')} ▸ ERROR`,
      tone: 'error',
    };
  }
  const off = agents.filter((a) => a.state === 'offline');
  const ready = agents.length - off.length;
  if (!off.length) return { text: `${agents.length} AGENTS · ALL READY`, tone: 'idle' };
  const who =
    off.length <= 2
      ? off.map((a) => `${a.info.name.toUpperCase()} ${offlineReason(a)}`).join(' · ')
      : `${off.length} OFFLINE`;
  return { text: `${ready}/${agents.length} READY · ${who}`, tone: 'idle' };
}

export function AgentConstellation({ agents }: { agents: AgentActivity[] }) {
  const n = agents.length;
  if (n === 0) return null;

  const step = n === 1 ? 0 : Math.min(MAX_STEP, MAX_SPREAD / (n - 1));
  const spread = step * (n - 1);
  const start = 90 - spread / 2;
  const anyActive = agents.some((a) => a.state === 'active');
  const tags = agentTags(agents.map((a) => a.info.name));
  const line = readout(agents);

  return (
    <g className="jhud-agents" data-active={anyActive ? '1' : '0'}>
      <defs>
        <filter id="jhud-agent-glow" x="-60%" y="-60%" width="220%" height="220%">
          <feGaussianBlur stdDeviation="2.2" />
        </filter>
      </defs>

      {/* faint reference arc, same vocabulary as the lens' guide circles */}
      <path
        d={arcPath(start - 9, start + spread + 9, ARC_R)}
        fill="none"
        stroke="#4dd0e1"
        strokeWidth="0.5"
        strokeDasharray="2 5"
        opacity="0.35"
      />

      {agents.map((a, i) => {
        // Angles grow clockwise (SVG y is down), so walk them backwards to
        // keep agents.yaml declaration order reading left → right.
        const deg = start + (n - 1 - i) * step;
        const [hx, hy] = polar(deg, HUB_R);
        const [nx, ny] = polar(deg, ARC_R - NODE_R - 2);
        const [cx, cy] = polar(deg, ARC_R);
        const c = COLORS[a.state];
        const lit = a.state === 'active' || a.state === 'error';
        const titleLines = [
          `${a.info.name} — ${a.info.transport} — ${a.info.status}` +
            (a.info.reason ? ` (${a.info.reason})` : ''),
          a.info.description,
          a.state === 'offline'
            ? offlineReason(a)
            : `${a.calls} call${a.calls === 1 ? '' : 's'} this session` +
              (a.errors ? `, ${a.errors} failed` : '') +
              (a.lastTool ? ` — last: ${a.lastTool}` : ''),
          a.info.tools.length ? `tools: ${a.info.tools.join(', ')}` : 'no tools registered',
        ];

        return (
          <g key={a.info.name} className={`jhud-agent jhud-agent-${a.state}`}>
            <title>{titleLines.join('\n')}</title>

            {/* spoke: hub → node */}
            <line
              className="jhud-agent-spoke"
              x1={hx} y1={hy} x2={nx} y2={ny}
              stroke={c.spoke}
              strokeWidth={a.state === 'active' ? 1.4 : 0.8}
              strokeDasharray={a.state === 'offline' ? '2 4' : a.state === 'active' ? '6 5' : undefined}
              strokeLinecap="round"
              opacity={a.state === 'offline' ? 0.5 : 0.9}
            />
            {a.state === 'active' && (
              <line
                x1={hx} y1={hy} x2={nx} y2={ny}
                stroke={c.spoke}
                strokeWidth={3}
                opacity={0.45}
                filter="url(#jhud-agent-glow)"
              />
            )}

            {/* node */}
            <g transform={`translate(${cx.toFixed(1)}, ${cy.toFixed(1)})`}>
              {a.state !== 'offline' && (
                <circle
                  className="jhud-agent-halo"
                  r={NODE_R + 5}
                  fill={c.ring}
                  opacity={a.state === 'active' ? 0.22 : a.state === 'error' ? 0.2 : 0.06}
                  filter="url(#jhud-agent-glow)"
                />
              )}
              <circle
                className="jhud-agent-ring"
                r={NODE_R}
                fill="#000a14"
                fillOpacity={0.85}
                stroke={c.ring}
                strokeWidth={a.state === 'active' ? 1.8 : 1.2}
                strokeDasharray={a.state === 'offline' ? '2.5 2.5' : undefined}
                opacity={a.state === 'offline' ? 0.6 : 1}
              />
              {a.state !== 'offline' && (
                <circle className="jhud-agent-dot" r={3.4} fill={c.dot} />
              )}
              {/* transport glyph: ring tick for mcp-stdio, none for in-process adapters */}
              {a.info.transport === 'mcp-stdio' && (
                <circle r={NODE_R + 2.5} fill="none" stroke={c.ring}
                  strokeWidth="0.6" strokeDasharray="1.5 3" opacity={0.7} />
              )}

              {/* tag — the only per-node text; full detail is on hover */}
              <text
                className="jhud-agent-caption"
                y={NODE_R + 12}
                textAnchor="middle"
                fontSize={7.5}
                fill={c.text}
                fontFamily={MONO}
                fontWeight={lit ? 600 : 400}
                letterSpacing={1}
                opacity={a.state === 'offline' ? 0.6 : lit ? 1 : 0.7}
              >
                {tags[i]}
              </text>
              {/* generous invisible hit area so the hover tooltip is easy to land */}
              <circle r={NODE_R + 5} fill="transparent" />
            </g>
          </g>
        );
      })}

      {/* single status readout under the arc */}
      <text
        className="jhud-agent-readout"
        y={ARC_R + 42}
        textAnchor="middle"
        fontSize={9}
        fill={COLORS[line.tone].text}
        fontFamily={MONO}
        letterSpacing={2.2}
        opacity={line.tone === 'idle' ? 0.6 : 1}
      >
        {line.text}
      </text>
    </g>
  );
}
