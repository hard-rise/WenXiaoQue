import assert from "node:assert/strict";
import test from "node:test";
import { analysisLabel, budgetNotice } from "../src/editor-policy.js";

test("analysis button follows enabled columns", () => {
  assert.equal(analysisLabel(0), "暂无启用的栏目");
  for (const count of [1, 5, 8]) {
    assert.match(analysisLabel(count), new RegExp(count + " 个栏目"));
  }
});

test("budget notice follows both server limits", () => {
  const current = budgetNotice({ weekly_limit: "20", monthly_limit: null });
  assert.match(current, /所有栏目共享 ¥20\.00/);
  assert.match(current, /月度仅统计/);
  const next = budgetNotice({ weekly_limit: "12.5", monthly_limit: "45" });
  assert.match(next, /¥12\.50/);
  assert.match(next, /每月另设 ¥45\.00/);
  assert.doesNotMatch(next, /月度仅统计/);
});

test("missing policy never invents a budget", () => {
  for (const p of [undefined, {}, { weekly_limit: "invalid" }]) {
    assert.match(budgetNotice(p), /暂未获取/);
    assert.doesNotMatch(budgetNotice(p), /¥|NaN|月度仅统计/);
  }
});
