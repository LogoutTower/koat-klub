import assert from "node:assert/strict";
import test from "node:test";
import { parlayPrice } from "./format.ts";
import { betslipPlan, canAddLeg, SLIP_CAP } from "./slip.ts";
import type { Pick } from "./types.ts";

function leg(partial: Partial<Pick> & { id: string; player: string }): Pick {
  return {
    sport: "NBA",
    slateDate: "2026-12-17",
    playerId: partial.id,
    position: "G",
    team: "NYK",
    teamName: "New York Knicks",
    opponent: "BOS",
    opponentName: "Boston Celtics",
    matchup: "NYK @ BOS",
    home: false,
    gameId: "g1",
    startTimeUtc: "",
    startTimeCt: "7:00 PM CT",
    stat: "points",
    statLabel: "Points",
    direction: "OVER",
    tier: "main",
    projectionKind: "mean",
    projection: 26,
    projectionDisplay: "26.0",
    line: 24.5,
    lineDisplay: "24.5",
    lineSource: "model",
    playUpToDisplay: "26.5",
    playUpToKind: "line",
    priceAmerican: -110,
    oddsSource: "model",
    book: null,
    prob: 0.58,
    edgeScore: 1,
    l5: "4/5",
    l10: "7/10",
    seasonAvg: 25,
    l5Avg: 27,
    l10Avg: 26,
    sampleGames: 20,
    rationale: [],
    tags: [],
    headshot: null,
    units: 1,
    roiBasis: "model",
    ...partial,
  };
}

test("a slip can hold 20 legs and the parlay price stays finite", () => {
  assert.equal(SLIP_CAP, 20);
  assert.equal(canAddLeg(19), true);
  assert.equal(canAddLeg(20), false);
  const legs = Array.from({ length: 20 }, (_, index) => leg({ id: String(index), player: `Player ${index}` }));
  const price = parlayPrice(legs);
  assert.equal(Number.isFinite(price.decimal), true);
  assert.equal(Number.isFinite(price.american), true);
  assert.ok(price.decimal <= 1e12);
});

test("FanDuel gets an indexed add-to-betslip url", () => {
  const legs = [
    leg({
      id: "a",
      player: "Jalen Brunson",
      bookQuotes: [{ book: "fanduel", label: "FanDuel", line: 24.5, lineDisplay: "24.5", price: -115, sid: "29165", marketSid: "42.448600011" }],
    }),
    leg({
      id: "b",
      player: "Mikal Bridges",
      bookQuotes: [{ book: "fanduel", label: "FanDuel", line: 24.5, lineDisplay: "24.5", price: -120, sid: "29166", marketSid: "42.448600012" }],
    }),
  ];
  const plan = betslipPlan("fanduel", legs);
  assert.equal(
    plan.href,
    "https://sportsbook.fanduel.com/addToBetslip?marketId[0]=42.448600011&selectionId[0]=29165&marketId[1]=42.448600012&selectionId[1]=29166",
  );
  assert.equal(plan.prefilled, true);
  assert.deepEqual(plan.missing, []);
});

test("DraftKings keeps a hash in the selection id and joins with a plus", () => {
  const legs = [
    leg({
      id: "a",
      player: "Jalen Brunson",
      bookQuotes: [{ book: "draftkings", label: "DraftKings", line: 24.5, lineDisplay: "24.5", price: -110, sid: "0QA#1", eventSid: "evt1" }],
    }),
  ];
  const plan = betslipPlan("draftkings", legs);
  assert.equal(plan.href, "https://sportsbook.draftkings.com/event/evt1?outcomes=0QA%231");
  assert.equal(plan.prefilled, true);
});

test("a leg without a selection id is named and the book home is the fallback", () => {
  const legs = [leg({ id: "a", player: "Jalen Brunson" })];
  const plan = betslipPlan("fanduel", legs);
  assert.equal(plan.prefilled, false);
  assert.deepEqual(plan.missing, ["Jalen Brunson"]);
  assert.match(plan.href, /fanduel\.com/);
  assert.equal(plan.href.includes("addToBetslip"), false);
});
