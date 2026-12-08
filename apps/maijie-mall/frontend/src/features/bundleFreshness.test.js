import assert from "node:assert/strict";
import test from "node:test";

import {
  findBundlePathInHtml,
  findLoadedBundlePath,
} from "./bundleFreshness.js";

const PAGE_URL = "https://platform.example.com/maijie-mall/mall";

test("findLoadedBundlePath returns the running Mall entry bundle", () => {
  const scripts = [
    { src: "https://platform.example.com/maijie-mall/assets/vendor-example.js" },
    { src: "https://platform.example.com/maijie-mall/assets/index-current123.js" },
  ];

  assert.equal(
    findLoadedBundlePath(scripts, PAGE_URL),
    "/maijie-mall/assets/index-current123.js",
  );
});

test("findLoadedBundlePath ignores development and unrelated scripts", () => {
  assert.equal(findLoadedBundlePath([
    { src: "https://platform.example.com/maijie-mall/src/main.js" },
    { src: "https://platform.example.com/feedback/assets/index-other.js" },
  ], PAGE_URL), "");
});

test("findBundlePathInHtml reads only the Mall entry bundle", () => {
  const html = `
    <script type="module" src="/maijie-mall/assets/index-next456.js"></script>
    <link rel="stylesheet" href="/maijie-mall/assets/index-style789.css">
  `;

  assert.equal(
    findBundlePathInHtml(html, PAGE_URL),
    "/maijie-mall/assets/index-next456.js",
  );
  assert.equal(findBundlePathInHtml("<html></html>", PAGE_URL), "");
});
