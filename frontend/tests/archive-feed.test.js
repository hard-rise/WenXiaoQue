import test from "node:test";
import assert from "node:assert/strict";
import { createArchiveFeed } from "../src/archive-feed.js";

const pageData = (ids, next = true) => ({
  results: ids.map((id) => ({ id })),
  count: 4,
  next,
});
test("failed load-more retries the same page, keeping already loaded issues", async () => {
  const pages = [];
  let fail = true;
  const feed = createArchiveFeed(async ({ page }) => {
    pages.push(page);
    if (page === 2 && fail) {
      fail = false;
      throw new Error("offline");
    }
    return page === 1 ? pageData([8, 7]) : pageData([7, 6], false);
  });
  const first = await feed.load("math");
  await assert.rejects(feed.load("math", { append: true }), /offline/);
  assert.deepEqual(
    first.rows.map((x) => x.id),
    [8, 7],
  );
  const retried = await feed.load("math", { append: true });
  assert.deepEqual(pages, [1, 2, 2]);
  assert.deepEqual(
    retried.rows.map((x) => x.id),
    [8, 7, 6],
  );
  assert.equal(retried.next, false);
});
test("a late old topic response cannot replace the current topic or advance its page", async () => {
  const pending = [];
  const feed = createArchiveFeed(
    (args) => new Promise((resolve) => pending.push({ ...args, resolve })),
  );
  const old = feed.load("company");
  const fresh = feed.load("math");
  assert.equal(pending[0].signal.aborted, true);
  pending[1].resolve(pageData([6]));
  assert.equal((await fresh).topic, "math");
  pending[0].resolve(pageData([8]));
  assert.equal(await old, null);
  const more = feed.load("math", { append: true });
  assert.equal(pending[2].page, 2);
  pending[2].resolve(pageData([5], false));
  assert.deepEqual(
    (await more).rows.map((x) => x.id),
    [6, 5],
  );
});
test("leaving the archive cancels work and suppresses late errors", async () => {
  let reject, signal;
  const feed = createArchiveFeed((args) => {
    signal = args.signal;
    return new Promise((_, no) => {
      reject = no;
    });
  });
  const loading = feed.load("math");
  feed.cancel();
  reject(new Error("late failure"));
  assert.equal(await loading, null);
  assert.equal(signal.aborted, true);
});
