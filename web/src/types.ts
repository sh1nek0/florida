export type SourceId =
  "mafiauniverse" | "media_game" | "go_mafia" | "wakeup_mafia" | "polemica";
export type Pool = "offline" | "online";
export interface Snapshot {
  id: string;
  value: number;
  games: number;
  provisional: boolean;
  pool: Pool;
  played_at: string;
  version: string;
}
export interface Rating {
  source: SourceId;
  system: string;
  value: number;
  source_url: string;
  observed_at: string;
}
export interface Statistics {
  games: number | null;
  wins: number | null;
  losses: number | null;
  win_rate: number | null;
  red_win_rate: number | null;
  black_win_rate: number | null;
  extra: number | null;
  mvp: number | null;
  penalties: number | null;
  roles: Record<string, { games: number | null; win_rate: number | null }>;
}
export interface Player {
  id: string;
  nickname: string;
  aliases: string[];
  clubs: string[];
  sources: SourceId[];
  fgr: Record<Pool, Snapshot | null>;
  statistics: Statistics;
  ratings: Rating[];
  activity?: { since: string; until: string; dated_records: number; event_records: number; undated_records: number; total_records: number; status: "observed" | "undated" | "profile_only"; coverage: string };
}
export interface Account {
  source: SourceId;
  external_id: string;
  source_url: string;
  observed_at: string;
  nickname: string;
  club: string | null;
  location: string | null;
  statistics: {
    games: number | null;
    wins: number | null;
    win_rate: number | null;
    average_extra: number | null;
    penalties_count: number | null;
    tournaments: number | null;
    rank: number | null;
  };
}
export interface Profile extends Player {
  pending_profiles?: { source: SourceId; source_url: string; nickname: string }[];
  game_results?: SourceGameResult[];
  result_statistics?: { source: SourceId; records: number; decided_games: number; wins: number; win_rate: number | null }[];
  accounts: Account[];
  rating_history: Snapshot[];
  original_rating_history: Rating[];
  games: {
    id: string;
    played_at: string;
    tournament: string;
    role: string;
    winner: string;
    won: boolean;
    mode: string;
    sources: { source: SourceId; url: string }[];
    conflicts: string[];
  }[];
}
export interface Source {
  id: SourceId;
  name: string;
  url: string;
  short: string;
  status: string;
  checked_at: string | null;
  data_observed_at: string | null;
  accounts: number;
  game_results?: number;
  coverage: string;
  limitations: string[];
}
export interface Manifest {
  player_redirects?: Record<string, string>;
  collection_period?: { since: string; until: string; coverage: string; undated_results: number };
  schema_version: number;
  generated_at: string;
  rating_version: string;
  repository_url: string | null;
  summary: {
    players: number;
    tournaments: number;
    game_results?: number;
    verified_games: number | null;
    sources_with_data: number;
  };
  sources: Source[];
  ranking_shards: string[];
  tournament_shards: string[];
  game_result_shards?: string[];
  limitations: string[];
}
export interface SourceGameResult {
  period_basis?: "dated" | "event" | "undated";
  id: string;
  source: SourceId;
  external_id: string | null;
  source_url: string;
  observed_at: string;
  played_date: string | null;
  played_at_text: string | null;
  tournament_name: string | null;
  number: string | null;
  table: string | null;
  round: string | null;
  judge: string | null;
  winner: "red" | "black" | null;
  outcome_text: string | null;
  mode: string;
  participants: {
    seat: number | null;
    result_rank?: number | null;
    nickname: string | null;
    player_id: string | null;
    account_key: string | null;
    role: string | null;
    role_text: string | null;
    score: number | null;
    extra: number | null;
    penalty: number | null;
    score_breakdown: string | null;
  }[];
  limitations: string[];
}
export interface Tournament {
  id: string;
  name: string;
  source: SourceId;
  source_url: string;
  start_date: string | null;
  end_date: string | null;
  club: string | null;
  location: string | null;
  scoring_system: string | null;
  mode: string;
  sources: { source: SourceId; url: string }[];
}
