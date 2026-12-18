import assert from "node:assert/strict";
import test from "node:test";
import { buildAlt, estimatedAmerican, hitRate, plusLabel, sideProbability, sliderStops } from "./altLine.ts";
import type { Pick } from "./types.ts";

test("alt-line chance matches the model at the posted steps", () => {
  assert.equal(Number(sideProbability(26, 6, 22.5, "OVER").toFixed(6)), 0.720166);
  assert.equal(Number(sideProbability(26, 6, 24.5, "OVER").toFixed(6)), 0.598706);
  assert.equal(Number(sideProbability(26, 6, 28.5, "OVER").toFixed(6)), 0.338461);
  assert.equal(Number(sideProbability(26, 6, 24.5, "UNDER").toFixed(6)), 0.401294);
  assert.equal(estimatedAmerican(sideProbability(26, 6, 22.5, "OVER")), -304);
  assert.equal(estimatedAmerican(sideProbability(26, 6, 24.5, "OVER")), -167);
  assert.equal(estimatedAmerican(sideProbability(26, 6, 28.5, "OVER")), 183);
});

test("a higher line lowers the over and the hit rate", () => {
  const samples = [30, 22, 28, 18, 26, 21, 29, 19, 27, 24];
  const low = hitRate(samples, 20.5, "OVER");
  const high = hitRate(samples, 27.5, "OVER");
  assert.ok(low && high);
  assert.ok(low.hits > high.hits);
  assert.equal(hitRate([20.5], 20.5, "OVER")?.hits, 0);
  assert.equal(plusLabel(19.5), "20+");
  const stops = sliderStops(26, 6, 24.5);
  assert.ok(stops.includes(24.5));
  assert.ok(stops.every((stop) => stop >= 0.5));
  assert.ok(stops.every((stop, index) => index === 0 || stop - stops[index - 1] === 0.5));
});

test("an alt slip keeps the posted id on the posted line and a new id off it", () => {
  const pick = {
    id: "2026-12-17|NBA|1|points|OVER|24.5|main",
    slateDate: "2026-12-17",
    sport: "NBA",
    playerId: "1",
    stat: "points",
    direction: "OVER",
    line: 24.5,
    projection: 26,
    std: 6,
    projectionKind: "mean",
    prob: 0.6,
  } as Pick;
  assert.equal(buildAlt(pick, 24.5).id, pick.id);
  const alt = buildAlt(pick, 22.5, [30, 28, 21, 19, 26], [18]);
  assert.ok(alt.id.endsWith("|alt"));
  assert.equal(alt.line, 22.5);
  assert.equal(alt.l5, "3/5");
  assert.equal(alt.h2hDisplay, "H2H 0/1");
  assert.equal(alt.oddsDisplay, "Est. -304");
});

test("an NFL yardage slider recalculates the over, the price, and the hit rate", () => {
  const pick = {
    id: "2026-12-20|NFL|4038941|pass_yds|OVER|264.5|main",
    slateDate: "2026-12-20",
    sport: "NFL",
    playerId: "4038941",
    stat: "pass_yds",
    direction: "OVER",
    line: 264.5,
    projection: 275,
    std: 40,
    projectionKind: "mean",
    prob: 0.6,
  } as Pick;
  const samples = [280, 260, 300, 240, 290, 310, 255, 270, 265, 275];
  const lower = buildAlt(pick, 249.5, samples);
  const higher = buildAlt(pick, 289.5, samples);
  assert.ok(lower.prob > higher.prob);
  assert.notEqual(lower.oddsDisplay, higher.oddsDisplay);
  assert.notEqual(lower.l5, higher.l5);
  assert.ok(lower.l10 && higher.l10);
});

test("a CFB yardage slider recalculates Bot %, Model Odds, and the hit rates", () => {
  const pick = {
    id: "2026-12-18|CFB|1|pass_yds|OVER|249.5|main",
    slateDate: "2026-12-18",
    sport: "CFB",
    playerId: "1",
    stat: "pass_yds",
    direction: "OVER",
    line: 249.5,
    projection: 268,
    std: 36,
    projectionKind: "mean",
    prob: 0.62,
  } as Pick;
  const samples = [280, 240, 310, 255, 270, 290, 230, 300, 260, 275];
  const lower = buildAlt(pick, 229.5, samples, [210, 250]);
  const higher = buildAlt(pick, 289.5, samples, [210, 250]);
  assert.ok(lower.prob > higher.prob);
  assert.notEqual(lower.oddsDisplay, higher.oddsDisplay);
  assert.notEqual(lower.l5, higher.l5);
  assert.notEqual(lower.l10, higher.l10);
  assert.ok(String(lower.oddsDisplay).startsWith("Est."));
});
