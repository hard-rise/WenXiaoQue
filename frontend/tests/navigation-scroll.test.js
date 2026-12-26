import test from "node:test";
import assert from "node:assert/strict";
import { navigationScroll } from "../src/navigation-scroll.js";
const route = (path, query = {}, hash = "") => ({ path, query, hash });
test("search and category filters keep the current position; pagination starts at top", () => {
  for (const path of ["/archive", "/me/favorites"]) {
    assert.equal(
      navigationScroll(route(path, { q: "proof", field: "math" }), route(path)),
      false,
    );
    assert.deepEqual(
      navigationScroll(route(path, { page: "2" }), route(path)),
      { top: 0 },
    );
  }
});
test("reader owns its anchors while normal page entries and browser history still work", () => {
  const saved = { left: 0, top: 540 };
  assert.equal(
    navigationScroll(route("/read"), route("/archive"), saved),
    saved,
  );
  assert.equal(
    navigationScroll(
      route("/read", { issue: "6" }, "#item-13"),
      route("/me/favorites"),
    ),
    false,
  );
  assert.equal(
    navigationScroll(
      route("/read", { issue: "7" }),
      route("/read", { issue: "6" }),
    ),
    false,
  );
  assert.deepEqual(navigationScroll(route("/read"), route("/archive")), {
    top: 0,
  });
  assert.deepEqual(navigationScroll(route("/archive"), route("/")), { top: 0 });
});
