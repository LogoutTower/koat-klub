import assert from "node:assert/strict";
import test from "node:test";
import { filterProps, hitMark, statValue } from "./playerMath.ts";

test("PRA adds the three stats and stays blank when one is missing", () => {
  assert.equal(statValue({ points: 10, rebounds: 5, assists: 4 }, "pra"), 19);
  assert.equal(statValue({ points: 10, assists: 4 }, "pra"), null);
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
  assert.deepEqual(filterProps(rows, "zzz").length, 0);
});
