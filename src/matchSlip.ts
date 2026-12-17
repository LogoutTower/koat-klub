import type { Pick } from "./types";

export interface SlipLeg {
  raw: string;
  player: string;
  stat: string | null;
  line: number | null;
  side: "OVER" | "UNDER" | null;
}

export interface SlipMatch {
  leg: SlipLeg;
  pick: Pick | null;
  confidence: number;
  reason: string;
}

const STATS: Array<{ stat: string; words: string[] }> = [
  { stat: "double_double", words: ["double double", "double-double", "doubledouble"] },
  { stat: "threes", words: ["3 pointers", "3-pointers", "3 pointer", "three pointers", "threes", "3pm", "3pt"] },
  { stat: "rebounds", words: ["rebounds", "rebs", "reb"] },
  { stat: "assists", words: ["assists", "ast"] },
  { stat: "sog", words: ["shots on goal", "sog", "shots"] },
  { stat: "goals", words: ["goals", "goal"] },
  { stat: "points", words: ["points", "pts", "point"] },
];

export function parseSlipText(text: string): SlipLeg[] {
  const lines = text
    .split(/\r?\n/)
    .map((line) => line.replace(/\s+/g, " ").trim())
    .filter((line) => line.length > 1 && !/^(parlay|bet slip|same game|sgp|to win|wager|odds)$/i.test(line));
  const legs: SlipLeg[] = [];
  for (let index = 0; index < lines.length; index += 1) {
    const window = [lines[index], lines[index + 1] ?? "", lines[index + 2] ?? ""].join(" \n ");
    if (!looksLikeName(lines[index])) continue;
    const parsed = parseWindow(lines[index], window);
    if (!parsed) continue;
    const previous = legs[legs.length - 1];
    if (previous && previous.player === parsed.player && previous.stat === parsed.stat && previous.line === parsed.line) {
      continue;
    }
    legs.push(parsed);
  }
  return legs;
}

export function matchLegs(legs: SlipLeg[], picks: Pick[]): SlipMatch[] {
  const used = new Set<string>();
  return legs.map((leg) => {
    let best: Pick | null = null;
    let confidence = 0;
    let reason = "No player on tonight's board matched that line.";
    for (const pick of picks) {
      if (used.has(pick.id)) continue;
      const scored = scoreLeg(leg, pick);
      if (scored.confidence > confidence) {
        best = pick;
        confidence = scored.confidence;
        reason = scored.reason;
      }
    }
    if (best && confidence >= 0.55) {
      used.add(best.id);
      return { leg, pick: best, confidence: round(confidence), reason };
    }
    return { leg, pick: null, confidence: round(confidence), reason };
  });
}

function parseWindow(first: string, window: string): SlipLeg | null {
  const side = readSide(window);
  const stat = readStat(window);
  const line = readLine(window);
  if (!side && !stat) return null;
  const player = cleanPlayer(first, side, stat);
  if (!player || player.length < 3) return null;
  if (!/[A-Za-z]/.test(player)) return null;
  return { raw: window.replace(/\s+\n\s+/g, " ").trim(), player, stat, line, side };
}

function readSide(text: string): "OVER" | "UNDER" | null {
  if (/\b(under|less|u)\b/i.test(text) && !/\bover\b/i.test(text)) return "UNDER";
  if (/\b(over|more|o)\b/i.test(text)) return "OVER";
  if (/\bunder\b/i.test(text)) return "UNDER";
  return null;
}

function readStat(text: string): string | null {
  const flat = text.toLowerCase();
  for (const entry of STATS) {
    if (entry.words.some((word) => flat.includes(word))) return entry.stat;
  }
  return null;
}

function readLine(text: string): number | null {
  const values = [...text.matchAll(/(\d+\.\d+|\d+)/g)]
    .map((match) => Number(match[1]))
    .filter((value) => Number.isFinite(value) && value > 0 && value <= 60);
  const half = values.find((value) => !Number.isInteger(value));
  if (half != null) return half;
  return values.find((value) => value <= 40) ?? null;
}

function looksLikeName(line: string): boolean {
  const cleaned = cleanPlayer(line, null, null);
  const words = cleaned.match(/[A-Za-z][A-Za-z'.-]{1,}/g) ?? [];
  return words.some((word) => word.length > 2);
}

function cleanPlayer(line: string, side: "OVER" | "UNDER" | null, stat: string | null): string {
  let text = line
    .replace(/\b(over|under|more|less)\b/gi, " ")
    .replace(/\b(points|pts|rebounds|rebs|reb|assists|ast|threes|pointers|goals|goal|shots on goal|sog|shots|3pm|3pt)\b/gi, " ")
    .replace(/\b(double[- ]double)\b/gi, " ")
    .replace(/[+-]?\d+(\.\d+)?/g, " ")
    .replace(/[^A-Za-z .'-]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (side) text = text.replace(/\b[OU]\b/g, "").trim();
  if (stat) text = text.replace(/\b(yes|no)\b/gi, "").trim();
  return text;
}

function scoreLeg(leg: SlipLeg, pick: Pick): { confidence: number; reason: string } {
  const name = nameScore(leg.player, pick.player);
  if (name < 0.72) return { confidence: 0, reason: "Name did not match." };
  let confidence = 0.45 + name * 0.35;
  const reasons = ["Name matches"];
  if (leg.stat && leg.stat === pick.stat) {
    confidence += 0.12;
    reasons.push("stat matches");
  } else if (leg.stat) {
    confidence -= 0.18;
    reasons.push("stat differs");
  }
  if (leg.side && leg.side === pick.direction) {
    confidence += 0.08;
    reasons.push("side matches");
  } else if (leg.side) {
    confidence -= 0.12;
    reasons.push("side differs");
  }
  if (leg.line != null && Math.abs(leg.line - pick.line) < 0.01) {
    confidence += 0.1;
    reasons.push("line matches");
  } else if (leg.line != null) {
    confidence -= 0.08;
    reasons.push("line differs");
  }
  return { confidence: Math.max(0, Math.min(0.99, confidence)), reason: `${reasons.join(", ")}.` };
}

export function nameScore(left: string, right: string): number {
  const a = tokens(left);
  const b = tokens(right);
  if (!a.length || !b.length) return 0;
  const last = similarity(a[a.length - 1], b[b.length - 1]);
  if (last < 0.8) return 0;
  const first = a[0][0] && b[0][0] && a[0][0] === b[0][0] ? 0.25 : 0;
  const full = similarity(a.join(""), b.join(""));
  return Math.min(1, last * 0.7 + first + full * 0.15);
}

function tokens(value: string): string[] {
  return value
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/['.]/g, "")
    .replace(/\b(jr|sr|ii|iii|iv)\b/g, "")
    .split(/[^a-z]+/)
    .filter((token) => token.length > 1);
}

function similarity(left: string, right: string): number {
  if (!left || !right) return 0;
  if (left === right) return 1;
  const distance = levenshtein(left, right);
  return 1 - distance / Math.max(left.length, right.length);
}

function levenshtein(left: string, right: string): number {
  const row = Array.from({ length: right.length + 1 }, (_, index) => index);
  for (let i = 1; i <= left.length; i += 1) {
    let previous = row[0];
    row[0] = i;
    for (let j = 1; j <= right.length; j += 1) {
      const current = row[j];
      const cost = left[i - 1] === right[j - 1] ? 0 : 1;
      row[j] = Math.min(row[j] + 1, row[j - 1] + 1, previous + cost);
      previous = current;
    }
  }
  return row[right.length];
}

function round(value: number): number {
  return Math.round(value * 100) / 100;
}
