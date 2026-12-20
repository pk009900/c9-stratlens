import React from 'react';
import { ClusterPoint } from '../types';

interface Props {
  mapName: string;
  clusters: ClusterPoint[];
  selectedIdx: number;
  onSelect: (idx: number) => void;
  mode: 'utility' | 'operator';
  showAimVectors?: boolean;
}

const SECTORS = [
  ['NW', 'N', 'NE'],
  ['W', 'MID', 'E'],
  ['SW', 'S', 'SE'],
];

export const TacticalMap: React.FC<Props> = ({
  mapName,
  clusters,
  selectedIdx,
  onSelect,
  mode,
  showAimVectors = true,
}) => {
  const W = 520;
  const H = 520;
  const PAD = 34;
  const INNER = W - PAD * 2;
  const accent = mode === 'utility' ? '#00aeef' : '#f43f5e';
  const accentSoft = mode === 'utility' ? 'rgba(0,174,239,' : 'rgba(244,63,94,';

  const toX = (nx: number) => PAD + nx * INNER;
  const toY = (ny: number) => PAD + ny * INNER;

  return (
    <div className="map-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} className="map-svg" role="img" aria-label={`${mapName} tactical heatmap`}>
        <defs>
          <radialGradient id="heatUtil" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#00aeef" stopOpacity="0.62" />
            <stop offset="55%" stopColor="#0284c7" stopOpacity="0.24" />
            <stop offset="100%" stopColor="#0284c7" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="heatOp" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#f43f5e" stopOpacity="0.65" />
            <stop offset="55%" stopColor="#e11d48" stopOpacity="0.24" />
            <stop offset="100%" stopColor="#e11d48" stopOpacity="0" />
          </radialGradient>
          <marker id="arrowHead" markerWidth="7" markerHeight="7" refX="5" refY="3.5" orient="auto">
            <polygon points="0 0, 7 3.5, 0 7" fill="#fcd34d" />
          </marker>
        </defs>

        {/* Background */}
        <rect x={0} y={0} width={W} height={H} fill="#060b16" rx={8} />
        <rect x={PAD} y={PAD} width={INNER} height={INNER} fill="#0b1324" stroke="#1e293b" strokeWidth={1.5} rx={6} />

        {/* 3x3 tactical sector grid */}
        {[1 / 3, 2 / 3].map((f, i) => (
          <React.Fragment key={i}>
            <line x1={PAD + f * INNER} y1={PAD} x2={PAD + f * INNER} y2={PAD + INNER} stroke="#1e293b" strokeDasharray="4 4" />
            <line x1={PAD} y1={PAD + f * INNER} x2={PAD + INNER} y2={PAD + f * INNER} stroke="#1e293b" strokeDasharray="4 4" />
          </React.Fragment>
        ))}

        {/* Sector watermarks */}
        {SECTORS.map((row, r) =>
          row.map((lbl, c) => (
            <text
              key={`${r}-${c}`}
              x={PAD + (c + 0.5) * (INNER / 3)}
              y={PAD + (r + 0.5) * (INNER / 3)}
              textAnchor="middle"
              dominantBaseline="middle"
              fill="#1e293b"
              fontSize="15"
              fontWeight="800"
              letterSpacing="2"
            >
              {lbl}
            </text>
          ))
        )}

        {/* Map title */}
        <text x={PAD + 10} y={22} fill="#94a3b8" fontSize="12" fontWeight="700">
          MAP: {mapName.toUpperCase()} (NORMALIZED GRID BOUNDS 0.00 - 1.00)
        </text>

        {/* Smooth density heat blobs */}
        {clusters.map((cl, idx) => {
          const cx = toX(cl.nx);
          const cy = toY(cl.ny);
          const radius = Math.max(30, Math.min(82, 26 + cl.pct * 0.9));
          return (
            <circle
              key={`heat-${idx}`}
              cx={cx}
              cy={cy}
              r={radius}
              fill={mode === 'utility' ? 'url(#heatUtil)' : 'url(#heatOp)'}
            />
          );
        })}

        {/* Aim vector rays (3D supplement view_xy) */}
        {showAimVectors &&
          mode === 'utility' &&
          clusters.map((cl, idx) => {
            const mag = Math.hypot(cl.vx, cl.vy);
            if (mag < 0.05) return null;
            const cx = toX(cl.nx);
            const cy = toY(cl.ny);
            const len = 34;
            const ex = cx + (cl.vx / mag) * len;
            const ey = cy + (cl.vy / mag) * len;
            return (
              <line
                key={`vec-${idx}`}
                x1={cx}
                y1={cy}
                x2={ex}
                y2={ey}
                stroke="#fcd34d"
                strokeWidth={2}
                strokeOpacity={idx === selectedIdx ? 1 : 0.72}
                markerEnd="url(#arrowHead)"
              />
            );
          })}

        {/* Clickable hotspot bubbles */}
        {clusters.map((cl, idx) => {
          const cx = toX(cl.nx);
          const cy = toY(cl.ny);
          const isSel = idx === selectedIdx;
          const r = isSel ? 17 : 13;
          return (
            <g
              key={`node-${idx}`}
              onClick={() => onSelect(idx)}
              style={{ cursor: 'pointer' }}
            >
              {isSel && (
                <circle
                  cx={cx}
                  cy={cy}
                  r={24}
                  fill="none"
                  stroke="#f8fafc"
                  strokeWidth={2}
                  strokeDasharray="4 3"
                />
              )}
              <circle
                cx={cx}
                cy={cy}
                r={r}
                fill={`${accentSoft}${isSel ? '0.95)' : '0.78)'}`}
                stroke={isSel ? '#ffffff' : accent}
                strokeWidth={isSel ? 2.5 : 1.5}
              />
              <text
                x={cx}
                y={cy + 1}
                textAnchor="middle"
                dominantBaseline="middle"
                fill="#020617"
                fontSize="11"
                fontWeight="800"
              >
                {idx + 1}
              </text>
              <text
                x={cx}
                y={cy + r + 13}
                textAnchor="middle"
                fill="#e2e8f0"
                fontSize="10.5"
                fontWeight="700"
              >
                {cl.pct}% ({cl.rounds_hit}/{cl.total_rounds})
              </text>
            </g>
          );
        })}
      </svg>

      <div className="map-legend">
        <span>Click any numbered cluster (#1-#{clusters.length}) to inspect exact round evidence &amp; Wilson 95% CI.</span>
        {mode === 'utility' && <span>Gold arrows = 3D supplement aim-ray direction</span>}
      </div>
    </div>
  );
};
