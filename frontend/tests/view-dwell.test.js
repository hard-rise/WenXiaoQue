import test from "node:test";
import assert from "node:assert/strict";
import { observeReading } from "../src/view-dwell.js";
function harness(send = async () => ({ view_count: 7 })) {
  let observe,
    visibility,
    next = 0,
    calls = 0,
    value;
  const timers = new Map(),
    element = {};
  const env = {
    document: {
      visibilityState: "visible",
      addEventListener(_, fn) {
        visibility = fn;
      },
      removeEventListener() {
        visibility = null;
      },
    },
    setTimeout(fn, delay) {
      assert.equal(delay, 2000);
      timers.set(++next, fn);
      return next;
    },
    clearTimeout(id) {
      timers.delete(id);
    },
    IntersectionObserver: class {
      constructor(fn) {
        observe = fn;
      }
      observe() {}
      disconnect() {
        observe = null;
      }
    },
  };
  const stop = observeReading(
    element,
    async () => {
      calls++;
      return send();
    },
    (count) => (value = count),
    env,
  );
  return {
    stop,
    env,
    get calls() {
      return calls;
    },
    get value() {
      return value;
    },
    get pending() {
      return timers.size;
    },
    ratio(r) {
      observe([
        { target: element, isIntersecting: r > 0, intersectionRatio: r },
      ]);
    },
    visibility(state) {
      env.document.visibilityState = state;
      visibility();
    },
    async tick() {
      const work = [...timers.values()];
      timers.clear();
      for (const fn of work) await fn();
    },
  };
}
test("counts only after a visible 40% card dwells, once per mount", async () => {
  const h = harness();
  assert.equal(h.pending, 0);
  h.ratio(0.39);
  assert.equal(h.pending, 0);
  h.ratio(0.5);
  assert.equal(h.pending, 1);
  await h.tick();
  assert.equal(h.value, 7);
  h.ratio(0);
  h.ratio(0.9);
  await h.tick();
  assert.equal(h.calls, 1);
  h.stop();
});
test("leaving viewport or backgrounding cancels the dwell", async () => {
  const h = harness();
  h.ratio(0.6);
  h.ratio(0);
  await h.tick();
  assert.equal(h.calls, 0);
  h.ratio(0.8);
  h.visibility("hidden");
  await h.tick();
  assert.equal(h.calls, 0);
  h.visibility("visible");
  await h.tick();
  assert.equal(h.calls, 1);
  h.stop();
});
test("unmount cancels pending counting, failures never invent views", async () => {
  const h = harness();
  h.ratio(0.9);
  h.stop();
  await h.tick();
  assert.equal(h.calls, 0);
  const bad = harness(async () => {
    throw new Error("offline");
  });
  bad.ratio(0.7);
  await bad.tick();
  assert.equal(bad.value, undefined);
  assert.equal(bad.calls, 1);
  bad.stop();
});
