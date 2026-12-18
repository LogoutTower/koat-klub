import { PropCard } from "./components";
import { DvpTable, SoftestList } from "./dvpView";
import type { DvpFile } from "./dvp";
import { GameView } from "./game";
import { TopFive } from "./leaders";
import type { Game, LeaderGroup, Milestone, NoteDay, Pick, PlayersFile } from "./types";

export function NflHub({
  games,
  picks,
  catalog,
  leaders,
  weekLabel,
  week,
  slateDate,
  openId,
  slipIds,
  gameId,
  onGame,
  onToggleOpen,
  onToggleSlip,
  onOpenPlayer,
  pinned,
  onPin,
  logs,
  logsState,
  propFilter,
  onPropFilter,
  milestones,
  dvp,
  notes,
  onInjury,
}: {
  games: Game[];
  picks: Pick[];
  catalog: Pick[];
  leaders: LeaderGroup[];
  weekLabel: string;
  week: number | null;
  slateDate: string;
  openId: string | null;
  slipIds: string[];
  gameId: string | null;
  onGame: (id: string | null) => void;
  onToggleOpen: (id: string) => void;
  onToggleSlip: (pick: Pick) => void;
  onOpenPlayer: (pick: Pick) => void;
  pinned: (id: string) => boolean;
  onPin?: (pick: Pick) => void;
  logs: PlayersFile | null;
  logsState: "idle" | "loading" | "ready" | "error";
  propFilter: string;
  onPropFilter: (id: string) => void;
  milestones: Milestone[];
  dvp: DvpFile | null;
  notes: NoteDay | null;
  onInjury: (id: string | null) => void;
}) {
  const ordered = [...games].sort((a, b) => Number(Boolean(b.featured)) - Number(Boolean(a.featured)) || a.startTimeUtc.localeCompare(b.startTimeUtc));
  const selected = ordered.find((game) => game.id === gameId) ?? null;
  const featured = ordered.find((game) => game.featured) ?? ordered[0];
  const top = [...picks].sort((a, b) => (b.edgeScore ?? 0) - (a.edgeScore ?? 0)).slice(0, 8);
  if (selected) {
    return (
      <GameView
        game={selected}
        props={catalog.filter((pick) => pick.gameId === selected.id)}
        openId={openId}
        slipIds={slipIds}
        onBack={() => onGame(null)}
        onToggleOpen={onToggleOpen}
        onToggleSlip={onToggleSlip}
        pinned={pinned}
        onPin={onPin}
        onOpenPlayer={onOpenPlayer}
        stats={logs?.games[selected.id]}
        statsLoading={logsState === "idle" || logsState === "loading"}
        statsError={logsState === "error"}
        onOpenStat={(row, stat) => {
          const pick = catalog.find((item) => item.playerId === row.playerId && item.stat === stat && item.gameId === selected.id);
          if (pick) onOpenPlayer(pick);
        }}
        propFilter={propFilter}
        onPropFilter={onPropFilter}
        milestones={milestones.filter((row) => row.gameId === selected.id)}
        dvp={dvp}
        onInjury={onInjury}
      />
    );
  }
  return (
    <section>
      <header className="week-head">
        <h2>{weekLabel || (week ? `Week ${week}` : "NFL week")}</h2>
        <p className="note">The full week stays up, including days without a game. Lines are Model Odds unless a book line was already pulled for a priority list.</p>
      </header>
      {featured && (
        <button type="button" className="featured" onClick={() => onGame(featured.id)}>
          <small>{featured.featured ? "Tonight" : "Next game"} · {featured.startTimeCt}</small>
          <strong>{featured.label}</strong>
        </button>
      )}
      <div className="scroller games" role="group" aria-label="NFL games">
        {ordered.map((game) => (
          <button key={game.id} type="button" className="chip" onClick={() => onGame(game.id)}>
            {game.label} · {game.startTimeCt}
          </button>
        ))}
      </div>
      {!ordered.length && <p className="note">No NFL games were published for this week.</p>}
      <h3 className="section-label">Top NFL plays</h3>
      <div className="list">
        {top.length === 0 && <p className="note">No NFL prop cleared the sample rule.</p>}
        {top.map((pick) => (
          <PropCard
            key={pick.id}
            pick={pick}
            open={openId === pick.id}
            inSlip={slipIds.includes(pick.id)}
            onToggleOpen={() => onToggleOpen(pick.id)}
            onToggleSlip={onToggleSlip}
            pinned={pinned(pick.id)}
            onPin={onPin ? () => onPin(pick) : undefined}
            onOpenPlayer={() => onOpenPlayer(pick)}
          />
        ))}
      </div>
      <h3 className="section-label">Top 5 by stat</h3>
      <TopFive groups={leaders} sports={["NFL"]} slipIds={slipIds} onOpen={onOpenPlayer} onSlip={onToggleSlip} />
      {featured && <DvpTable file={dvp} sport="NFL" home={featured.home} away={featured.away} />}
      <SoftestList file={dvp} date={slateDate} sport="NFL" title="Softest matchups this week" />
      <h3 className="section-label">NFL notes</h3>
      {!notes && <p className="note">No NFL notes cleared a rule for this week.</p>}
      {notes?.sections.map((section) => (
        <article key={section.id} className="note-block">
          <h4>{section.title}</h4>
          {section.notes.length === 0 && <p className="note">Nothing cleared this section.</p>}
          {section.notes.slice(0, 4).map((note) => (
            <p key={note.id}>{note.text}</p>
          ))}
        </article>
      ))}
    </section>
  );
}
