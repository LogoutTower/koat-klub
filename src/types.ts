export type Direction = "OVER" | "UNDER";
export type Tier = "main" | "longshot" | "read";
export type Grade = "PENDING" | "WIN" | "LOSS" | "PUSH" | "VOID";

export interface Pick {
  id: string;
  sport: "NBA" | "NHL";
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
  lineSource: "model" | "fanduel";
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
  edgeScore: number;
  l5: string;
  l10: string;
  h2hGames?: number;
  h2hHits?: number;
  h2hAvg?: number | null;
  h2hOpponent?: string;
  h2hDisplay?: string | null;
  botRank?: number;
  whyTop5?: string[];
  koatRank?: number;
  seasonAvg: number;
  l5Avg: number;
  l10Avg: number;
  sampleGames: number;
  rationale: string[];
  tags: string[];
  headshot: string | null;
  units: number;
  roiBasis: string;
  status?: Grade;
  actual?: number | null;
  profit?: number | null;
  note?: string | null;
  assumedPrice?: number | null;
}

export interface BookQuote {
  book: string;
  label: string;
  line: number | null;
  lineDisplay: string | null;
  price: number;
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
  teamMarkets?: TeamBoard;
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
    sports: Record<string, { games: number; main?: number; longshot?: number; status: string; note?: string }>;
    warnings: string[];
    model?: { summary?: string };
  };
  games: Game[];
  picks: Pick[];
  catalog?: Pick[];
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
  };
  picks: Pick[];
  koatPicks?: Pick[];
}

export interface KoatEntry {
  rank: number;
  id: string;
  note: string;
  pick: Pick;
}

export interface KoatFile {
  date: string | null;
  sports: Array<"NBA" | "NHL">;
  updatedAt: string | null;
  updatedAtCt?: string | null;
  picks: KoatEntry[];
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
