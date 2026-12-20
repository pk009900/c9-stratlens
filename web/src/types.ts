export interface IndexTeam {
  team_id: string;
  team_name: string;
  is_c9: boolean;
  games_total: number;
  rounds_total: number;
  maps: string[];
  op_rounds: number;
  casts_total: number;
}

export interface IndexPayload {
  generated_at: string;
  scope: string;
  audit: {
    series_processed: number;
    games_valid: number;
    games_rolled_back: number;
    rounds_total: number;
    casts_in_grid: number;
    casts_recovered_pre_round: number;
    casts_gap_fixed: number;
    op_rounds: number;
  };
  invalid_game_rows_skipped: number;
  maps: string[];
  patches: string[];
  teams: IndexTeam[];
}

export interface ClusterPoint {
  nx: number;
  ny: number;
  vx: number;
  vy: number;
  zone: string;
  rounds_hit: number;
  total_rounds: number;
  pct: number;
  ci_low: number;
  ci_high: number;
  events: number;
  top_ability: string;
  top_agent: string;
  top_player: string;
  buckets: Record<string, number>;
  pct_5hz: number;
  recovered_pre_round: number;
  agg_pct: number;
}

export interface UtilityTierData {
  total_rounds: number;
  total_casts: number;
  recovered_pre_round: number;
  clusters: ClusterPoint[];
  top_abilities: { ability: string; casts: number }[];
}

export interface TimeSliceData {
  samples: number;
  agg_pct: number;
  passive_pct: number;
  clusters: ClusterPoint[];
}

export interface SniperHolder {
  player: string;
  agent: string;
  rounds: number;
  share_pct: number;
}

export interface OperatorProfile {
  total_rounds: number;
  op_rounds: number;
  op_rate_pct: number;
  op_def_rounds: number;
  op_def_rate_pct: number;
  op_atk_rounds: number;
  op_atk_rate_pct: number;
  odin_rounds: number;
  win_rate_with_op: number;
  win_rate_without_op: number;
  first_bloods: number;
  first_deaths: number;
  primary_sniper: SniperHolder | null;
  holders: SniperHolder[];
  time_slices: Record<string, TimeSliceData>;
  all_def_clusters: ClusterPoint[];
}

export interface AntiStratCard {
  type: 'self_scout' | 'anti_strat';
  category: 'utility' | 'operator';
  map: string;
  headline: string;
  evidence: string;
  action: string;
  confidence: 'High' | 'Medium';
  sample: string;
}

export interface MapBundle {
  map: string;
  rounds_total: number;
  rounds_def: number;
  rounds_atk: number;
  win_rate_pct: number;
  utility: Record<'defender' | 'attacker', Record<string, UtilityTierData>>;
  operator: OperatorProfile;
  anti_strats: AntiStratCard[];
}

export interface TeamPayload {
  team_id: string;
  team_name: string;
  is_c9: boolean;
  rounds_total: number;
  games_total: number;
  maps: string[];
  patches: string[];
  map_data: Record<string, MapBundle>;
}
