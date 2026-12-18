import { PropCard } from "./components";
import { DvpTable, SoftestList } from "./dvpView";
import type { DvpFile } from "./dvp";
import { GameView } from "./game";
import { TopFive } from "./leaders";
import type { Game, LeaderGroup, Milestone, NoteDay, Pick, PlayersFile } from "./types";

function isAlabama(game: Game): boolean {
  return game.home === "ALA" || game.away === "ALA" || /alabama/i.test(`${game.homeName ?? ""} ${game.awayName ?? ""}`);
}

export function CfbHub({
  games,
  picks,
  catalog,
  leaders,
  windowLabel,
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
  windowLabel: string;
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
  const ordered = [...games].sort((a, b) => {
    const featured = Number(Boolean(b.featured)) - Number(Boolean(a.featured));
    if (featured) return featured;
    const alabama = Number(isAlabama(b)) - Number(isAlabama(a));
    if (alabama) return alabama;
    return a.startTimeUtc.localeCompare(b.startTimeUtc);
  });
  const selected = ordered.find((game) => game.id === gameId) ?? null;
  const today = ordered.filter((game) => game.featured);
  const todayIds = new Set(today.map((game) => game.id));
  const top = [...picks]
    .sort((a, b) => Number(todayIds.has(b.gameId)) - Number(todayIds.has(a.gameId)) || (b.edgeScore ?? 0) - (a.edgeScore ?? 0))
    .slice(0, 8);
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
        <h2>{windowLabel || "CFP / Bowls"}</h2>
        <p className="note">Today's games are first, including Alabama. The rest of the bowl window stays browsable. Lines are Model Odds unless a book line was already pulled for a priority list.</p>
      </header>
      {today.map((game) => (
        <button key={game.id} type="button" className="featured" onClick={() => onGame(game.id)}>
          <small>{isAlabama(game) ? "Featured" : "Today"} · {game.startTimeCt}{game.neutral ? " · Neutral" : ""}</small>
          <strong>
            {game.awayName && game.homeName
              ? game.neutral
                ? `${game.awayName} vs ${game.homeName}`
                : `${game.awayName} at ${game.homeName}`
              : game.label}
          </strong>
        </button>
      ))}
      <div className="scroller games" role="group" aria-label="CFB games">
        {ordered.map((game) => (
          <button key={game.id} type="button" className="chip" onClick={() => onGame(game.id)}>
            {game.label} · {game.startTimeCt}
          </button>
        ))}
      </div>
      {!ordered.length && <p className="note">No college football games were published for this window.</p>}
      <h3 className="section-label">Top CFB plays</h3>
      <div className="list">
        {top.length === 0 && <p className="note">No CFB prop cleared the sample rule.</p>}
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
      <TopFive groups={leaders} sports={["CFB"]} slipIds={slipIds} onOpen={onOpenPlayer} onSlip={onToggleSlip} />
      {ordered[0] && <DvpTable file={dvp} sport="CFB" home={ordered[0].home} away={ordered[0].away} />}
      <SoftestList file={dvp} date={slateDate} sport="CFB" title="Softest CFB matchups" />
      <h3 className="section-label">CFB notes</h3>
      {!notes && <p className="note">No CFB notes cleared a rule for this window.</p>}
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
