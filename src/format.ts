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

export function sameGame(legs: Pick[]): boolean {
  return legs.length > 1 && new Set(legs.map((leg) => leg.gameId)).size < legs.length;
}

export function slipText(legs: Pick[], slateDate: string): string {
  const probability = combinedProb(legs);
  const correlated = sameGame(legs);
  const lines = ["KOAT KLUB · Daily Prop Edge", slateDate, ""];
  legs.forEach((leg, index) => {
    lines.push(`${index + 1}) ${leg.player} ${leg.direction} ${leg.lineDisplay} ${leg.statLabel}`);
    lines.push(`   ${leg.matchup} · ${leg.startTimeCt}`);
    lines.push(
      `   Proj ${leg.projectionDisplay} · play up to ${leg.playUpToDisplay} · L5 ${leg.l5} · L10 ${leg.l10} · edge ${leg.edgeScore}`,
    );
  });
  lines.push("");
  lines.push(
    `${legs.length}-leg slip · ${Math.round(probability * 100)}% if independent${correlated ? " · same-game legs" : ""}`,
  );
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
