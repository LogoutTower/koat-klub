import { lookupCell, type DvpFile, type DvpCell } from "./dvp";

export function DvpTable({
  file,
  sport,
  home,
  away,
}: {
  file: DvpFile | null;
  sport: string;
  home: string;
  away: string;
}) {
  const byPosition = file?.sports?.[sport]?.statsByPosition;
  const positions = file?.sports?.[sport]?.positions ?? (sport === "NFL" || sport === "CFB" ? ["QB", "RB", "WR", "TE"] : sport === "NBA" ? ["G", "F", "C"] : ["F", "D"]);
  const stats = file?.sports?.[sport]?.stats ?? (sport === "NFL" || sport === "CFB" ? ["pass_yds", "rush_yds", "rec_yds"] : sport === "NBA" ? ["points", "rebounds", "assists", "threes"] : ["sog", "points"]);
  return (
    <article className="dvp">
      <h3>Defense vs position</h3>
      <p className="note">Rank 1 allows the most. A dash means fewer than 5 games, or fewer than 4 teams in the sample.</p>
      <div className="dvp-scroll">
        <table>
          <thead>
            <tr>
              <th>Team</th>
              {positions.flatMap((pos) => (byPosition?.[pos] ?? stats).map((stat) => <th key={`${pos}-${stat}`}>{pos} {shortStat(stat)}</th>))}
            </tr>
          </thead>
          <tbody>
            {[away, home].map((team) => (
              <tr key={team}>
                <th>{team}</th>
                {positions.flatMap((pos) =>
                  (byPosition?.[pos] ?? stats).map((stat) => {
                    const cell = lookupCell(file, sport, team, pos, stat);
                    return <td key={`${team}-${pos}-${stat}`}>{cellText(cell)}</td>;
                  }),
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  );
}

export function DvpBlurb({ file, sport, team, position, stat }: { file: DvpFile | null; sport: string; team: string; position?: string; stat: string }) {
  const cell = lookupCell(file, sport, team, position ?? "", stat);
  if (!cell) return <p className="note">Defense vs {position || "position"} {shortStat(stat)}: —</p>;
  return (
    <p className="note">
      {team} allows {cell.allowed} {shortStat(stat)} per game to {cell.position}s, {cell.diff > 0 ? "+" : ""}{cell.diff} vs the {cell.league} average, rank {cell.rank} ({cell.games} games).
    </p>
  );
}

export function SoftestList({ file, date, sport, title }: { file: DvpFile | null; date: string; sport: string; title?: string }) {
  const rows = (file?.softest?.[date] ?? []).filter((row) => row.sport === sport);
  return (
    <section className="softest">
      <h3 className="section-label">{title || "Softest matchups tonight"}</h3>
      {rows.length === 0 ? <p className="note">No defense cleared the sample rule for this slate.</p> : null}
      <ul>
        {rows.map((row) => (
          <li key={`${row.team}-${row.position}-${row.stat}`}>
            <b>{row.team}</b> vs {row.facing} · {row.position} {row.statLabel.toLowerCase()} {row.allowed} allowed, {row.diff > 0 ? "+" : ""}{row.diff} vs avg, rank {row.rank}
          </li>
        ))}
      </ul>
    </section>
  );
}

function cellText(cell: DvpCell | null): string {
  if (!cell || cell.rank == null || cell.allowed == null) return "—";
  return `${cell.allowed} · #${cell.rank}`;
}

function shortStat(stat: string): string {
  if (stat === "points") return "PTS";
  if (stat === "rebounds") return "REB";
  if (stat === "assists") return "AST";
  if (stat === "threes") return "3PM";
  if (stat === "sog") return "SOG";
  if (stat === "pass_yds") return "Pass";
  if (stat === "pass_tds") return "PTD";
  if (stat === "completions") return "Cmp";
  if (stat === "rush_yds") return "Rush";
  if (stat === "rec_yds") return "RecY";
  if (stat === "receptions") return "Rec";
  return stat;
}
