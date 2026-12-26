import assert from "node:assert/strict";
import test from "node:test";
import { frontPage } from "../src/front-page.js";
import { describeDelivery, previewPublication } from "../src/publication.js";

test("stale responses never replace the current front page", async () => {
  const seen = [];
  let resolve,
    next = 0;
  const page = frontPage(
    async (path) =>
      path === "/issues/" ? { results: [++next] } : { edition: next },
    () =>
      next
        ? ["new"]
        : new Promise((done) => {
            resolve = done;
          }),
    (value) => seen.push(value),
    assert.fail,
  );
  const first = page.refresh();
  await page.refresh();
  resolve(["old"]);
  await first;
  assert.deepEqual(seen, [{ sections: ["new"], issues: [2], edition: 2 }]);
});

test("offline retry and unmount preserve the last complete result", async () => {
  const seen = [],
    errors = [];
  let offline = false;
  const page = frontPage(
    async (path) => {
      if (offline) throw new Error("offline");
      return path === "/issues/" ? { results: [1] } : { edition: 1 };
    },
    async () => [],
    (x) => seen.push(x),
    (e) => errors.push(e),
  );
  await page.refresh();
  offline = true;
  await page.refresh();
  const pending = page.refresh();
  page.cancel();
  await pending;
  assert.equal(seen.length, 1);
  assert.deepEqual(errors, ["offline"]);
});

test("preview sends ids only and distinguishes readers from messages", async () => {
  for (const ids of [[4], [4, 5]]) {
    await previewPublication((path, config) => {
      assert.equal(path, "/admin/issues/batch-publish/");
      assert.deepEqual(config.body, { ids });
    }, ids);
  }
  assert.match(
    describeDelivery({ smtp: true, readers: 1, emails: 2 }),
    /1 位读者安排 2 封/,
  );
  assert.match(describeDelivery({ smtp: false }), /模拟/);
});
test("a failed gallery refresh retains the whole earlier edition", async () => {
  const seen = [],
    errors = [];
  let fail = false;
  const page = frontPage(
    async (path) => {
      if (path === "/issues/") return { results: fail ? [2] : [1] };
      if (fail) throw new Error("精选未更新");
      return { edition: 1 };
    },
    async () => [],
    (value) => seen.push(value),
    (err) => errors.push(err),
  );
  await page.refresh();
  fail = true;
  await page.refresh();
  assert.equal(seen.length, 1);
  assert.deepEqual(errors, ["精选未更新"]);
});
