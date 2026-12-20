import React, { useEffect, useMemo, useState } from 'react';
import {
  Crosshair,
  Download,
  Radar,
  ShieldAlert,
  Sparkles,
  Target,
} from 'lucide-react';
import { TacticalMap } from './components/TacticalMap';
import { ClusterPoint, IndexPayload, TeamPayload } from './types';

type TabMode = 'utility' | 'operator' | 'playbook';
const TIERS = ['placeable', 'recon', 'smokes', 'flashes', 'stall', 'all'] as const;
const TIME_SLICES = ['all', 'buy_phase', '0-20s', '20-40s', '40s+'] as const;
const OP_SLICES = ['all', '0-20s', '20-40s', '40s+'] as const;

export const App: React.FC = () => {
  const [indexData, setIndexData] = useState<IndexPayload | null>(null);
  const [teamId, setTeamId] = useState<string>('');
  const [teamSearch, setTeamSearch] = useState('');
  const [teamData, setTeamData] = useState<TeamPayload | null>(null);
  const [selectedMap, setSelectedMap] = useState<string>('');
  const [tab, setTab] = useState<TabMode>('utility');

  // Utility filters
  const [side, setSide] = useState<'defender' | 'attacker'>('defender');
  const [tier, setTier] = useState<(typeof TIERS)[number]>('placeable');
  const [timeFilter, setTimeFilter] = useState<(typeof TIME_SLICES)[number]>('all');
  const [selectedClusterIdx, setSelectedClusterIdx] = useState<number>(0);

  // Operator filter
  const [opSlice, setOpSlice] = useState<(typeof OP_SLICES)[number]>('all');

  useEffect(() => {
    fetch('./data/index.json')
      .then((r) => r.json())
      .then((d: IndexPayload) => {
        setIndexData(d);
        // Default to top non-C9 opponent (e.g., G2 / Sentinels) or first team
        const defaultTeam = d.teams.find((t) => t.team_name.includes('G2')) || d.teams[0];
        if (defaultTeam) setTeamId(defaultTeam.team_id);
      });
  }, []);

  useEffect(() => {
    if (!teamId) return;
    fetch(`./data/teams/${teamId}.json`)
      .then((r) => r.json())
      .then((d: TeamPayload) => {
        setTeamData(d);
        if (d.maps.length > 0) {
          setSelectedMap((prev) => (d.maps.includes(prev) ? prev : d.maps[0]));
        }
        setSelectedClusterIdx(0);
      });
  }, [teamId]);

  const mapBundle = useMemo(() => {
    if (!teamData || !selectedMap) return null;
    return teamData.map_data[selectedMap] || null;
  }, [teamData, selectedMap]);

  const utilData = mapBundle?.utility?.[side]?.[tier] || null;

  const filteredUtilClusters: ClusterPoint[] = useMemo(() => {
    if (!utilData) return [];
    if (timeFilter === 'all') return utilData.clusters;
    return utilData.clusters.filter((c) => (c.buckets[timeFilter] || 0) > 0);
  }, [utilData, timeFilter]);

  const opClusters: ClusterPoint[] = useMemo(() => {
    if (!mapBundle) return [];
    if (opSlice === 'all') return mapBundle.operator.all_def_clusters;
    return mapBundle.operator.time_slices[opSlice]?.clusters || [];
  }, [mapBundle, opSlice]);

  const activeClusters = tab === 'utility' ? filteredUtilClusters : opClusters;
  const activeCluster = activeClusters[selectedClusterIdx] || activeClusters[0] || null;

  const c9Teams = useMemo(
    () => (indexData?.teams || []).filter((t) => t.is_c9),
    [indexData]
  );
  const teamSearchQuery = teamSearch.trim().toLowerCase();
  const filteredTeams = (indexData?.teams || []).filter((t) =>
    t.team_name.toLowerCase().includes(teamSearchQuery)
  );
  const selectedTeam = indexData?.teams.find((t) => t.team_id === teamId);
  const selectedTeamIsFiltered = filteredTeams.some((t) => t.team_id === teamId);

  const exportBrief = () => {
    if (!teamData || !mapBundle) return;
    const lines = [
      `# C9 StratLens Tactical Brief — ${teamData.team_name} on ${mapBundle.map.toUpperCase()}`,
      `Generated from official GRID esports telemetry (${indexData?.audit.series_processed} series, ${indexData?.audit.rounds_total} rounds).`,
      ``,
      `## Map Sample`,
      `- Rounds analyzed: ${mapBundle.rounds_total} (${mapBundle.rounds_def} Def / ${mapBundle.rounds_atk} Atk) · Round Win Rate: ${mapBundle.win_rate_pct}%`,
      `- Operator rounds: ${mapBundle.operator.op_rounds}/${mapBundle.operator.total_rounds} (${mapBundle.operator.op_rate_pct}%) · Win Rate w/ OP: ${mapBundle.operator.win_rate_with_op}% vs w/o OP: ${mapBundle.operator.win_rate_without_op}%`,
      ``,
      `## ${teamData.is_c9 ? 'Cloud9 Self-Scouting Alerts' : 'Cloud9 Anti-Strat Recommendations'}`,
      ...mapBundle.anti_strats.flatMap((s, i) => [
        `### ${i + 1}. ${s.headline} [${s.confidence} Confidence · ${s.sample}]`,
        `- **Evidence:** ${s.evidence}`,
        `- **Recommended Action:** ${s.action}`,
        ``,
      ]),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `C9_StratLens_${teamData.team_name.replace(/\s+/g, '_')}_${mapBundle.map}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!indexData || !teamData || !mapBundle) {
    return (
      <div className="app">
        <div className="empty-state">Loading C9 StratLens aggregated GRID scouting bundles...</div>
      </div>
    );
  }

  const op = mapBundle.operator;
  const opWinDelta = +(op.win_rate_with_op - op.win_rate_without_op).toFixed(1);

  return (
    <div className="app">
      {/* Header */}
      <header className="header">
        <div className="brand">
          <div className="brand-badge">C9</div>
          <div>
            <h1>C9 StratLens</h1>
            <p>VALORANT &amp; Game Changers Utility Placement &amp; Operator Tendency Profiler</p>
          </div>
        </div>
        <div className="header-actions">
          <span className="audit-pill">
            <strong>{indexData.audit.series_processed}</strong> Series ·{' '}
            <strong>{indexData.audit.rounds_total.toLocaleString()}</strong> Rounds ·{' '}
            <strong>{indexData.audit.casts_recovered_pre_round.toLocaleString()}</strong> Buy-Phase Setups Recovered
          </span>
          {c9Teams.map((c9) => (
            <button
              key={c9.team_id}
              className={`btn ${teamId === c9.team_id ? 'btn-active' : 'btn-c9'}`}
              onClick={() => {
                setTeamSearch('');
                setTeamId(c9.team_id);
              }}
            >
              <ShieldAlert size={14} />
              Self-Scout {c9.team_name}
            </button>
          ))}
          <button className="btn" onClick={exportBrief}>
            <Download size={14} />
            Export Brief (.md)
          </button>
        </div>
      </header>

      {/* Primary Coach Filter Bar */}
      <section className="controls">
        <div className="field">
          <label htmlFor="team-search">Search teams</label>
          <input
            id="team-search"
            className="team-search"
            type="search"
            value={teamSearch}
            onChange={(e) => setTeamSearch(e.target.value)}
            placeholder="Type a team name..."
            autoComplete="off"
          />
          <label htmlFor="target-team">Target Team ({indexData.teams.length} Pro Teams — VCT Americas, Masters &amp; GC)</label>
          <select id="target-team" value={teamId} onChange={(e) => setTeamId(e.target.value)}>
            {!selectedTeamIsFiltered && selectedTeam && (
              <option value={selectedTeam.team_id} disabled>
                Current selection: {selectedTeam.team_name} (not in search results)
              </option>
            )}
            {filteredTeams.map((t) => (
              <option key={t.team_id} value={t.team_id}>
                {t.is_c9 ? '★ [SELF-SCOUT] ' : ''}
                {t.team_name} — {t.games_total} maps · {t.rounds_total} rounds · {t.op_rounds} OP rounds
              </option>
            ))}
          </select>
          {filteredTeams.length === 0 && (
            <p className="field-hint" role="status">
              No teams match “{teamSearch.trim()}”. Clear the search to see all teams; your current selection is unchanged.
            </p>
          )}
        </div>

        <div className="field">
          <label>Map ({teamData.maps.length} Played)</label>
          <select
            value={selectedMap}
            onChange={(e) => {
              setSelectedMap(e.target.value);
              setSelectedClusterIdx(0);
            }}
          >
            {teamData.maps.map((m) => {
              const mb = teamData.map_data[m];
              return (
                <option key={m} value={m}>
                  {m.toUpperCase()} — {mb.rounds_total} rounds ({mb.win_rate_pct}% RW%)
                </option>
              );
            })}
          </select>
        </div>

        <div className="tabs">
          <button className={`tab ${tab === 'utility' ? 'active' : ''}`} onClick={() => { setTab('utility'); setSelectedClusterIdx(0); }}>
            <Radar size={15} /> Utility Engine
          </button>
          <button className={`tab ${tab === 'operator' ? 'active' : ''}`} onClick={() => { setTab('operator'); setSelectedClusterIdx(0); }}>
            <Crosshair size={15} /> Operator Profiler
          </button>
          <button className={`tab ${tab === 'playbook' ? 'active' : ''}`} onClick={() => setTab('playbook')}>
            <Sparkles size={15} /> {teamData.is_c9 ? 'Self-Scout Alerts' : 'C9 Anti-Strat'} ({mapBundle.anti_strats.length})
          </button>
        </div>
      </section>

      {/* TAB 1: UTILITY PLACEMENT & ABILITY ENGINE */}
      {tab === 'utility' && utilData && (
        <>
          <div className="subbar">
            <div className="pill-group">
              <span className="pill-label">Side:</span>
              {(['defender', 'attacker'] as const).map((s) => (
                <button
                  key={s}
                  className={`btn ${side === s ? 'btn-active' : ''}`}
                  onClick={() => { setSide(s); setSelectedClusterIdx(0); }}
                >
                  {s === 'defender' ? `Defense (${mapBundle.rounds_def}r)` : `Attack (${mapBundle.rounds_atk}r)`}
                </button>
              ))}
            </div>

            <div className="pill-group">
              <span className="pill-label">Utility Tier:</span>
              {TIERS.map((t) => (
                <button
                  key={t}
                  className={`btn ${tier === t ? 'btn-active' : ''}`}
                  onClick={() => { setTier(t); setSelectedClusterIdx(0); }}
                >
                  {t === 'placeable' ? '★ Placeable' : t.charAt(0).toUpperCase() + t.slice(1)}
                </button>
              ))}
            </div>

            <div className="pill-group">
              <span className="pill-label">Time:</span>
              {TIME_SLICES.map((ts) => (
                <button
                  key={ts}
                  className={`btn ${timeFilter === ts ? 'btn-active' : ''}`}
                  onClick={() => { setTimeFilter(ts); setSelectedClusterIdx(0); }}
                >
                  {ts === 'buy_phase' ? 'Buy Phase' : ts.toUpperCase()}
                </button>
              ))}
            </div>
          </div>

          <div className="main-grid">
            <div className="card">
              <div className="card-title">
                <span>
                  {teamData.team_name} · {selectedMap.toUpperCase()} · {side.toUpperCase()} {tier.toUpperCase()} HEATMAP
                </span>
                <span className="badge badge-c9">
                  {utilData.total_casts} casts · {utilData.recovered_pre_round} pre-round recovered
                </span>
              </div>
              <TacticalMap
                mapName={selectedMap}
                clusters={filteredUtilClusters}
                selectedIdx={selectedClusterIdx}
                onSelect={setSelectedClusterIdx}
                mode="utility"
              />
            </div>

            <div className="card">
              <div className="card-title">
                <span>Coach Evidence &amp; Cluster Breakdown</span>
                <span className="badge badge-emerald">Sample: {utilData.total_rounds} rounds</span>
              </div>

              {activeCluster ? (
                <div className="strat-card" style={{ marginBottom: 14 }}>
                  <h3>
                    #{selectedClusterIdx + 1} {activeCluster.top_agent.toUpperCase()} ·{' '}
                    {activeCluster.top_ability.replace(/-/g, ' ').toUpperCase()} @ {activeCluster.zone}
                  </h3>
                  <div className="ev">
                    <strong>{teamData.team_name}</strong> uses{' '}
                    <strong>{activeCluster.top_ability.replace(/-/g, ' ')}</strong> at{' '}
                    <strong>
                      {activeCluster.zone} ({activeCluster.nx.toFixed(2)}, {activeCluster.ny.toFixed(2)})
                    </strong>{' '}
                    in <strong>{activeCluster.rounds_hit}/{activeCluster.total_rounds}</strong> {side} rounds (
                    <strong>{activeCluster.pct}%</strong>, 95% Wilson CI: {activeCluster.ci_low}%–{activeCluster.ci_high}%).
                  </div>
                  <div className="cluster-meta">
                    <span>Primary Player: <strong>{activeCluster.top_player}</strong></span>
                    <span>Total Casts: <strong>{activeCluster.events}</strong></span>
                    <span>5 Hz Precision: <strong>{activeCluster.pct_5hz}%</strong></span>
                    {activeCluster.recovered_pre_round > 0 && (
                      <span style={{ color: '#fcd34d' }}>
                        +{activeCluster.recovered_pre_round} Buy-Phase Recovered
                      </span>
                    )}
                  </div>
                </div>
              ) : (
                <div className="empty-state">No clusters match the current filter slice.</div>
              )}

              <div className="cluster-list">
                {filteredUtilClusters.map((cl, idx) => (
                  <div
                    key={idx}
                    className={`cluster-item ${idx === selectedClusterIdx ? 'selected' : ''}`}
                    onClick={() => setSelectedClusterIdx(idx)}
                  >
                    <div className="cluster-top">
                      <span className="cluster-title">
                        #{idx + 1} {cl.zone} — {cl.top_agent.toUpperCase()} ({cl.top_ability.replace(/-/g, ' ')})
                      </span>
                      <span className="badge badge-c9">
                        {cl.pct}% ({cl.rounds_hit}/{cl.total_rounds}r)
                      </span>
                    </div>
                    <div className="cluster-meta">
                      <span>Player: {cl.top_player}</span>
                      <span>CI: {cl.ci_low}–{cl.ci_high}%</span>
                      <span>
                        Timing:{' '}
                        {Object.entries(cl.buckets)
                          .map(([k, v]) => `${k}:${v}`)
                          .join(' · ')}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}

      {/* TAB 2: OPERATOR & ODIN SNIPER PROFILER */}
      {tab === 'operator' && (
        <>
          <div className="kpi-grid">
            <div className="kpi">
              <div className="k-label">Operator Possession</div>
              <div className="k-val" style={{ color: '#00aeef' }}>{op.op_rate_pct}%</div>
              <div className="k-sub">
                {op.op_rounds}/{op.total_rounds} rounds (Def {op.op_def_rate_pct}% · Atk {op.op_atk_rate_pct}%)
              </div>
            </div>
            <div className="kpi">
              <div className="k-label">Win Rate With OP</div>
              <div className="k-val" style={{ color: opWinDelta >= 0 ? '#10b981' : '#f43f5e' }}>
                {op.win_rate_with_op}%
              </div>
              <div className="k-sub">
                vs {op.win_rate_without_op}% without ({opWinDelta >= 0 ? `+${opWinDelta}` : opWinDelta} pp)
              </div>
            </div>
            <div className="kpi">
              <div className="k-label">Primary Sniper</div>
              <div className="k-val" style={{ fontSize: 18 }}>
                {op.primary_sniper ? op.primary_sniper.player : 'None'}
              </div>
              <div className="k-sub">
                {op.primary_sniper
                  ? `${op.primary_sniper.agent.toUpperCase()} · ${op.primary_sniper.share_pct}% of OP rounds`
                  : '0 Operator rounds on this map'}
              </div>
            </div>
            <div className="kpi">
              <div className="k-label">Opening Impact / Odin</div>
              <div className="k-val">
                {op.first_bloods} FB / {op.first_deaths} FD
              </div>
              <div className="k-sub">Odin rounds on map: {op.odin_rounds}</div>
            </div>
          </div>

          <div className="subbar">
            <div className="pill-group">
              <span className="pill-label">Defense OP Time Window:</span>
              {OP_SLICES.map((s) => (
                <button
                  key={s}
                  className={`btn ${opSlice === s ? 'btn-active' : ''}`}
                  onClick={() => { setOpSlice(s); setSelectedClusterIdx(0); }}
                >
                  {s === 'all' ? 'All Defense OP' : s}
                </button>
              ))}
            </div>
          </div>

          <div className="main-grid">
            <div className="card">
              <div className="card-title">
                <span>
                  {teamData.team_name} · {selectedMap.toUpperCase()} · OPERATOR DEFENSE ANGLES ({opSlice.toUpperCase()})
                </span>
                <span className="badge badge-danger">{op.op_def_rounds} Def OP rounds</span>
              </div>
              <TacticalMap
                mapName={selectedMap}
                clusters={opClusters}
                selectedIdx={selectedClusterIdx}
                onSelect={setSelectedClusterIdx}
                mode="operator"
                showAimVectors={false}
              />
            </div>

            <div className="card">
              <div className="card-title">
                <span>Time-Sliced Aggression (0–20s vs 20–40s vs 40s+)</span>
                <Target size={15} color="#f43f5e" />
              </div>

              {(['0-20s', '20-40s', '40s+'] as const).map((tb) => {
                const sl = op.time_slices[tb] || { samples: 0, agg_pct: 0, passive_pct: 0 };
                return (
                  <div className="bar-row" key={tb}>
                    <div className="bar-head">
                      <span>
                        <strong>{tb}</strong> ({sl.samples} positional samples)
                      </span>
                      <span style={{ color: '#fda4af' }}>
                        Aggressive: <strong>{sl.agg_pct}%</strong> · Passive: {sl.passive_pct}%
                      </span>
                    </div>
                    <div className="bar-track">
                      <div
                        className="bar-fill"
                        style={{
                          width: `${sl.agg_pct}%`,
                          background: 'linear-gradient(90deg, #f43f5e, #fb7185)',
                        }}
                      />
                    </div>
                  </div>
                );
              })}

              <div className="card-title" style={{ marginTop: 18 }}>
                <span>Operator Possession Shift (Player &amp; Agent)</span>
              </div>
              {op.holders.length === 0 ? (
                <div className="empty-state">No Operator rounds recorded on this map.</div>
              ) : (
                op.holders.map((h, i) => (
                  <div className="bar-row" key={i}>
                    <div className="bar-head">
                      <span>
                        <strong>{h.player}</strong> ({h.agent.toUpperCase()})
                      </span>
                      <span>
                        {h.rounds} rounds ({h.share_pct}%)
                      </span>
                    </div>
                    <div className="bar-track">
                      <div
                        className="bar-fill"
                        style={{
                          width: `${Math.min(100, h.share_pct)}%`,
                          background: 'linear-gradient(90deg, #00aeef, #38bdf8)',
                        }}
                      />
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </>
      )}

      {/* TAB 3: CLOUD9 ANTI-STRAT & SELF-SCOUTING PLAYBOOK */}
      {tab === 'playbook' && (
        <div className="main-grid">
          <div className="card">
            <div className="card-title">
              <span>
                {teamData.is_c9
                  ? `Self-Scouting Predictability Audit — ${teamData.team_name} on ${selectedMap.toUpperCase()}`
                  : `Cloud9 Anti-Strat Playbook vs ${teamData.team_name} on ${selectedMap.toUpperCase()}`}
              </span>
              <span className={`badge ${teamData.is_c9 ? 'badge-amber' : 'badge-c9'}`}>
                {mapBundle.anti_strats.length} Evidence-Backed Calls
              </span>
            </div>

            {mapBundle.anti_strats.length === 0 ? (
              <div className="empty-state">
                Not enough high-frequency patterns on {selectedMap.toUpperCase()} to trigger an alert (minimum 3 rounds &amp; 18% frequency).
              </div>
            ) : (
              mapBundle.anti_strats.map((card, i) => (
                <div key={i} className={`strat-card ${card.type === 'self_scout' ? 'self' : ''}`}>
                  <div className="cluster-top" style={{ marginBottom: 6 }}>
                    <h3>{card.headline}</h3>
                    <span className={`badge ${card.confidence === 'High' ? 'badge-emerald' : 'badge-amber'}`}>
                      {card.confidence} · {card.sample}
                    </span>
                  </div>
                  <div className="ev">{card.evidence}</div>
                  <div className="act">
                    <strong>{card.type === 'self_scout' ? 'Adjustment:' : 'C9 Counter-Strat:'}</strong> {card.action}
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="card">
            <div className="card-title">
              <span>GRID Telemetry &amp; Data Hygiene Audit</span>
              <span className="badge badge-emerald">0 Data Leaks</span>
            </div>
            <div className="cluster-list">
              <div className="cluster-item">
                <div className="cluster-top">
                  <span className="cluster-title">Valid Pro Series &amp; Maps Streamed</span>
                  <strong>{indexData.audit.series_processed} series / {indexData.audit.games_valid} maps</strong>
                </div>
                <div className="cluster-meta">
                  <span>{indexData.audit.rounds_total.toLocaleString()} rounds analyzed across VCT Americas, Masters &amp; GC</span>
                </div>
              </div>
              <div className="cluster-item">
                <div className="cluster-top">
                  <span className="cluster-title">Pre-Round Buy-Phase Setups Recovered</span>
                  <strong style={{ color: '#fcd34d' }}>+{indexData.audit.casts_recovered_pre_round.toLocaleString()} casts</strong>
                </div>
                <div className="cluster-meta">
                  <span>Recovered from in_grid=false supplement events matched into freezetime windows</span>
                </div>
              </div>
              <div className="cluster-item">
                <div className="cluster-top">
                  <span className="cluster-title">gap_exceeded Pose Fixes &amp; Rollbacks Dropped</span>
                  <strong>{indexData.audit.casts_gap_fixed.toLocaleString()} fixes · {indexData.audit.games_rolled_back} rollbacks</strong>
                </div>
                <div className="cluster-meta">
                  <span>Prevented cross-round interpolation artifacts &amp; abandoned-map contamination</span>
                </div>
              </div>
              <div className="cluster-item">
                <div className="cluster-top">
                  <span className="cluster-title">Operator Rounds Profiled</span>
                  <strong style={{ color: '#00aeef' }}>{indexData.audit.op_rounds.toLocaleString()} OP rounds</strong>
                </div>
                <div className="cluster-meta">
                  <span>Time-sliced across 0-20s, 20-40s, and 40s+ with spawn-vector aggression scoring</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
