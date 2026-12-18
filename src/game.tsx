import { PropCard } from "./components";
import { DvpTable } from "./dvpView";
import type { DvpFile } from "./dvp";
import { GameStats } from "./gameStats";
import { groupPlayers, RungList } from "./milestones";
import { activePropFilter, PROP_FILTERS, propInFilter, visiblePropFilters } from "./playerMath";
import type { Game, GameStatBlock, Milestone, Pick, StatRow } from "./types";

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
  propFilter,
  onPropFilter,
  milestones,
  onInjury,
  dvp,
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
  propFilter: string;
  onPropFilter: (id: string) => void;
  milestones?: Milestone[];
  onInjury?: (id: string | null) => void;
  dvp?: DvpFile | null;
}) {
  const categoryIds = (stats?.categories ?? [])
    .filter((category) => category.players.length > 0)
    .map((category) => category.id);
  const gameRungs = (milestones ?? []).filter((row) => row.gameId === game.id);
  const chips = visiblePropFilters(game.sport, props.map((pick) => pick.stat), categoryIds);
  const active = propFilter === "milestones" && gameRungs.length ? "milestones" : activePropFilter(propFilter, chips);
  const activeChip = (PROP_FILTERS[game.sport] ?? []).find((chip) => chip.id === active);
  const ranked = [...props]
    .filter((pick) => propInFilter(pick.stat, active, game.sport))
    .sort((a, b) => b.edgeScore - a.edgeScore || b.prob - a.prob);
  const homeBest = ranked.find((pick) => pick.team === game.home);
  const awayBest = ranked.find((pick) => pick.team === game.away);
  const filterLabel = activeChip && active !== "all" ? activeChip.label : "";
  const markets = game.teamMarkets;
  return (
    <section>
      <button type="button" className="ghost back-edit" onClick={onBack}>All {game.sport} games</button>
      <header className="game-head">
        <h2>{game.neutral ? `${game.away} vs ${game.home}` : `${game.away} @ ${game.home}`}</h2>
        <p>{game.startTimeCt}</p>
      </header>
      <DvpTable file={dvp ?? null} sport={game.sport} home={game.home} away={game.away} />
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
      {chips.length > 0 && (
        <div className="prop-filters" role="group" aria-label="Prop filters">
          {gameRungs.length > 0 && (
            <button type="button" className="chip" aria-pressed={active === "milestones"} onClick={() => onPropFilter("milestones")}>
              Alt Lines
            </button>
          )}
          {chips.map((chip) => (
            <button
              key={chip.id}
              type="button"
              className="chip"
              aria-pressed={chip.id === active}
              onClick={() => onPropFilter(chip.id)}
            >
              {chip.label}
            </button>
          ))}
        </div>
      )}
      {active === "milestones" ? (
        <div className="game-ladders">
          <h3 className="section-label">Alt Lines</h3>
          <p className="note">Rungs close to each projection. The chance is the same model the props use.</p>
          {groupPlayers(gameRungs).map((group) => (
            <article key={group.playerId} className="ladder-card">
              <header>
                <button type="button" className="player-link" onClick={() => onOpenPlayer?.(group.rungs[0])}>{group.player}</button>
                <span>{group.team}</span>
              </header>
              <RungList rungs={group.rungs} slipIds={slipIds} onSlip={onToggleSlip} onInjury={onInjury ?? (() => undefined)} />
            </article>
          ))}
        </div>
      ) : (
      <>
      <GameStats
        sport={game.sport}
        block={stats}
        loading={Boolean(statsLoading)}
        error={Boolean(statsError)}
        onPlayer={(row, stat) => onOpenStat?.(row, stat)}
        filterId={active}
      />
      <h3 className="section-label">{filterLabel ? `Best on each team · ${filterLabel}` : "Best on each team"}</h3>
      <div className="list">
        {awayBest ? (
          <PropCard
            pick={awayBest}
            open={openId === awayBest.id}
            inSlip={slipIds.includes(awayBest.id)}
            onToggleOpen={() => onToggleOpen(awayBest.id)}
            onToggleSlip={onToggleSlip}
            pinned={pinned(awayBest.id)}
            onPin={onPin ? () => onPin(awayBest) : undefined}
            onOpenPlayer={onOpenPlayer ? () => onOpenPlayer(awayBest) : undefined}
            onInjury={onInjury}
          />
        ) : (
          <div className="empty"><strong>No {game.away}{filterLabel ? ` ${filterLabel}` : ""} prop</strong><p>Nobody on {game.away} cleared a {filterLabel || "model"} side.</p></div>
        )}
        {homeBest ? (
          <PropCard
            pick={homeBest}
            open={openId === homeBest.id}
            inSlip={slipIds.includes(homeBest.id)}
            onToggleOpen={() => onToggleOpen(homeBest.id)}
            onToggleSlip={onToggleSlip}
            pinned={pinned(homeBest.id)}
            onPin={onPin ? () => onPin(homeBest) : undefined}
            onOpenPlayer={onOpenPlayer ? () => onOpenPlayer(homeBest) : undefined}
            onInjury={onInjury}
          />
        ) : (
          <div className="empty"><strong>No {game.home}{filterLabel ? ` ${filterLabel}` : ""} prop</strong><p>Nobody on {game.home} cleared a {filterLabel || "model"} side.</p></div>
        )}
      </div>
      <h3 className="section-label">{filterLabel ? `Every ${filterLabel} prop, best edge first` : "Every prop, best edge first"}</h3>
      {ranked.length === 0 ? (
        <div className="empty">
          <strong>{filterLabel ? `No ${filterLabel} props` : "No player props"}</strong>
          <p>{filterLabel ? `Nothing in this game is a ${filterLabel} side.` : "The model did not have a side for anyone in this game."}</p>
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
              onToggleSlip={onToggleSlip}
              pinned={pinned(pick.id)}
              onPin={onPin ? () => onPin(pick) : undefined}
              onOpenPlayer={onOpenPlayer ? () => onOpenPlayer(pick) : undefined}
              onInjury={onInjury}
            />
          ))}
        </div>
      )}
      </>
      )}
    </section>
  );
}
