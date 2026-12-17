import { pct } from "./format";
import type { LeaderGroup, Pick } from "./types";

export function TopFive({
  groups,
  sports,
  slipIds,
  onOpen,
  onSlip,
}: {
  groups: LeaderGroup[];
  sports?: string[];
  slipIds: string[];
  onOpen: (pick: Pick) => void;
  onSlip: (pick: Pick) => void;
}) {
  const shown = groups.filter((group) => !sports?.length || sports.includes(group.sport));
  if (!shown.length) {
    return <p className="note">No projected leaders were published for this slate.</p>;
  }
  return (
    <div className="leader-grid">
      {shown.map((group) => (
        <article key={`${group.sport}-${group.stat}`} className="leader-card">
          <h3>{group.sport} · {group.statLabel}</h3>
          {group.rows.map((pick) => {
            const projection = pick.projectionKind === "probability" || group.rankBy === "probability"
              ? pct(pick.projection)
              : Number(pick.projection).toFixed(1);
            return (
              <div key={pick.id} className="leader-line">
                <button type="button" className="leader-row" onClick={() => onOpen(pick)}>
                  <b>{pick.leaderRank}</b>
                  <span className="who">
                    <strong>{pick.player}</strong>
                    <small>{pick.matchup} · {pick.lineLabel || "Model Odds"} {pick.lineDisplay}</small>
                  </span>
                  <span className="leader-metrics">
                    <span><b>{projection}</b></span>
                    <span>Bot {pct(pick.prob)}</span>
                    <span>L5 {pick.l5}</span>
                    <span>L10 {pick.l10}</span>
                  </span>
                </button>
                <button
                  type="button"
                  className="leader-add"
                  aria-label={slipIds.includes(pick.id) ? `Remove ${pick.player} from slip` : `Add ${pick.player} to slip`}
                  onClick={() => onSlip(pick)}
                >
                  {slipIds.includes(pick.id) ? "✓" : "+"}
                </button>
              </div>
            );
          })}
        </article>
      ))}
    </div>
  );
}
