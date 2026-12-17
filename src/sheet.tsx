import { useState } from "react";
import { Bars } from "./charts";
import { digitsFor, hitMark, hitText, showNum, statValue } from "./playerMath";
import type { PlayerGame, PlayerRecord, SheetRequest } from "./types";

const LABELS: Record<string, string> = {
  points: "Points",
  rebounds: "Rebounds",
  assists: "Assists",
  threes: "3PM",
  pra: "PRA",
  steals: "Steals",
  blocks: "Blocks",
  goals: "Goals",
  sog: "Shots",
  saves: "Saves",
};

export function PlayerSheet({
  request,
  record,
  loading,
  error,
  onClose,
}: {
  request: SheetRequest;
  record: PlayerRecord | undefined;
  loading: boolean;
  error: boolean;
  onClose: () => void;
}) {
  const stats = record ? Object.keys(record.summary) : [request.stat];
  const initial = stats.includes(request.stat) ? request.stat : stats[0];
  const [stat, setStat] = useState(initial);
  const active = stats.includes(stat) ? stat : initial;
  const usingCard = active === request.stat && request.line != null && request.direction != null;
  const line = usingCard ? request.line : record?.lines[active] ?? null;
  const direction = usingCard ? request.direction : record?.directions[active] ?? null;
  const summary = record?.summary[active];
  const digits = digitsFor(request.sport, active);
  const recent = chartRows(record?.recent ?? [], active, line, direction);
  const last5 = chartRows((record?.recent ?? []).slice(-5), active, line, direction);
  const h2h = chartRows(record?.h2h ?? [], active, line, direction);
  return (
    <>
      <button type="button" className="sheet-scrim" aria-label="Close player" onClick={onClose} />
      <section className="sheet" role="dialog" aria-modal="true" aria-label={`${request.player} game log`}>
        <div className="sheet-top">
          <div>
            <h2>{request.player}</h2>
            <p>
              {request.team}
              {request.position ? ` · ${request.position}` : ""}
              {request.opponent ? ` vs ${request.opponent}` : ""}
              {record?.minutes != null ? ` · ${request.sport === "NHL" ? "TOI" : "MIN"} ${showNum(record.minutes, 1)}` : ""}
            </p>
          </div>
          <button type="button" className="icon-x" aria-label="Close" onClick={onClose}>×</button>
        </div>
        <div className="scroller" aria-label="Player stats">
          {stats.map((item) => (
            <button key={item} type="button" className="chip" aria-pressed={item === active} onClick={() => setStat(item)}>
              {LABELS[item] ?? item}
            </button>
          ))}
        </div>
        {loading && <p className="note">Loading the game log…</p>}
        {error && <p className="note">Player logs could not be loaded.</p>}
        {!loading && !error && !record && <p className="note">No game log was published for this player.</p>}
        {record && (
          <>
            <p className="summary-line">
              L5 {hitText(summary?.l5Hits, summary?.l5N)} · L10 {hitText(summary?.l10Hits, summary?.l10N)} · H2H{" "}
              {hitText(summary?.h2hHits, summary?.h2hN)} · Season {showNum(summary?.season, digits)}
            </p>
            <p className="fine">
              {line == null
                ? "No line is posted for this stat, so the bars are not marked hit or miss."
                : `Dashed line is today's ${direction ?? ""} ${showNum(line, digits)} line. Green cleared it. Red missed it. A tie is a push, not a hit.`}
            </p>
            <Bars title="Last 10" rows={recent} line={line} digits={digits} />
            <Bars title="Last 5" rows={last5} line={line} digits={digits} />
            <Bars title={request.opponent ? `vs ${request.opponent}` : "Head to head"} rows={h2h} line={line} digits={digits} />
          </>
        )}
      </section>
    </>
  );
}

function chartRows(
  games: PlayerGame[],
  stat: string,
  line: number | null,
  direction: string | null,
): { label: string; value: number; mark: ReturnType<typeof hitMark> }[] {
  const rows = [];
  for (const game of games) {
    const value = statValue(game.values, stat);
    if (value == null) continue;
    rows.push({ label: game.opponent || game.date.slice(5), value, mark: hitMark(value, line, direction) });
  }
  return rows;
}
