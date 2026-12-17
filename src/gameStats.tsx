import { useState } from "react";
import { hitText, showNum, digitsFor } from "./playerMath";
import type { GameStatBlock, StatCategory, StatRow } from "./types";

export function GameStats({
  sport,
  block,
  loading,
  error,
  onPlayer,
}: {
  sport: string;
  block: GameStatBlock | undefined;
  loading: boolean;
  error: boolean;
  onPlayer: (row: StatRow, stat: string) => void;
}) {
  const groups = groupCategories(block?.categories ?? []);
  const [groupId, setGroupId] = useState(groups[0]?.id ?? "");
  const selected = groups.find((group) => group.id === groupId) ?? groups[0];
  return (
    <section className="game-stats">
      <h3 className="section-label">Game stats</h3>
      {loading && <p className="note">Loading game logs…</p>}
      {error && <p className="note">Player logs could not be loaded.</p>}
      {!loading && !error && !block && <p className="note">Game stats were not published for this game.</p>}
      {block && (
        <>
          <p className="note">
            {block.pace.map((side) => `${side.team} ${side.value == null ? "—" : side.value.toFixed(1)}`).join(" · ")}
            {". "}
            {block.paceNote}
          </p>
          <p className="fine">{block.splitNote}</p>
          <div className="scroller" aria-label="Stat categories">
            {groups.map((group) => (
              <button
                key={group.id}
                type="button"
                className="chip"
                aria-pressed={group.id === selected?.id}
                onClick={() => setGroupId(group.id)}
              >
                {group.label}
              </button>
            ))}
          </div>
          {selected?.categories.map((category) => (
            <CategoryTable key={category.id} sport={sport} category={category} onPlayer={onPlayer} />
          ))}
        </>
      )}
    </section>
  );
}

function CategoryTable({
  sport,
  category,
  onPlayer,
}: {
  sport: string;
  category: StatCategory;
  onPlayer: (row: StatRow, stat: string) => void;
}) {
  const digits = digitsFor(sport, category.id);
  let team = "";
  return (
    <div className="stat-block">
      {category.group === "steals_blocks" && <h4>{category.label}</h4>}
      <p className="note">{contextText(category)}</p>
      {category.players.length === 0 ? (
        <p className="note">No published logs for this stat.</p>
      ) : (
        <div className="stat-scroll">
          <div className="stat-table" role="table">
            <div className="stat-row head" role="row">
              <span>Player</span>
              <span>{sport === "NHL" ? "TOI" : "MIN"}</span>
              <span>Season</span>
              <span>L5</span>
              <span>L10</span>
              <span>L10 hit</span>
              <span>Home</span>
              <span>Away</span>
            </div>
            {category.players.map((row) => {
              const showTeam = row.team !== team;
              team = row.team;
              return (
                <div key={row.playerId}>
                  {showTeam && <div className="stat-team">{row.team}</div>}
                  <div className="stat-row" role="row">
                    <button type="button" className="player-link" onClick={() => onPlayer(row, category.id)}>
                      {row.player}
                    </button>
                    <span>{showNum(row.minutes, 1)}</span>
                    <span>{showNum(row.season, digits)}</span>
                    <span>{showNum(row.l5, digits)}</span>
                    <span>{showNum(row.l10, digits)}</span>
                    <span>{hitText(row.l10Hits, row.l10N)}</span>
                    <span>{showNum(row.home, digits)}</span>
                    <span>{showNum(row.away, digits)}</span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

function contextText(category: StatCategory): string {
  const sides = category.context.sides;
  if (sides.every((side) => side.value == null)) return category.context.note ?? "—";
  const line = sides
    .map((side) => {
      if (side.value == null || !side.label) return `${side.team} —`;
      const rank = side.rank && side.of ? ` (${ordinal(side.rank)} of ${side.of})` : "";
      return `${side.team} faces ${side.opponent} ${side.value} ${side.label}${rank}`;
    })
    .join(" · ");
  return category.context.note ? `${line}. ${category.context.note}` : line;
}

function groupCategories(categories: StatCategory[]) {
  const groups: { id: string; label: string; categories: StatCategory[] }[] = [];
  for (const category of categories) {
    const id = category.group === "steals_blocks" ? "steals_blocks" : category.id;
    const label = category.group === "steals_blocks" ? "Steals / Blocks" : category.label;
    const current = groups[groups.length - 1];
    if (current && current.id === id) current.categories.push(category);
    else groups.push({ id, label, categories: [category] });
  }
  return groups;
}

function ordinal(rank: number): string {
  const mod = rank % 100;
  const suffix = mod >= 11 && mod <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[rank % 10] ?? "th";
  return `${rank}${suffix}`;
}
