import test from "node:test";
import assert from "node:assert/strict";
import { issueCards, excerpt } from "../src/issue-cards.js";
const issue = (body) => ({
  body,
  items: [
    {
      id: 7,
      position: 1,
      snapshot: { title: "旧标题", summary: "不能替代编辑稿的旧 AI 结论" },
    },
  ],
});
test("cards keep manually reviewed titles and reports, including caveats", () => {
  const view = issueCards(
    issue(
      "编者说明\n\n1. 核对后的标题\n据作者报告，尚待验证。\n关注点：实验仅限特定环境。\n原文：https://example.org",
    ),
  );
  assert.equal(view.cards[0].title, "核对后的标题");
  assert.equal(view.cards[0].brief, "据作者报告，尚待验证。");
  assert.deepEqual(view.cards[0].detail, ["实验仅限特定环境。"]);
  assert.ok(!view.cards[0].detail.join("").includes(view.cards[0].brief));
  assert.deepEqual(view.intro, ["编者说明"]);
  assert.equal(view.cards[0].briefKind, "excerpt");
});
test("explicit short summaries and long reports stay separate", () => {
  const card = issueCards(
    issue(
      "1. 标题\n速读：AI 协助检查证明，结果仍需验证。\n这里保留更详细的报告。",
    ),
  ).cards[0];
  assert.equal(card.briefKind, "summary");
  assert.equal(card.brief, "AI 协助检查证明，结果仍需验证。");
  assert.deepEqual(card.detail, ["这里保留更详细的报告。"]);
});

test("removing an item keeps the remaining reviewed reports paired with their sources", () => {
  const data = issue(
    "1. 剩余第一条\n速读：第一条速读。\n详细一\n\n2. 剩余第二条\n速读：第二条速读。\n详细二",
  );
  data.items[0].position = 2;
  data.items.push({ id: 8, position: 4, snapshot: { title: "旧第二条" } });
  const view = issueCards(data);
  assert.equal(view.unstructuredBody, "");
  assert.deepEqual(
    view.cards.map((c) => [c.number, c.item.id, c.title]),
    [
      [1, 7, "剩余第一条"],
      [2, 8, "剩余第二条"],
    ],
  );
  assert.deepEqual(view.cards[1].detail, ["详细二"]);
});

test("legacy cards remove the overview while preserving additional findings and caveats", () => {
  const lead =
    "作者提出用小型形式化器将开放任务转为明确候选，再由固定的决策模型选择。";
  const card = issueCards(
    issue(
      `1. 研究\n${lead}摘要报告了CALVIN-D实验中的成功率与延迟；不同实验设置的数字不能混为一组比较。\n关注点：本文偏向决策建模，不应称其为数学定理证明成果。\n原文：https://arxiv.org/abs/2610.36595\n研究状态：预印本，未经同行评审。`,
    ),
  ).cards[0];
  assert.equal(card.brief, lead);
  assert.ok(!card.detail.join("").includes(lead));
  assert.match(card.detail.join(""), /CALVIN-D/);
  assert.match(card.detail.join(""), /不应称其/);
  assert.ok(Array.from(card.detail.join("")).length <= 150);
  assert.deepEqual(card.notes, ["研究状态：预印本，未经同行评审。"]);
  assert.equal(card.originalLinks.length, 1);
});

test("explicit repeated sentences are removed even when punctuation or spaces differ", () => {
  const card = issueCards(
    issue(
      "1. 研究\n速读：团队用 AI 检查形式化证明。\n团队用AI检查形式化证明！仅限指定公理。\n关注点：仅供编辑参考。",
    ),
  ).cards[0];
  assert.deepEqual(card.detail, ["仅限指定公理。"]);
});

test("long legacy reports stop at a complete sentence within 150 characters", () => {
  const card = issueCards(
    issue(
      `1. 研究\n速读：作者报告新方法。\n${"细".repeat(140)}。后续还有较长的实验设置说明。\n研究状态：预印本。`,
    ),
  ).cards[0];
  assert.equal(card.detail.join(""), "细".repeat(140) + "。");
  assert.equal(card.shortened, true);
  assert.deepEqual(card.notes, ["研究状态：预印本。"]);
});

test("legacy brief keeps the key fact with its attribution instead of just an introductory clause", () => {
  const card = issueCards(
    issue(
      `1. 研究\n据量子位报道，团队发布了证明检查框架，通过${"长".repeat(60)}。`,
    ),
  ).cards[0];
  assert.equal(card.brief, "据量子位报道，团队发布了证明检查框架。");
});

test("legacy brief uses a complete short clause instead of cutting it midway", () => {
  const card = issueCards(
    issue(
      `1. 研究\n公司发布了一个证明检查框架，通过${"长".repeat(60)}。\n关注点：需要核验适用条件。`,
    ),
  ).cards[0];
  assert.equal(card.brief, "公司发布了一个证明检查框架。");
  assert.ok(!card.detail.join("").includes("公司发布了一个证明检查框架"));
});
test("50-character limit includes punctuation and preserves Unicode characters", () => {
  assert.ok(Array.from(excerpt("研".repeat(100))).length <= 50);
  assert.equal(excerpt("短句。后文".repeat(30)), "短句。");
  assert.ok(!excerpt("😀".repeat(60)).includes("\ufffd"));
  const card = issueCards(
    issue("1. 标题\n速读：" + "长".repeat(51) + "\n已审核的短句。"),
  ).cards[0];
  assert.equal(card.brief, "已审核的短句。");
});
test("unstructured or mismatched edits remain available instead of exposing stale AI text", () => {
  const text = "这份周刊已整体改写，不能按旧条目替换。";
  const view = issueCards(issue(text));
  assert.equal(view.unstructuredBody, text);
  assert.deepEqual(view.cards[0].detail, []);
  assert.equal(
    issueCards(issue("2. 错位标题\n正文")).unstructuredBody,
    "2. 错位标题\n正文",
  );
});
test("the cutoff is shown once and never repeated in the handwritten intro", () => {
  const data=issue("本期截稿：周日。\n\n编辑手记\n\n1. 本周\n本期内容");
  data.coverage={note:"本期截稿：周日。"};
  assert.deepEqual(issueCards(data).intro,["编辑手记"]);
});
