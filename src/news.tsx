import { useMemo, useState } from "react";
import type { Game, NewsFile, NewsInjury } from "./types";

export function NewsView({
  file,
  games,
  focusId,
}: {
  file: NewsFile | null;
  games: Game[];
  focusId: string | null;
}) {
  const [sport, setSport] = useState<"NBA" | "NHL" | "NFL" | "CFB">("NBA");
  const [tonight, setTonight] = useState(true);
  const block = file?.sports[sport];
  const playing = useMemo(() => new Set(games.filter((game) => game.sport === sport).flatMap((game) => [game.home, game.away])), [games, sport]);
  const injuries = (block?.injuries ?? []).filter((item) => !tonight || playing.has(item.team));
  const groups = groupTeams(injuries);
  return (
    <section>
      <div className="scroller" role="group" aria-label="News sport">
        {(["NBA", "NHL", "NFL", "CFB"] as const).map((name) => (
          <button key={name} type="button" className="chip" aria-pressed={sport === name} onClick={() => setSport(name)}>
            {name}
          </button>
        ))}
        <button type="button" className="chip" aria-pressed={tonight} onClick={() => setTonight((on) => !on)}>
          {tonight ? "Tonight's games" : "Full league"}
        </button>
      </div>
      {!file && <p className="note">News was not published.</p>}
      {block?.note && <p className="note">{block.note}</p>}
      {block?.updatedAtCt && <p className="fine">Updated {block.updatedAtCt}{block.stale ? " · last good report" : ""}</p>}
      <h3 className="section-label">Injuries</h3>
      {groups.length === 0 && <p className="note">{tonight ? "No listed injuries for tonight's teams." : "No injuries were in this report."}</p>}
      {groups.map((group) => (
        <article key={group.team} className="news-team">
          <h4>{group.teamName}</h4>
          <ul>
            {group.rows.map((item) => (
              <li key={item.id} id={item.id} className={item.id === focusId ? "news-focus" : undefined}>
                <span className={`injury-badge status-${item.status.toLowerCase().replace(/[^a-z]+/g, "-")}`}>{item.status}</span>
                <div>
                  <strong>{item.player}</strong>
                  <p>{item.injury ?? "Injury not named in the feed"}{item.updatedCt ? ` · ${item.updatedCt}` : ""}</p>
                </div>
              </li>
            ))}
          </ul>
        </article>
      ))}
      <h3 className="section-label">Headlines</h3>
      {(block?.headlines ?? []).length === 0 && <p className="note">No headlines were in this report.</p>}
      <ul className="headlines">
        {(block?.headlines ?? []).map((item) => (
          <li key={item.id}>
            <a href={item.url} target="_blank" rel="noreferrer">
              <strong>{item.headline}</strong>
              {item.blurb && <p>{item.blurb}</p>}
              <span>{item.source}{item.timeCt ? ` · ${item.timeCt}` : ""}</span>
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}

function groupTeams(rows: NewsInjury[]) {
  const groups: { team: string; teamName: string; rows: NewsInjury[] }[] = [];
  for (const row of rows) {
    const last = groups[groups.length - 1];
    if (last && last.team === row.team && last.teamName === row.teamName) last.rows.push(row);
    else groups.push({ team: row.team, teamName: row.teamName, rows: [row] });
  }
  return groups;
}
