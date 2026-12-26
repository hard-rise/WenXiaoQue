import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { parse } from "vue/compiler-sfc";

test("Vue templates render source text without raw HTML directives", () => {
  const root = fileURLToPath(new URL("../src/", import.meta.url));
  const files = readdirSync(root, { recursive: true }).filter((file) =>
    file.endsWith(".vue"),
  );
  assert.ok(files.length > 0);
  for (const filename of files) {
    const code = readFileSync(join(root, filename), "utf8");
    const { descriptor, errors } = parse(code, { filename });
    assert.deepEqual(errors, [], filename);
    function visit(node) {
      for (const prop of node.props ?? []) {
        const rawHtml =
          (prop.name === "html" && prop.rawName?.startsWith("v-html")) ||
          (prop.name === "bind" && /^\.?inner-?html$/i.test(prop.arg?.content));
        assert.ok(!rawHtml, `${filename}:${prop.loc.start.line} use {{ text }} or v-text`);
      }
      for (const child of node.children ?? []) visit(child);
    }
    if (descriptor.template) visit(descriptor.template.ast);
  }
});
