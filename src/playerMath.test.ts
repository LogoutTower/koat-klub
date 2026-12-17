import assert from "node:assert/strict";
import test from "node:test";
import { activePropFilter, filterProps, hitMark, propInFilter, statValue, visiblePropFilters } from "./playerMath.ts";

test("PRA adds the three stats and stays blank when one is missing", () => {
  assert.equal(statValue({ points: 10, rebounds: 5, assists: 4 }, "pra"), 19);
  assert.equal(statValue({ points: 10, rebounds: 5, assists: 4 }, "pr"), 15);
  assert.equal(statValue({ points: 10, rebounds: 5, assists: 4 }, "pa"), 14);
  assert.equal(statValue({ points: 10, rebounds: 5, assists: 4 }, "ra"), 9);
  assert.equal(statValue({ td_total: 1 }, "anytime_td"), 1);
  assert.equal(statValue({ rush_tds: 1, rec_tds: 1 }, "two_td"), 2);
  assert.equal(statValue({ pass_tds: 3 }, "anytime_td"), null);
  assert.equal(statValue({ points: 10, assists: 4 }, "pra"), null);
  assert.equal(statValue({ points: 10, assists: 4 }, "pr"), null);
  assert.equal(statValue({ points: 10 }, "steals"), null);
});

test("bars are hit, miss, push, or unmarked when no line is posted", () => {
  assert.equal(hitMark(23, 22.5, "OVER"), "hit");
  assert.equal(hitMark(22, 22.5, "OVER"), "miss");
  assert.equal(hitMark(22.5, 22.5, "OVER"), "push");
  assert.equal(hitMark(2, 2.5, "UNDER"), "hit");
  assert.equal(hitMark(4, 2.5, "UNDER"), "miss");
  assert.equal(hitMark(30, null, "OVER"), "plain");
  assert.equal(hitMark(30, 22.5, null), "plain");
});

test("game chips keep categories that have props or stat rows", () => {
  const nba = visiblePropFilters("NBA", ["points", "rebounds"], ["pra", "steals"]);
  assert.deepEqual(nba.map((chip) => chip.label), ["All", "Points", "Rebounds", "PRA", "Stl/Blk"]);
  assert.equal(activePropFilter("threes", nba), "all");
  assert.equal(activePropFilter("rebounds", nba), "rebounds");
  assert.equal(propInFilter("blocks", "steals_blocks", "NBA"), true);
  assert.equal(propInFilter("points", "rebounds", "NBA"), false);
  assert.equal(propInFilter("double_double", "all", "NBA"), true);
  const nhl = visiblePropFilters("NHL", ["sog"], ["saves"]);
  assert.deepEqual(nhl.map((chip) => chip.label), ["All", "Shots", "Saves"]);
  assert.deepEqual(visiblePropFilters("NBA", [], []), []);
});

test("search matches a player, a team, and a stat alias together", () => {
  const rows = [
    { player: "Jayson Tatum", team: "BOS", opponent: "WSH", stat: "points", statLabel: "Points", sport: "NBA" },
    { player: "Jayson Tatum", team: "BOS", opponent: "WSH", stat: "threes", statLabel: "3-Pointers", sport: "NBA" },
    { player: "Connor McDavid", team: "EDM", opponent: "VAN", stat: "sog", statLabel: "Shots on Goal", sport: "NHL" },
  ];
  assert.deepEqual(filterProps(rows, "").map((row) => row.stat), []);
  assert.deepEqual(filterProps(rows, "tatum 3pm").map((row) => row.stat), ["threes"]);
  assert.deepEqual(filterProps(rows, "bos points").map((row) => row.stat), ["points"]);
  assert.deepEqual(filterProps(rows, "shots").map((row) => row.player), ["Connor McDavid"]);
  const milestones = [
    { player: "Jayson Tatum", team: "BOS", opponent: "WSH", stat: "points", statLabel: "Points", sport: "NBA", lineDisplay: "20+" },
  ];
  assert.deepEqual(filterProps(milestones, "tatum 20").map((row) => row.lineDisplay), ["20+"]);
  assert.deepEqual(filterProps(rows, "zzz").length, 0);
});
