import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { installDesktopLayout } from "./desktop-layout.js";

function fakeDocument(initial) {
  const values = new Map(initial == null ? [] : [["data-platform-layout", initial]]);
  return { documentElement: { getAttribute: key => values.get(key) ?? null, setAttribute: (key, value) => values.set(key, value), removeAttribute: key => values.delete(key) } };
}

test("desktop document policy reaches body portals and restores the previous owner", () => {
  for (const previous of [null, "standard"]) {
    const document = fakeDocument(previous);
    const restore = installDesktopLayout(document);
    assert.equal(document.documentElement.getAttribute("data-platform-layout"), "desktop");
    restore();
    assert.equal(document.documentElement.getAttribute("data-platform-layout"), previous);
  }
  const document = fakeDocument(null), restore = installDesktopLayout(document);
  document.documentElement.setAttribute("data-platform-layout", "other-owner");
  restore();
  assert.equal(document.documentElement.getAttribute("data-platform-layout"), "other-owner");
});

test("desktop canvas and overflow layers have an explicit shared layout policy", () => {
  const app = readFileSync(new URL("../App.vue", import.meta.url), "utf8");
  const styles = readFileSync(new URL("../styles.css", import.meta.url), "utf8");
  assert.match(app, /onBeforeUnmount\(restoreLayoutPolicy\)/);
  assert.doesNotMatch(app, /mobileMenu|app-mobile|matchMedia|数据统计请在桌面端查看/);
  assert.match(styles, /--platform-layout-min-width:\s*1024px/);
  assert.match(styles, /overflow: auto;[\s\S]*align-items: safe center/);
  assert.match(app, /resolvePage\(window.location.pathname\) === "main-permissions"/);
});
