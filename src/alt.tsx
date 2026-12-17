import { buildAlt, canSlide, plusLabel, rateText, sideProbability, sliderStops, windowRate, hitRate } from "./altLine";
import { formatAmerican, oddsLabel, pct } from "./format";
import type { Pick, PlayerRecord } from "./types";

export function AltControl({
  pick,
  record,
  line,
  onLine,
  inSlip,
  onSlip,
}: {
  pick: Pick;
  record?: PlayerRecord;
  line: number;
  onLine: (line: number) => void;
  inSlip: boolean;
  onSlip: (pick: Pick) => void;
}) {
  if (!canSlide(pick)) return null;
  const stops = sliderStops(pick.projection, pick.std ?? 0, pick.line);
  const index = Math.max(0, stops.findIndex((stop) => Math.abs(stop - line) < 0.01));
  const samples = record?.samples?.[pick.stat];
  const h2h = record?.h2hSamples?.[pick.stat];
  const selected = buildAlt(pick, stops[index] ?? line, samples, h2h);
  const prob = sideProbability(pick.projection, pick.std ?? 0, selected.line, pick.direction);
  const plus = pick.direction === "OVER" ? plusLabel(selected.line) : null;
  const season = rateText(hitRate(samples, selected.line, pick.direction));
  return (
    <div className="alt" onClick={(event) => event.stopPropagation()}>
      <div className="alt-read">
        <b>{plus ? `${plus} · ${selected.lineDisplay}` : selected.lineDisplay}</b>
        <span>Bot {pct(prob)}</span>
        <span>L5 {rateText(windowRate(samples, 5, selected.line, pick.direction))}</span>
        <span>L10 {selected.l10}</span>
        <span>H2H {selected.h2hDisplay?.replace("H2H ", "") ?? "—"}</span>
        <span>Season {season}</span>
        <span>{oddsLabel(selected) || `Est. ${formatAmerican(selected.priceAmerican ?? 0)}`}</span>
      </div>
      <label className="alt-slider">
        Alt line
        <input
          type="range"
          min={0}
          max={Math.max(stops.length - 1, 0)}
          step={1}
          value={index}
          aria-valuetext={`${selected.lineDisplay}${plus ? `, ${plus}` : ""}`}
          onChange={(event) => onLine(stops[Number(event.target.value)] ?? pick.line)}
        />
      </label>
      {!samples && <p className="note">Hit rates for this line appear after the game log loads. Bot % and Model Odds use the published projection.</p>}
      <button type="button" className={`slip-btn${inSlip ? " on" : ""}`} aria-pressed={inSlip} onClick={() => onSlip(selected)}>
        {inSlip ? "In slip" : "+ Slip"}
      </button>
    </div>
  );
}
