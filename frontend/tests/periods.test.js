import test from "node:test";
import assert from "node:assert/strict";
import { lastCompletedWeek } from "../src/periods.js";

test("week changes at Beijing midnight on Monday", () => {
  assert.equal(
    lastCompletedWeek(new Date("2026-10-11T15:59:59Z")),
    "2026-09-28",
  );
  assert.equal(
    lastCompletedWeek(new Date("2026-10-11T16:00:00Z")),
    "2026-10-05",
  );
});
test("Beijing period also handles a year boundary", () => {
  assert.equal(
    lastCompletedWeek(new Date("2026-01-04T16:00:00Z")),
    "2025-12-29",
  );
});
