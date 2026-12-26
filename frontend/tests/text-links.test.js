import test from "node:test";
import assert from "node:assert/strict";
import { linkifyText } from "../src/text-links.js";

test("article URLs retain queries and fragments while prose remains unchanged", () => {
  const text = "原文：https://example.org/paper?id=7&lang=zh#results";
  const parts = linkifyText(text);
  assert.equal(parts.map((part) => part.text).join(""), text);
  assert.deepEqual(
    parts.filter((part) => part.href),
    [
      {
        text: "https://example.org/paper?id=7&lang=zh#results",
        href: "https://example.org/paper?id=7&lang=zh#results",
      },
    ],
  );
});

test("Chinese punctuation and enclosing English brackets stay outside links", () => {
  const text = "参考（https://example.org/a），以及 (http://example.org/b).";
  const parts = linkifyText(text);
  assert.equal(parts.map((part) => part.text).join(""), text);
  assert.deepEqual(
    parts.filter((part) => part.href).map((part) => part.text),
    ["https://example.org/a", "http://example.org/b"],
  );
});

test("balanced parentheses inside a URL are preserved", () => {
  const text = "https://en.wikipedia.org/wiki/AI_(disambiguation).";
  assert.equal(
    linkifyText(text)[0].href,
    "https://en.wikipedia.org/wiki/AI_(disambiguation)",
  );
});

test("unsupported schemes, malformed URLs and credentials do not become links", () => {
  for (const text of [
    "javascript:alert(1)",
    "data:text/html,test",
    "https://",
    "https://user:secret@example.org/",
  ]) {
    assert.deepEqual(linkifyText(text), [{ text }]);
  }
});

test("HTML-looking text is preserved as literal text, not markup", () => {
  const text =
    '<script>alert(1)</script> https://example.org/ <img onerror="alert(2)">';
  const parts = linkifyText(text);
  assert.equal(parts.map((part) => part.text).join(""), text);
  assert.equal(parts.filter((part) => part.href).length, 1);
});
