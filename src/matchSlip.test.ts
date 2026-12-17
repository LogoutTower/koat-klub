import assert from "node:assert/strict";
import test from "node:test";
import { matchLegs, nameScore, parseSlipText } from "./matchSlip.ts";
import type { Pick } from "./types.ts";

function pick(partial: Partial<Pick> & { id: string; player: string; stat: string; line: number; direction: "OVER" | "UNDER" }): Pick {
  return {
    sport: "NBA",
    slateDate: "2026-12-16",
    playerId: partial.id,
    position: "G",
    team: "IND",
    teamName: "Indiana",
    opponent: "GS",
    opponentName: "Golden State",
    matchup: "IND vs GS",
    home: true,
    gameId: "g1",
    startTimeUtc: "",
    startTimeCt: "",
    statLabel: partial.stat,
    tier: "main",
    projectionKind: "mean",
    projection: partial.line,
    projectionDisplay: String(partial.line),
    lineDisplay: partial.line.toFixed(1),
    lineSource: "model",
    playUpToDisplay: "",
    playUpToKind: "line",
    priceAmerican: -110,
    oddsSource: "model",
    book: null,
    prob: 0.6,
    edgeScore: 70,
    l5: "4/5",
    l10: "7/10",
    seasonAvg: partial.line,
    l5Avg: partial.line,
    l10Avg: partial.line,
    sampleGames: 20,
    rationale: ["One.", "Two."],
    tags: [],
    headshot: null,
    units: 1,
    roiBasis: "hit-rate-only",
    ...partial,
  };
}

const board = [
  pick({ id: "nembhard", player: "Andrew Nembhard", stat: "points", line: 14.5, direction: "UNDER" }),
  pick({ id: "towns", player: "Karl-Anthony Towns", stat: "points", line: 22.5, direction: "OVER" }),
  pick({ id: "robinson", player: "Duncan Robinson", stat: "threes", line: 3.5, direction: "UNDER" }),
];

test("a slip screenshot's text matches player, stat, line, and side", () => {
  const legs = parseSlipText("Andrew Nembhard\nUnder 14.5 Points\n-114\nDuncan Robinson\nUnder 3.5 3-Pointers\n-120");
  const matched = matchLegs(legs, board);
  assert.equal(matched.length, 2);
  assert.equal(matched[0].pick?.id, "nembhard");
  assert.ok(matched[0].confidence >= 0.8);
  assert.equal(matched[1].pick?.id, "robinson");
});

test("a one-character OCR miss on the last name still matches", () => {
  assert.ok(nameScore("Andrew Nembard", "Andrew Nembhard") >= 0.8);
  const [matched] = matchLegs(parseSlipText("Andrew Nembard Under 14.5 Points"), board);
  assert.equal(matched.pick?.id, "nembhard");
});

test("an unknown player stays unmatched and two legs cannot take the same prop", () => {
  const legs = parseSlipText("John Doe\nOver 20.5 Points\nAndrew Nembhard\nUnder 14.5 Points\nA Nembhard\nUnder 14.5 Points");
  const matched = matchLegs(legs, board);
  const taken = matched.filter((row) => row.pick?.id === "nembhard");
  assert.equal(taken.length, 1);
  assert.equal(matched[0].pick, null);
});

test("the wrong side lowers confidence and does not steal a clear match", () => {
  const [matched] = matchLegs(parseSlipText("Karl Anthony Towns Over 22.5 Points"), board);
  assert.equal(matched.pick?.id, "towns");
  const flipped = matchLegs(parseSlipText("Karl Anthony Towns Under 22.5 Points"), board)[0];
  assert.ok(flipped.confidence < matched.confidence);
});
