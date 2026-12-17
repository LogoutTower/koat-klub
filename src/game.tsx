import { PropCard } from "./components";
import { GameStats } from "./gameStats";
import type { Game, GameStatBlock, Pick, StatRow } from "./types";

export function GameView({
  game,
  props,
  openId,
  slipIds,
  onBack,
  onToggleOpen,
  onToggleSlip,
  pinned,
  onPin,
  onOpenPlayer,
  stats,
  statsLoading,
  statsError,
  onOpenStat,
}: {
  game: Game;
  props: Pick[];
  openId: string | null;
  slipIds: string[];
  onBack: () => void;
  onToggleOpen: (id: string) => void;
  onToggleSlip: (pick: Pick) => void;
  pinned: (id: string) => boolean;
  onPin?: (pick: Pick) => void;
  onOpenPlayer?: (pick: Pick) => void;
  stats?: GameStatBlock;
  statsLoading?: boolean;
  statsError?: boolean;
  onOpenStat?: (row: StatRow, stat: string) => void;
}) {
  const ranked = [...props].sort((a, b) => b.edgeScore - a.edgeScore || b.prob - a.prob);
  const homeBest = ranked.find((pick) => pick.team === game.home);
  const awayBest = ranked.find((pick) => pick.team === game.away);
  const markets = game.teamMarkets;
  return (
    <section>
      <button type="button" className="ghost back-edit" onClick={onBack}>All {game.sport} games</button>
      <header className="game-head">
        <h2>{game.away} @ {game.home}</h2>
        <p>{game.startTimeCt}</p>
      </header>
      <article className="team-card">
        <h3>Team lines · Model Odds</h3>
        {!markets && <p className="note">Team scoring was not in this file, so there is no moneyline, spread, or total.</p>}
        {markets && !markets.available && <p className="note">{markets.note}</p>}
        {markets?.available && (
          <>
            <p className="note">{markets.note}</p>
            {(["moneyline", "spread", "total", "puckline"] as const).map((kind) => {
              const rows = markets.markets.filter((market) => market.kind === kind);
              if (!rows.length) return null;
              return (
                <div key={kind} className="market-block">
                  <span>{rows[0].label}</span>
                  {rows.map((market) => (
                    <p key={`${market.side}-${market.team}`}>
                      <b>{market.team ? `${market.team} ` : market.side === "over" ? "Over " : market.side === "under" ? "Under " : ""}{market.lineDisplay ?? ""}</b>
                      <span>{market.oddsDisplay}</span>
                    </p>
                  ))}
                </div>
              );
            })}
            {markets.notes.length > 0 && <p className="fine">{markets.notes.join(" ")}</p>}
            <p className="fine">{markets.method}</p>
          </>
        )}
      </article>
      <GameStats
        sport={game.sport}
        block={stats}
        loading={Boolean(statsLoading)}
        error={Boolean(statsError)}
        onPlayer={(row, stat) => onOpenStat?.(row, stat)}
      />
      <h3 className="section-label">Best on each team</h3>
      <div className="list">
        {awayBest ? (
          <PropCard
            pick={awayBest}
            open={openId === awayBest.id}
            inSlip={slipIds.includes(awayBest.id)}
            onToggleOpen={() => onToggleOpen(awayBest.id)}
            onToggleSlip={() => onToggleSlip(awayBest)}
            pinned={pinned(awayBest.id)}
            onPin={onPin ? () => onPin(awayBest) : undefined}
            onOpenPlayer={onOpenPlayer ? () => onOpenPlayer(awayBest) : undefined}
          />
        ) : (
          <div className="empty"><strong>No {game.away} prop</strong><p>Nobody on {game.away} cleared a model side.</p></div>
        )}
        {homeBest ? (
          <PropCard
            pick={homeBest}
            open={openId === homeBest.id}
            inSlip={slipIds.includes(homeBest.id)}
            onToggleOpen={() => onToggleOpen(homeBest.id)}
            onToggleSlip={() => onToggleSlip(homeBest)}
            pinned={pinned(homeBest.id)}
            onPin={onPin ? () => onPin(homeBest) : undefined}
            onOpenPlayer={onOpenPlayer ? () => onOpenPlayer(homeBest) : undefined}
          />
        ) : (
          <div className="empty"><strong>No {game.home} prop</strong><p>Nobody on {game.home} cleared a model side.</p></div>
        )}
      </div>
      <h3 className="section-label">Every prop, best edge first</h3>
      {ranked.length === 0 ? (
        <div className="empty">
          <strong>No player props</strong>
          <p>The model did not have a side for anyone in this game.</p>
        </div>
      ) : (
        <div className="list">
          {ranked.map((pick) => (
            <PropCard
              key={pick.id}
              pick={pick}
              open={openId === pick.id}
              inSlip={slipIds.includes(pick.id)}
              onToggleOpen={() => onToggleOpen(pick.id)}
              onToggleSlip={() => onToggleSlip(pick)}
              pinned={pinned(pick.id)}
              onPin={onPin ? () => onPin(pick) : undefined}
              onOpenPlayer={onOpenPlayer ? () => onOpenPlayer(pick) : undefined}
            />
          ))}
        </div>
      )}
    </section>
  );
}
