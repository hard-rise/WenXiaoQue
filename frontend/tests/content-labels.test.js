import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  inferContentLabels,
  selectContentLabels,
  labelsForCard,
} from "../src/content-labels.js";
const catalog = JSON.parse(
  readFileSync(
    new URL("../../backend/core/content_labels.json", import.meta.url),
    "utf8",
  ),
);
const ids = (labels) => labels.map((label) => label.id);

test("title contribution outranks incidental benchmark mentions in legacy text", () => {
  const result = ids(
    inferContentLabels("蚂蚁百灵开源模型\n发布材料提到多项基准评测。", catalog),
  );
  assert.ok(result.includes("open_source"));
  assert.ok(!result.includes("evaluation"));
});

test("legacy negative math mention does not classify a decision model as mathematics", () => {
  const result = ids(
    inferContentLabels(
      "小型形式化器研究\n作者提出用决策模型选择候选。\n不应仅因形式化一词就称其为数学定理证明成果。",
      catalog,
    ),
  );
  assert.deepEqual(result, ["computing", "reasoning"]);
});
test("real proof content is distinct from a model evaluation", () => {
  assert.deepEqual(ids(inferContentLabels("Lean 4 形式化证明", catalog)), [
    "math",
    "proof",
  ]);
  const result = ids(
    inferContentLabels(
      "模型评测和数学能力指标\n不代表解决数学研究问题。",
      catalog,
    ),
  );
  assert.ok(result.includes("evaluation"));
  assert.ok(!result.includes("proof"));
});
test("future medicine and education use the same extensible catalogue", () => {
  assert.deepEqual(
    ids(inferContentLabels("AI 在临床中辅助诊断，分析医学影像。", catalog)),
    ["medicine", "diagnosis"],
  );
  assert.deepEqual(
    ids(inferContentLabels("AI 课堂教学工具帮助教师辅导。", catalog)),
    ["education", "teaching"],
  );
});
test("no forced labels and no more than three with two per group", () => {
  assert.deepEqual(inferContentLabels("材料不足，主题尚不清楚。", catalog), []);
  assert.deepEqual(
    ids(
      selectContentLabels(
        ["math", "math", "medicine", "education", "proof", "evaluation"],
        catalog,
      ),
    ),
    ["math", "medicine", "proof"],
  );
});
test("editorial empty labels stay empty and obsolete labels do not override revised content", () => {
  const snapshot = {
    title: "旧标题",
    summary: "旧的数学材料。",
    content_labels: [],
  };
  assert.deepEqual(
    labelsForCard("旧标题", ["旧的数学材料。"], snapshot, catalog),
    [],
  );
  snapshot.content_labels = ["math", "proof"];
  assert.deepEqual(
    ids(labelsForCard("医学研究", ["临床辅助诊断。"], snapshot, catalog)),
    ["medicine", "diagnosis"],
  );
});
test("unknown label identifiers never appear as arbitrary badges", () => {
  assert.deepEqual(
    selectContentLabels(["<img src=x>", "unknown", null], catalog),
    [],
  );
});
