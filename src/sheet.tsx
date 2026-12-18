import { useEffect, useState } from "react";
import { AltControl } from "./alt";
import { altId, canSlide, hitRate, rateText, sideProbability, windowRate } from "./altLine";
import { Bars } from "./charts";
import { DvpBlurb } from "./dvpView";
import type { DvpFile } from "./dvp";
import { pct } from "./format";
import { RungList } from "./milestones";
import { digitsFor, hitMark, hitText, showNum, statValue } from "./playerMath";
import { StoryBadge } from "./story";
import type { Milestone, Pick, PlayerGame, PlayerRecord, SheetRequest, StoryItem } from "./types";

const LABELS: Record<string, string> = {
  points: "Points",
  rebounds: "Rebounds",
  assists: "Assists",
  threes: "3PM",
  pra: "PRA",
  pr: "PR",
  pa: "PA",
  ra: "RA",
  steals: "Steals",
  blocks: "Blocks",
  goals: "Goals",
  sog: "Shots",
  saves: "Saves",
  pass_yds: "Passing Yards",
  pass_tds: "Passing TDs",
  completions: "Completions",
  rush_yds: "Rushing Yards",
  rec_yds: "Receiving Yards",
  receptions: "Receptions",
  anytime_td: "Anytime TD",
  two_td: "2+ TDs",
};

export function PlayerSheet({
  request,
  record,
  loading,
  error,
  onClose,
  rungs,
  slipIds,
  onSlip,
  onInjury,
  dvp,
  story,
}: {
  request: SheetRequest;
  record: PlayerRecord | undefined;
  loading: boolean;
  error: boolean;
  onClose: () => void;
  rungs?: Milestone[];
  slipIds?: string[];
  onSlip?: (pick: Milestone | Pick) => void;
  onInjury?: (id: string | null) => void;
  dvp?: DvpFile | null;
  story?: StoryItem;
}) {
  const stats = record ? Object.keys(record.summary) : [request.stat];
  const initial = stats.includes(request.stat) ? request.stat : stats[0];
  const [stat, setStat] = useState(initial);
  const active = stats.includes(stat) ? stat : initial;
  const usingCard = active === request.stat && request.line != null && request.direction != null;
  const posted = usingCard ? request.line : record?.lines[active] ?? null;
  const direction = usingCard ? request.direction : record?.directions[active] ?? null;
  const [line, setLine] = useState<number | null>(posted);
  useEffect(() => setLine(posted), [active, posted]);
  const chartLine = line ?? posted;
  const base = request.source?.stat === active ? request.source : (rungs ?? []).find((rung) => rung.stat === active);
  const summary = record?.summary[active];
  const digits = digitsFor(request.sport, active);
  const recent = chartRows(record?.recent ?? [], active, chartLine, direction);
  const last5 = chartRows((record?.recent ?? []).slice(-5), active, chartLine, direction);
  const h2h = chartRows(record?.h2h ?? [], active, chartLine, direction);
  const samples = record?.samples?.[active];
  const liveL5 = chartLine != null && direction ? rateText(windowRate(samples, 5, chartLine, direction)) : null;
  const liveL10 = chartLine != null && direction ? rateText(windowRate(samples, 10, chartLine, direction)) : null;
  const liveH2h = chartLine != null && direction ? rateText(hitRate(record?.h2hSamples?.[active], chartLine, direction)) : null;
  return (
    <>
      <button type="button" className="sheet-scrim" aria-label="Close player" onClick={onClose} />
      <section className="sheet" role="dialog" aria-modal="true" aria-label={`${request.player} game log`}>
        <div className="sheet-top">
          <div>
            <h2>{request.player} <StoryBadge item={story} /></h2>
            <p>
              {request.team}
              {request.position ? ` · ${request.position}` : ""}
              {request.opponent ? ` vs ${request.opponent}` : ""}
              {record?.minutes != null && request.sport !== "NFL" && request.sport !== "CFB" ? ` · ${request.sport === "NHL" ? "TOI" : "MIN"} ${showNum(record.minutes, 1)}` : ""}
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
              Bot {base && chartLine != null && canSlide(base) ? pct(sideProbability(base.projection, base.std ?? 0, chartLine, base.direction)) : base ? pct(base.prob) : "—"} · L5 {liveL5 ?? markedRate(last5) ?? hitText(summary?.l5Hits, summary?.l5N)} · L10 {liveL10 ?? markedRate(recent) ?? hitText(summary?.l10Hits, summary?.l10N)} · H2H{" "}
              {liveH2h ?? markedRate(h2h) ?? hitText(summary?.h2hHits, summary?.h2hN)} · Season {showNum(summary?.season, digits)}
            </p>
            <DvpBlurb file={dvp ?? null} sport={request.sport} team={request.opponent} position={request.position} stat={active} />
            {base && canSlide(base) && chartLine != null && (
              <AltControl
                pick={{ ...base, line: posted ?? base.line }}
                record={record}
                line={chartLine}
                onLine={setLine}
                inSlip={(slipIds ?? []).includes(altId({ ...base, line: posted ?? base.line }, chartLine))}
                onSlip={(next) => onSlip?.(next)}
              />
            )}
            {(rungs ?? []).some((rung) => rung.stat === active) && !(base && canSlide(base)) ? (
              <RungList
                rungs={(rungs ?? []).filter((rung) => rung.stat === active)}
                slipIds={slipIds ?? []}
                onSlip={onSlip ?? (() => undefined)}
                onInjury={onInjury ?? (() => undefined)}
              />
            ) : (rungs ?? []).length > 0 ? (
              <p className="note">No {LABELS[active] ?? active} rungs are close to this projection.</p>
            ) : null}
            <p className="fine">
              {chartLine == null
                ? "No line is posted for this stat, so the bars are not marked hit or miss."
                : `Dashed line is today's ${direction ?? ""} ${showNum(chartLine, digits)} line. Green cleared it. Red missed it. A tie is a push, not a hit.`}
            </p>
            <Bars title="Last 10" rows={recent} line={chartLine} digits={digits} />
            <Bars title="Last 5" rows={last5} line={chartLine} digits={digits} />
            <Bars title={request.opponent ? `vs ${request.opponent}` : "Head to head"} rows={h2h} line={chartLine} digits={digits} />
          </>
        )}
      </section>
    </>
  );
}

function markedRate(rows: { mark: string }[]): string | null {
  const decided = rows.filter((row) => row.mark === "hit" || row.mark === "miss");
  if (!decided.length) return null;
  return `${decided.filter((row) => row.mark === "hit").length}/${decided.length}`;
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
