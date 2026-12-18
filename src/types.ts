export type Direction = "OVER" | "UNDER";
export type Tier = "main" | "longshot" | "read";
export type Grade = "PENDING" | "WIN" | "LOSS" | "PUSH" | "VOID";

export interface Pick {
  id: string;
  sport: "NBA" | "NHL" | "NFL" | "CFB";
  slateDate: string;
  playerId: string;
  player: string;
  position: string;
  team: string;
  teamName: string;
  opponent: string;
  opponentName: string;
  matchup: string;
  home: boolean;
  gameId: string;
  startTimeUtc: string;
  startTimeCt: string;
  stat: string;
  statLabel: string;
  direction: Direction;
  tier: Tier;
  projectionKind: "mean" | "probability";
  projection: number;
  projectionDisplay: string;
  line: number;
  lineDisplay: string;
  lineSource: "model" | "fanduel" | "book" | string;
  lineLabel?: string;
  playUpToDisplay: string;
  playUpToKind: "line" | "odds";
  priceAmerican: number | null;
  oddsSource?: "fanduel" | "model" | "book";
  oddsDisplay?: string;
  book: string | null;
  bookLabel?: string | null;
  bookQuotes?: BookQuote[];
  onBoard?: boolean;
  prob: number;
  std?: number | null;
  streak?: { count: number; kind: "hot" | "cold"; label: string } | null;
  freshness?: "today" | "early";
  edgeScore: number;
  l5: string;
  l10: string;
  h2hGames?: number;
  h2hHits?: number;
  h2hAvg?: number | null;
  h2hOpponent?: string;
  h2hDisplay?: string | null;
  botRank?: number;
  leaderRank?: number;
  whyTop5?: string[];
  koatRank?: number;
  seasonAvg: number;
  l5Avg: number;
  l10Avg: number;
  sampleGames: number;
  rationale: string[];
  tags: string[];
  headshot: string | null;
  kind?: "milestone";
  rung?: number;
  anytime?: boolean;
  topRank?: number | null;
  injury?: InjuryFlag | null;
  units: number;
  roiBasis: string;
  status?: Grade;
  actual?: number | null;
  profit?: number | null;
  note?: string | null;
  assumedPrice?: number | null;
}

export interface InjuryFlag {
  status: string | null;
  newsId: string | null;
  teammatesOut: string[];
}

export interface BookQuote {
  book: string;
  label: string;
  line: number | null;
  lineDisplay: string | null;
  price: number;
  link?: string | null;
  sid?: string | null;
  marketSid?: string | null;
  eventSid?: string | null;
}

export interface TeamMarket {
  kind: string;
  label: string;
  team: string | null;
  side: string;
  line: number | null;
  lineDisplay: string | null;
  projection: number;
  prob: number;
  priceAmerican: number;
  oddsDisplay: string;
  oddsSource: "model";
}

export interface TeamBoard {
  available: boolean;
  method: string;
  note: string;
  notes: string[];
  markets: TeamMarket[];
  margin?: number;
  total?: number;
  home: { abbrev: string; name: string; projected: number | null; restDays: number | null };
  away: { abbrev: string; name: string; projected: number | null; restDays: number | null };
}

export interface Game {
  id: string;
  sport: string;
  away: string;
  home: string;
  awayName?: string;
  homeName?: string;
  label: string;
  startTimeUtc: string;
  startTimeCt: string;
  status: string;
  week?: number;
  weekLabel?: string;
  featured?: boolean;
  neutral?: boolean;
  teamMarkets?: TeamBoard;
}

export interface LeaderGroup {
  sport: string;
  stat: string;
  statLabel: string;
  rankBy: "projection" | "probability";
  rows: Pick[];
}

export interface RecordBucket {
  wins: number;
  losses: number;
  pushes: number;
  voids: number;
  pending: number;
  hitRate: number | null;
  unitsRisked: number;
  unitsProfit: number | null;
  roi: number | null;
}

export interface BoardFile {
  meta: {
    product: string;
    tagline: string;
    modelVersion: string;
    slateDate: string;
    tomorrowDate?: string;
    rolled?: boolean;
    rollReason?: string;
    updatedAt: string;
    updatedAtCt: string;
    timezone: string;
    odds: {
      enabled: boolean;
      attempted: boolean;
      book: string;
      books?: string[];
      provider: string;
      offers: number;
      note?: string;
    };
    bookLines?: Record<string, Partial<Pick>>;
    sports: Record<string, { games: number; main?: number; longshot?: number; status: string; note?: string }>;
    warnings: string[];
    nfl?: { week: number | null; seasonYear: number | null; label: string; games: number };
    cfb?: { seasonYear: number | null; label: string; games: number };
    model?: { summary?: string };
  };
  games: Game[];
  picks: Pick[];
  catalog?: Pick[];
  leaders?: LeaderGroup[];
  tomorrow?: {
    slateDate: string;
    label: "early";
    note: string;
    games: Game[];
    picks: Pick[];
    catalog?: Pick[];
  };
}

export interface ReceiptsFile {
  updatedAtCt: string;
  staking: string;
  record: RecordBucket;
  bySport: Record<string, RecordBucket>;
  byTier: Record<string, RecordBucket>;
  byList?: {
    botTop10?: RecordBucket;
    koatTop10?: RecordBucket;
    topMilestones?: RecordBucket;
    topAltLines?: RecordBucket;
  };
  byDate?: Record<string, { props: RecordBucket; topAltLines: RecordBucket }>;
  picks: Pick[];
  milestonePicks?: Pick[];
  altLinePicks?: Pick[];
  koatPicks?: Pick[];
}

export interface Milestone extends Pick {
  kind: "milestone";
  rung: number;
  anytime?: boolean;
  l5Hits?: number | null;
  l5N?: number | null;
  l10Hits?: number | null;
  l10N?: number | null;
  seasonHits?: number | null;
  seasonN?: number | null;
  topRank: number | null;
}

export interface MilestonesFile {
  slateDate: string;
  updatedAt?: string;
  updatedAtCt?: string;
  method: string;
  ladders: Milestone[];
}

export interface NewsInjury {
  id: string;
  team: string;
  teamName: string;
  player: string;
  status: string;
  injury: string | null;
  updated: string | null;
  updatedCt: string | null;
}

export interface NewsHeadline {
  id: string;
  headline: string;
  blurb: string | null;
  source: string;
  url: string;
  published: string | null;
  timeCt: string | null;
}

export interface NewsSport {
  ok: boolean;
  stale: boolean;
  updatedAt: string | null;
  updatedAtCt: string | null;
  note: string | null;
  injuries: NewsInjury[];
  headlines: NewsHeadline[];
}

export interface NewsFile {
  updatedAt: string;
  updatedAtCt: string;
  source?: string;
  sports: Record<string, NewsSport>;
}

export interface KoatEntry {
  rank: number;
  id: string;
  note: string;
  pick: Pick;
}

export interface KoatFile {
  date: string | null;
  sports: Array<"NBA" | "NHL" | "NFL" | "CFB">;
  updatedAt: string | null;
  updatedAtCt?: string | null;
  picks: KoatEntry[];
}

export interface StatSide {
  team: string;
  opponent: string;
  value: number | null;
  rank: number | null;
  of: number | null;
  label: string | null;
}

export interface StatRow {
  playerId: string;
  player: string;
  team: string;
  position: string;
  minutes: number | null;
  season: number | null;
  l5: number | null;
  l10: number | null;
  l10Hits: number | null;
  l10N: number | null;
  line: number | null;
  direction: Direction | null;
  home: number | null;
  homeN: number | null;
  away: number | null;
  awayN: number | null;
}

export interface StatCategory {
  id: string;
  label: string;
  group: string;
  context: { sides: StatSide[]; note: string | null };
  players: StatRow[];
}

export interface GameStatBlock {
  sport: string;
  pace: { team: string; value: number | null }[];
  paceNote: string;
  splitNote: string;
  categories: StatCategory[];
}

export interface PlayerGame {
  date: string;
  opponent: string;
  home: boolean;
  minutes: number | null;
  prior: boolean;
  values: Record<string, number>;
}

export interface StatSummary {
  season: number | null;
  l5: number | null;
  l5Hits: number | null;
  l5N: number | null;
  l10: number | null;
  l10Hits: number | null;
  l10N: number | null;
  h2h: number | null;
  h2hHits: number | null;
  h2hN: number | null;
}

export interface PlayerRecord {
  sport: "NBA" | "NHL" | "NFL" | "CFB";
  playerId: string;
  player: string;
  position: string;
  team: string;
  opponent: string;
  gameId: string;
  headshot: string | null;
  minutes: number | null;
  lines: Record<string, number>;
  directions: Record<string, Direction>;
  summary: Record<string, StatSummary>;
  recent: PlayerGame[];
  h2h: PlayerGame[];
  slateDate?: string;
  samples?: Record<string, number[]>;
  h2hSamples?: Record<string, number[]>;
}

export interface PlayersFile {
  slateDate: string;
  games: Record<string, GameStatBlock>;
  players: Record<string, PlayerRecord>;
}

export interface SheetRequest {
  sport: "NBA" | "NHL" | "NFL" | "CFB";
  playerId: string;
  stat: string;
  line: number | null;
  direction: Direction | null;
  player: string;
  team: string;
  opponent: string;
  position?: string;
  projection?: number | null;
  std?: number | null;
  projectionKind?: "mean" | "probability";
  slateDate?: string;
  source?: Pick;
}

export interface BacktestFile {
  label: string;
  disclaimer: string;
  overall: {
    bets: number;
    wins: number;
    losses: number;
    pushes: number;
    hitRate: number | null;
    unitsProfit: number | null;
    roi: number | null;
  };
  bySport: Record<string, BacktestFile["overall"]>;
}

export interface StoryItem {
  id: string;
  kind: string;
  sport: string;
  slateDate: string;
  playerId: string;
  player: string;
  team: string;
  opponent?: string;
  gameId?: string;
  stat?: string;
  text: string;
  have?: number;
  need?: number;
  target?: number;
  source?: string;
}

export interface StoryFile {
  method: string;
  items: StoryItem[];
}

export interface NoteItem {
  id: string;
  text: string;
  facts: string[];
  pickId: string | null;
  playerId: string | null;
  gameId: string | null;
  sport: string | null;
  stat: string | null;
  storyId?: string;
  target?: string;
  slateDate?: string;
  visibility?: "public" | "private";
}

export interface NoteDay {
  slateDate: string;
  sport: string;
  sections: { id: string; title: string; notes: NoteItem[] }[];
}

export interface NotesFile {
  updatedAt?: string;
  updatedAtCt?: string;
  method?: string;
  days: NoteDay[];
}

export interface KoatNotesFile {
  updatedAt: string | null;
  notes: NoteItem[];
}
