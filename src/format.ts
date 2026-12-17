import type { Pick, RecordBucket } from "./types";

export function pct(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return "—";
  return `${Math.round(value * 100)}%`;
}

export function signedPct(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return "—";
  const rounded = Math.round(value * 1000) / 10;
  const text = Number.isInteger(rounded) ? rounded.toFixed(0) : rounded.toFixed(1);
  return `${value > 0 ? "+" : ""}${text}%`;
}

export function signedUnits(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return "—";
  const rounded = Math.round(value * 100) / 100;
  return `${rounded > 0 ? "+" : ""}${rounded.toFixed(2)}u`;
}

export function recordLine(bucket: RecordBucket): string {
  const base = `${bucket.wins}-${bucket.losses}`;
  return bucket.pushes > 0 ? `${base}-${bucket.pushes}` : base;
}

export function combinedProb(legs: Pick[]): number {
  return legs.reduce((product, leg) => product * leg.prob, 1);
}

export function formatAmerican(odds: number): string {
  return `${odds > 0 ? "+" : ""}${Math.round(odds)}`;
}

export function oddsLabel(pick: Pick): string {
  if (pick.lineLabel === "No book line yet") return "No book line yet";
  const price = pick.oddsDisplay
    ?? (pick.priceAmerican == null
      ? "—"
      : pick.oddsSource === "model"
        ? `Est. ${formatAmerican(pick.priceAmerican)}`
        : formatAmerican(pick.priceAmerican));
  if (pick.lineLabel && pick.lineLabel !== price) return `${pick.lineLabel} · ${price}`;
  return price;
}

export function americanToDecimal(american: number): number {
  if (american < 0) return 1 + 100 / Math.abs(american);
  return 1 + american / 100;
}

export function parlayPrice(legs: Pick[]): { decimal: number; american: number } {
  let decimal = 1;
  for (const leg of legs) {
    decimal *= americanToDecimal(leg.priceAmerican ?? -110);
    if (!Number.isFinite(decimal) || decimal > 1e12) {
      decimal = 1e12;
      break;
    }
  }
  if (decimal <= 1.0001) return { decimal, american: -10000 };
  const american = decimal >= 2 ? Math.round((decimal - 1) * 100) : Math.round(-100 / (decimal - 1));
  return { decimal, american: Number.isFinite(american) ? american : 100000000000 };
}

export function money(value: number): string {
  return `$${value.toFixed(2)}`;
}

export function sameGame(legs: Pick[]): boolean {
  return legs.length > 1 && new Set(legs.map((leg) => leg.gameId)).size < legs.length;
}

export function slipText(legs: Pick[], slateDate: string, stake = 10, bookName = ""): string {
  const price = parlayPrice(legs);
  const payout = stake * price.decimal;
  const correlated = sameGame(legs);
  const estimated = legs.some((leg) => !leg.oddsSource || leg.oddsSource === "model");
  const lines = ["KOAT KLUB · Join The Winners Circle", slateDate, ""];
  legs.forEach((leg, index) => {
    const legName = leg.kind === "milestone"
      ? `${leg.anytime ? "Anytime goal" : `${leg.lineDisplay} ${leg.statLabel}`}`
      : `${leg.direction} ${leg.lineDisplay} ${leg.statLabel}`;
    lines.push(`${index + 1}) ${leg.player} ${legName} · ${oddsLabel(leg)}`);
    lines.push(`   ${leg.matchup} · ${leg.startTimeCt}`);
    lines.push(
      `   Proj ${leg.projectionDisplay} · play up to ${leg.playUpToDisplay} · L5 ${leg.l5} · L10 ${leg.l10}`,
    );
  });
  lines.push("");
  lines.push(`Parlay ${formatAmerican(price.american)}`);
  lines.push(`Stake ${money(stake)} · payout ${money(payout)} · profit ${money(payout - stake)}`);
  if (correlated) lines.push("Same-game legs. The parlay multiplies prices as if they were independent.");
  lines.push(estimated ? "Odds marked Est. are model prices, not a sportsbook quote." : "Prices are the best listed book line.");
  if (bookName) lines.push(`Open ${bookName}. Legs with a saved selection id can load into the slip. The rest have to be added there.`);
  lines.push("Research only. Not a sportsbook.");
  return lines.join("\n");
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "true");
    area.style.position = "fixed";
    area.style.left = "-9999px";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  }
}
