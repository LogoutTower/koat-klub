export type HitMark = "hit" | "miss" | "push" | "plain";

const ALIASES: Record<string, string[]> = {
  points: ["points", "pts", "point"],
  rebounds: ["rebounds", "reb", "rebs", "boards"],
  assists: ["assists", "ast", "assist"],
  threes: ["threes", "3pm", "3pt", "three"],
  goals: ["goals", "goal"],
  sog: ["sog", "shots", "shot"],
  double_double: ["dd", "double-double", "double double"],
  saves: ["saves", "save"],
  pra: ["pra"],
  pr: ["pr", "points rebounds"],
  pa: ["pa", "points assists"],
  ra: ["ra", "rebounds assists"],
  steals: ["steals", "stl", "steal"],
  blocks: ["blocks", "blk", "block"],
};

export interface Searchable {
  player: string;
  team: string;
  opponent: string;
  teamName?: string;
  opponentName?: string;
  stat: string;
  statLabel: string;
  sport: string;
  lineDisplay?: string;
}

export function statValue(values: Record<string, number> | undefined, stat: string): number | null {
  if (!values) return null;
  if (stat === "anytime_td" || stat === "two_td") {
    if ("td_total" in values) return values.td_total;
    if ("rush_tds" in values || "rec_tds" in values) return (values.rush_tds ?? 0) + (values.rec_tds ?? 0);
    return null;
  }
  if (stat === "pra" || stat === "pr" || stat === "pa" || stat === "ra") {
    const parts = stat === "pr" ? ["points", "rebounds"] : stat === "pa" ? ["points", "assists"] : stat === "ra" ? ["rebounds", "assists"] : ["points", "rebounds", "assists"];
    if (parts.some((key) => !(key in values))) return null;
    return parts.reduce((sum, key) => sum + values[key], 0);
  }
  if (!(stat in values)) return null;
  return values[stat];
}

export function hitMark(value: number, line: number | null | undefined, direction: string | null | undefined): HitMark {
  if (line == null || (direction !== "OVER" && direction !== "UNDER")) return "plain";
  if (value === line) return "push";
  const won = direction === "OVER" ? value > line : value < line;
  return won ? "hit" : "miss";
}

export function showNum(value: number | null | undefined, digits = 1): string {
  if (value == null || Number.isNaN(value)) return "—";
  return value.toFixed(digits);
}

export function digitsFor(sport: string, stat: string): number {
  if (sport === "NHL" && (stat === "points" || stat === "goals" || stat === "assists")) return 2;
  return 1;
}

export function hitText(hits: number | null | undefined, games: number | null | undefined): string {
  if (hits == null || games == null) return "—";
  return `${hits}/${games}`;
}

export interface PropFilter {
  id: string;
  label: string;
  stats: string[];
}

export const PROP_FILTERS: Record<string, PropFilter[]> = {
  NBA: [
    { id: "all", label: "All", stats: [] },
    { id: "points", label: "Points", stats: ["points"] },
    { id: "rebounds", label: "Rebounds", stats: ["rebounds"] },
    { id: "assists", label: "Assists", stats: ["assists"] },
    { id: "threes", label: "3PM", stats: ["threes"] },
    { id: "pra", label: "PRA", stats: ["pra"] },
    { id: "pr", label: "PR", stats: ["pr"] },
    { id: "pa", label: "PA", stats: ["pa"] },
    { id: "ra", label: "RA", stats: ["ra"] },
    { id: "steals_blocks", label: "Stl/Blk", stats: ["steals", "blocks"] },
  ],
  NHL: [
    { id: "all", label: "All", stats: [] },
    { id: "sog", label: "Shots", stats: ["sog"] },
    { id: "points", label: "Points", stats: ["points"] },
    { id: "goals", label: "Goals", stats: ["goals"] },
    { id: "assists", label: "Assists", stats: ["assists"] },
    { id: "saves", label: "Saves", stats: ["saves"] },
  ],
  CFB: [
    { id: "all", label: "All", stats: [] },
    { id: "pass_yds", label: "Pass Yds", stats: ["pass_yds"] },
    { id: "rush_yds", label: "Rush", stats: ["rush_yds"] },
    { id: "rec_yds", label: "Rec Yds", stats: ["rec_yds"] },
    { id: "receptions", label: "Rec", stats: ["receptions"] },
    { id: "completions", label: "Comp", stats: ["completions"] },
    { id: "pass_tds", label: "Pass TD", stats: ["pass_tds"] },
    { id: "anytime_td", label: "Anytime TD", stats: ["anytime_td", "two_td"] },
  ],
  NFL: [
    { id: "all", label: "All", stats: [] },
    { id: "pass_yds", label: "Pass Yds", stats: ["pass_yds"] },
    { id: "rush_yds", label: "Rush", stats: ["rush_yds"] },
    { id: "rec_yds", label: "Rec Yds", stats: ["rec_yds"] },
    { id: "receptions", label: "Rec", stats: ["receptions"] },
    { id: "completions", label: "Comp", stats: ["completions"] },
    { id: "pass_tds", label: "Pass TD", stats: ["pass_tds"] },
    { id: "anytime_td", label: "Anytime TD", stats: ["anytime_td", "two_td"] },
  ],
};

export function visiblePropFilters(sport: string, propStats: string[], categoryIds: string[]): PropFilter[] {
  const chips = PROP_FILTERS[sport] ?? [];
  const present = new Set([...propStats, ...categoryIds]);
  const specific = chips.filter((chip) => chip.id !== "all" && chip.stats.some((stat) => present.has(stat)));
  if (!specific.length) return [];
  return [chips[0], ...specific];
}

export function activePropFilter(remembered: string, visible: PropFilter[]): string {
  if (visible.some((chip) => chip.id === remembered)) return remembered;
  return "all";
}

export function propInFilter(stat: string, filterId: string, sport: string): boolean {
  if (!filterId || filterId === "all") return true;
  const chip = (PROP_FILTERS[sport] ?? []).find((item) => item.id === filterId);
  return Boolean(chip && chip.stats.includes(stat));
}

export function filterProps<T extends Searchable>(rows: T[], query: string): T[] {
  const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!tokens.length) return [];
  return rows.filter((row) => tokens.every((token) => matches(row, token)));
}

function matches(row: Searchable, token: string): boolean {
  const blob = [row.player, row.team, row.opponent, row.teamName, row.opponentName, row.statLabel, row.stat, row.sport, row.lineDisplay]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
  if (blob.includes(token)) return true;
  const aliases = ALIASES[row.stat] ?? [];
  return aliases.some((alias) => alias === token || (token.length >= 3 && alias.startsWith(token)));
}
