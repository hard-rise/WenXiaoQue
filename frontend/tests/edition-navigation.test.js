import { test } from "node:test";
import assert from "node:assert/strict";
import {
  periodKey,
  periodLabel,
  editionPeriods,
  resolveEdition,
  adjacentEditions,
  readerLink,
} from "../src/edition-navigation.js";
import { mascotKey } from "../src/topic-mascots.js";
const topics = [{ slug: "ai-math" }, { slug: "ai-medicine" }];
const rows = [
  {
    id: 3,
    topic: topics[0],
    period_start: "2026-11-15T16:00:00Z",
    period_end: "2026-11-22T16:00:00Z",
  },
  {
    id: 2,
    topic: topics[1],
    period_start: "2026-11-15T16:00:00Z",
    period_end: "2026-11-22T16:00:00Z",
  },
  {
    id: 1,
    topic: topics[0],
    period_start: "2026-10-25T16:00:00Z",
    period_end: "2026-11-01T16:00:00Z",
  },
];
test("dates use Beijing Monday, and exclusive end shows Sunday", () => {
  assert.equal(periodKey(rows[0].period_start), "2026-11-16");
  assert.equal(periodLabel(rows[0]), "2026.11.16 — 11.22");
  assert.equal(periodLabel(rows[2]), "2026.10.26 — 11.01");
  assert.equal(
    periodLabel({
      period_start: "2026-12-27T16:00:00Z",
      period_end: "2027-01-03T16:00:00Z",
    }),
    "2026.12.28 — 2027.01.03",
  );
});
test("calendar deduplicates same-week topics without inventing missing weeks", () => {
  assert.deepEqual(
    editionPeriods(rows).map((p) => p.key),
    ["2026-11-16", "2026-10-26"],
  );
});
test("direct issue links locate the actual topic and week", () => {
  const result = resolveEdition(rows, { issue: "2", topic: "ai-math" }, topics);
  assert.equal(result.issue.id, 2);
  assert.equal(result.topic, "ai-medicine");
  assert.equal(result.week, "2026-11-16");
  assert.equal(resolveEdition(rows, { issue: "999" }, topics).invalid, true);
});
test("missing topic edition stays empty instead of displaying a different week", () => {
  const result = resolveEdition(
    rows,
    { topic: "ai-medicine", week: "2026-10-26" },
    topics,
  );
  assert.equal(result.issue, null);
  assert.equal(result.week, "2026-10-26");
  assert.equal(result.invalid, false);
  assert.equal(
    resolveEdition(rows, { topic: "unknown" }, topics).invalid,
    true,
  );
});
test("turning stays within the selected topic, skips gaps and stops at bounds", () => {
  assert.equal(adjacentEditions(rows, "ai-math", "2026-11-16").older.id, 1);
  assert.equal(adjacentEditions(rows, "ai-math", "2026-11-16").newer, null);
  assert.equal(adjacentEditions(rows, "ai-medicine", "2026-10-26").newer.id, 2);
  assert.equal(adjacentEditions(rows, "ai-medicine", "2026-11-16").older, null);
});
test("empty catalog and invalid timestamps are safe", () => {
  assert.equal(resolveEdition([], {}, []).issue, null);
  assert.equal(periodKey("bad-date"), "");
  assert.deepEqual(editionPeriods([]), []);
});
test("reading link retains favorite article anchor", () => {
  assert.deepEqual(readerLink(3, 7), {
    path: "/read",
    query: { issue: "3" },
    hash: "#item-7",
  });
});
test("topic slugs, legacy labels and extra fields share stable mascot mappings", () => {
  assert.equal(mascotKey("ai-industry"), "company");
  assert.equal(mascotKey("AI 与数学"), "math");
  assert.equal(mascotKey("medicine"), "medicine");
  assert.equal(mascotKey({ slug: "ai-computing" }), "computing");
  assert.equal(mascotKey("education"), "education");
  assert.equal(mascotKey("science"), "science");
  assert.equal(mascotKey("industry"), "industry");
  assert.equal(mascotKey("unclassified"), "general");
});
