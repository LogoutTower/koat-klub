import { pct } from "./format";
import { InjuryBadge } from "./injury";
import type { Game, Milestone, MilestonesFile } from "./types";

export function MilestonesView({
  file,
  games,
  sport,
  gameId,
  slipIds,
  onSport,
  onGame,
  onSlip,
  onOpen,
  onInjury,
}: {
  file: MilestonesFile | null;
  games: Game[];
  sport: "NBA" | "NHL" | "NFL" | "CFB";
  gameId: string | null;
  slipIds: string[];
  onSport: (sport: "NBA" | "NHL" | "NFL" | "CFB") => void;
  onGame: (id: string | null) => void;
  onSlip: (rung: Milestone) => void;
  onOpen: (rung: Milestone) => void;
  onInjury: (id: string | null) => void;
}) {
  const ladders = (file?.ladders ?? []).filter((row) => row.sport === sport);
  const top = ladders.filter((row) => row.topRank).sort((a, b) => (a.topRank ?? 99) - (b.topRank ?? 99));
  const sportGames = games.filter((game) => game.sport === sport);
  const gameRows = gameId ? ladders.filter((row) => row.gameId === gameId) : [];
  return (
    <section>
      <div className="scroller" role="group" aria-label="Alt line sport">
        {(["NBA", "NHL", "NFL", "CFB"] as const).map((name) => (
          <button key={name} type="button" className="chip" aria-pressed={sport === name} onClick={() => onSport(name)}>
            {name}
          </button>
        ))}
      </div>
      <p className="note">{file?.method ?? "Alt lines were not published."}</p>
      <h3 className="section-label">Top Alt Lines · {sport}</h3>
      {top.length === 0 ? (
        <div className="empty">
          <strong>No top rungs</strong>
          <p>Nothing cleared the hit-chance and last-10 bar. The list is not filled out.</p>
        </div>
      ) : (
        <div className="list">
          {top.map((rung) => (
            <MilestoneCard key={rung.id} rung={rung} rank={rung.topRank ?? undefined} inSlip={slipIds.includes(rung.id)} onSlip={() => onSlip(rung)} onOpen={() => onOpen(rung)} onInjury={onInjury} />
          ))}
        </div>
      )}
      <h3 className="section-label">Ladders</h3>
      <div className="scroller games" role="group" aria-label="Milestone games">
        <button type="button" className="chip" aria-pressed={!gameId} onClick={() => onGame(null)}>All games</button>
        {sportGames.map((game) => (
          <button key={game.id} type="button" className="chip" aria-pressed={gameId === game.id} onClick={() => onGame(game.id)}>
            {game.label}
          </button>
        ))}
      </div>
      {!gameId && <p className="note">Pick a game to see every rung near those projections.</p>}
      {gameId && gameRows.length === 0 && (
        <div className="empty">
          <strong>No ladders</strong>
          <p>Nobody in this game had a rung close to the projection.</p>
        </div>
      )}
      {groupPlayers(gameRows).map((group) => (
        <article key={group.playerId} className="ladder-card">
          <header>
            <button type="button" className="player-link" onClick={() => onOpen(group.rungs[0])}>{group.player}</button>
            <span>{group.team}</span>
          </header>
          <RungList rungs={group.rungs} slipIds={slipIds} onSlip={onSlip} onInjury={onInjury} />
        </article>
      ))}
    </section>
  );
}

export function RungList({
  rungs,
  slipIds,
  onSlip,
  onInjury,
}: {
  rungs: Milestone[];
  slipIds: string[];
  onSlip: (rung: Milestone) => void;
  onInjury: (id: string | null) => void;
}) {
  if (!rungs.length) return null;
  return (
    <section className="chart-block">
      <h3>Milestone ladder</h3>
    <ul className="rungs">
      {rungs.map((rung) => (
        <li key={rung.id}>
          <span className="rung-name">{rungTitle(rung)}</span>
          <span className="rung-track" aria-hidden="true">
            <span style={{ width: `${Math.max(4, Math.round(rung.prob * 100))}%` }} />
          </span>
          <span className="rung-prob">Bot {pct(rung.prob)}</span>
          <span className="rung-meta">L10 {rung.l10} · L5 {rung.l5}</span>
          <span className="rung-meta">{rung.h2hDisplay ?? "H2H —"} · Season {rate(rung.seasonHits, rung.seasonN)}</span>
          <span className="rung-odds">{rung.oddsDisplay}</span>
          {rung.injury && <InjuryBadge injury={rung.injury} onOpen={onInjury} />}
          <button type="button" className={`slip-btn${slipIds.includes(rung.id) ? " on" : ""}`} aria-pressed={slipIds.includes(rung.id)} onClick={() => onSlip(rung)}>
            {slipIds.includes(rung.id) ? "In slip" : "+ Slip"}
          </button>
        </li>
      ))}
    </ul>
    </section>
  );
}

export function MilestoneCard({
  rung,
  rank,
  inSlip,
  onSlip,
  onOpen,
  onInjury,
}: {
  rung: Milestone;
  rank?: number;
  inSlip: boolean;
  onSlip: () => void;
  onOpen: () => void;
  onInjury: (id: string | null) => void;
}) {
  return (
    <article className="card milestone-card tappable" onClick={onOpen}>
      <div className="card-top">
        <div className="who">
          <button type="button" className="player-link" onClick={(event) => { event.stopPropagation(); onOpen(); }}>
            {rung.player}
          </button>
          <p>{rung.matchup}</p>
        </div>
        {rank ? <span className="rank">#{rank}</span> : null}
        <span className="side OVER">{rungTitle(rung)}</span>
      </div>
      <div className="metrics">
        <div className="metric">
          <b>{pct(rung.prob)}</b>
          <span>Bot %</span>
        </div>
        <div className="metric">
          <b>{rung.playUpToDisplay}</b>
          <span>Model Odds</span>
        </div>
        <div className="metric">
          <b>{rung.projectionDisplay}</b>
          <span>Projection</span>
        </div>
      </div>
      <div className="pills">
        <span className="pill">L5 {rung.l5}</span>
        <span className="pill">L10 {rung.l10}</span>
        <span className="pill">{rung.h2hDisplay ?? "H2H —"}</span>
        <span className="pill">Season {rate(rung.seasonHits, rung.seasonN)}</span>
        <span className="pill model">Model Odds</span>
        {rung.injury && <InjuryBadge injury={rung.injury} onOpen={onInjury} />}
      </div>
      <div className="card-actions">
        <button type="button" className={`slip-btn${inSlip ? " on" : ""}`} aria-pressed={inSlip} onClick={(event) => { event.stopPropagation(); onSlip(); }}>
          {inSlip ? "In slip" : "+ Slip"}
        </button>
      </div>
    </article>
  );
}

export function groupPlayers(rows: Milestone[]) {
  const groups: { playerId: string; player: string; team: string; rungs: Milestone[] }[] = [];
  for (const row of rows) {
    const last = groups[groups.length - 1];
    if (last && last.playerId === row.playerId) last.rungs.push(row);
    else groups.push({ playerId: row.playerId, player: row.player, team: row.team, rungs: [row] });
  }
  return groups;
}

export function rungTitle(rung: Milestone): string {
  if (rung.anytime) return "Anytime goal";
  return `${rung.lineDisplay} ${rung.statLabel}`;
}

function rate(hits: number | null | undefined, games: number | null | undefined): string {
  if (hits == null || games == null) return "—";
  return `${hits}/${games}`;
}
