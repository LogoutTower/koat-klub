export interface DvpCell {
  allowed: number | null;
  games: number;
  diff: number;
  rank: number | null;
  league: number | null;
  position?: string;
}

export interface DvpSoft {
  gameId: string;
  sport: string;
  team: string;
  facing: string;
  position: string;
  stat: string;
  statLabel: string;
  allowed: number;
  league: number;
  diff: number;
  rank: number;
  games: number;
}

export interface DvpFile {
  minGames: number;
  method: string;
  sports: Record<string, { positions: string[]; stats: string[]; statsByPosition?: Record<string, string[]>; teams: Record<string, Record<string, Record<string, DvpCell>>> }>;
  softest: Record<string, DvpSoft[]>;
}

export function lookupCell(file: DvpFile | null, sport: string, team: string, position: string, stat: string): (DvpCell & { position: string }) | null {
  const bucket = bucketFor(sport, position);
  if (!bucket || !file) return null;
  const cell = file.sports?.[sport]?.teams?.[team]?.[bucket]?.[stat];
  if (!cell || cell.allowed == null || cell.rank == null) return null;
  return { ...cell, position: bucket };
}

function bucketFor(sport: string, position: string): string | null {
  const token = (position || "").split(/[-/]/)[0].toUpperCase();
  if (sport === "NFL" || sport === "CFB") return ["QB", "RB", "WR", "TE"].includes(token) ? token : null;
  if (sport === "NBA") {
    if (token === "G" || token === "PG" || token === "SG") return "G";
    if (token === "F" || token === "SF" || token === "PF") return "F";
    if (token === "C") return "C";
    return null;
  }
  if (token === "D" || token === "LD" || token === "RD") return "D";
  if (token === "G" || token === "GK") return null;
  if (token === "F" || token === "C" || token === "L" || token === "R" || token === "LW" || token === "RW" || token === "W") return "F";
  return null;
}
