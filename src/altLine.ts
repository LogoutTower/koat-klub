import type { Direction, Pick } from "./types";
import { formatAmerican } from "./format";

const BOOK_VIG = 0.045;

export function normCdf(x: number): number {
  return 0.5 * (1 + erf(x / Math.SQRT2));
}

export function sideProbability(mean: number, std: number, line: number, direction: Direction): number {
  let over: number;
  if (std <= 1e-6) over = mean > line ? 1 : 0;
  else over = 1 - normCdf((line - mean) / std);
  over = Math.min(0.99, Math.max(0.01, over));
  return direction === "OVER" ? over : 1 - over;
}

export function estimatedAmerican(probability: number): number {
  const p = Math.min(0.93, Math.max(0.05, probability));
  const implied = Math.min(0.95, p * (1 + BOOK_VIG));
  return impliedToAmerican(implied);
}

export function sliderStops(mean: number, std: number, posted: number): number[] {
  const spread = Math.max(std, 0.5);
  const low = Math.max(0.5, snap(mean - 1.6 * spread));
  const high = Math.max(low, snap(mean + 1.6 * spread));
  const stops: number[] = [];
  for (let value = low; value <= high + 1e-9; value = snap(value + 0.5)) stops.push(round1(value));
  const postedStop = snap(posted);
  if (!stops.some((stop) => Math.abs(stop - postedStop) < 0.01)) stops.push(round1(postedStop));
  stops.sort((a, b) => a - b);
  return stops;
}

export function canSlide(pick: Pick): boolean {
  return pick.projectionKind === "mean" && typeof pick.std === "number" && pick.std > 0 && typeof pick.projection === "number";
}

export function plusLabel(line: number): string | null {
  const next = round1(line + 0.5);
  if (Math.abs(next - Math.round(next)) > 0.01) return null;
  if (Math.abs(line * 2 - Math.round(line * 2)) > 0.01) return null;
  return `${Math.round(next)}+`;
}

export function hitRate(values: number[] | undefined, line: number, direction: Direction): { hits: number; games: number } | null {
  if (!values?.length) return null;
  let hits = 0;
  for (const value of values) {
    if (direction === "OVER" ? value > line : value < line) hits += 1;
  }
  return { hits, games: values.length };
}

export function windowRate(values: number[] | undefined, count: number, line: number, direction: Direction) {
  if (!values?.length) return null;
  return hitRate(values.slice(-count), line, direction);
}

export function rateText(rate: { hits: number; games: number } | null): string {
  if (!rate) return "—";
  return `${rate.hits}/${rate.games}`;
}

export function rateTone(text: string | null | undefined): "good" | "mid" | "bad" | "none" {
  if (!text || !text.includes("/")) return "none";
  const [hits, games] = text.split("/").map((part) => Number(part.trim()));
  if (!games || Number.isNaN(hits)) return "none";
  const rate = hits / games;
  if (rate >= 0.6) return "good";
  if (rate >= 0.45) return "mid";
  return "bad";
}

export function altId(pick: Pick, line: number): string {
  if (Math.abs(line - pick.line) < 0.001) return pick.id;
  return `${pick.slateDate}|${pick.sport}|${pick.playerId}|${pick.stat}|${pick.direction}|${line.toFixed(1)}|alt`;
}

export function buildAlt(pick: Pick, line: number, samples?: number[], h2h?: number[]): Pick {
  if (Math.abs(line - pick.line) < 0.001) return pick;
  const prob = sideProbability(pick.projection, pick.std ?? 0, line, pick.direction);
  const price = estimatedAmerican(prob);
  const season = hitRate(samples, line, pick.direction);
  const h2hRate = hitRate(h2h, line, pick.direction);
  const quote = pick.bookQuotes?.find((item) => item.line != null && Math.abs(item.line - line) < 0.01);
  const rates = {
    l5: rateText(windowRate(samples, 5, line, pick.direction)),
    l10: rateText(windowRate(samples, 10, line, pick.direction)),
    h2hHits: h2hRate?.hits,
    h2hGames: h2hRate?.games,
    h2hDisplay: h2hRate ? `H2H ${h2hRate.hits}/${h2hRate.games}` : null,
    playUpToDisplay: line.toFixed(1),
    seasonAvg: season ? season.hits / season.games : pick.seasonAvg,
  };
  if (quote) {
    return {
      ...pick,
      id: altId(pick, line),
      line,
      lineDisplay: line.toFixed(1),
      prob,
      priceAmerican: quote.price,
      oddsSource: "book",
      oddsDisplay: formatAmerican(quote.price),
      lineLabel: `Real line · ${quote.label}`,
      book: quote.book,
      bookLabel: quote.label,
      bookQuotes: pick.bookQuotes,
      ...rates,
    };
  }
  return {
    ...pick,
    id: altId(pick, line),
    line,
    lineDisplay: line.toFixed(1),
    prob,
    priceAmerican: price,
    oddsSource: "model",
    oddsDisplay: `Est. ${formatAmerican(price)}`,
    lineSource: "model",
    lineLabel: "Model Odds",
    book: null,
    bookQuotes: pick.bookQuotes,
    ...rates,
  };
}

function snap(value: number): number {
  return Math.round(value * 2) / 2;
}

function round1(value: number): number {
  return Math.round(value * 10) / 10;
}

function impliedToAmerican(probability: number): number {
  const q = Math.min(0.95, Math.max(0.04, probability));
  if (q >= 0.5) return Math.round((-100 * q) / (1 - q));
  return Math.round((100 * (1 - q)) / q);
}

function erf(x: number): number {
  const sign = x < 0 ? -1 : 1;
  const ax = Math.abs(x);
  const a1 = 0.254829592;
  const a2 = -0.284496736;
  const a3 = 1.421413741;
  const a4 = -1.453152027;
  const a5 = 1.061405429;
  const p = 0.3275911;
  const t = 1 / (1 + p * ax);
  const y = 1 - ((((a5 * t + a4) * t + a3) * t + a2) * t + a1) * t * Math.exp(-ax * ax);
  return sign * y;
}
