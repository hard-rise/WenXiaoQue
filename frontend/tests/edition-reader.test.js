import { test } from "node:test";
import assert from "node:assert/strict";
import { createEditionReader } from "../src/edition-reader.js";

test("returning to a fresh edition reuses it; stale editions and forced refresh reload", async () => {
  let time = 0,
    calls = 0;
  const reader = createEditionReader(
    async (id) => ({ id, revision: ++calls }),
    { ttl: 60, now: () => time },
  );
  const first = await reader.open(1);
  await reader.open(2);
  assert.equal(await reader.open("1"), first);
  assert.equal(calls, 2);
  time = 61;
  assert.equal((await reader.open(1)).revision, 3);
  assert.equal((await reader.open(1, { force: true })).revision, 4);
});
test("rapid turns cancel older requests, even if the transport resolves after cancellation", async () => {
  const pending = [];
  const reader = createEditionReader(
    (id, { signal }) =>
      new Promise((resolve) => pending.push({ id, signal, resolve })),
  );
  const first = reader.open(1);
  const rejected = assert.rejects(first, { name: "AbortError" });
  const second = reader.open(2);
  assert.equal(pending[0].signal.aborted, true);
  pending[1].resolve({ id: 2 });
  assert.equal((await second).id, 2);
  pending[0].resolve({ id: 1 });
  await rejected;
  assert.equal(reader.peek(1), null);
  assert.equal(reader.peek(2).id, 2);
});
test("failures are retryable; evictions and leaving the reader free cached work", async () => {
  let attempts = 0;
  const reader = createEditionReader(
    async (id) => {
      if (++attempts === 1) throw new Error("offline");
      return { id };
    },
    { limit: 2 },
  );
  await assert.rejects(reader.open(1), /offline/);
  assert.equal((await reader.open(1)).id, 1);
  await reader.open(2);
  await reader.open(3);
  assert.equal(reader.peek(1), null);
  reader.clear();
  assert.equal(reader.peek(2), null);
  assert.equal(reader.peek(3), null);
});
