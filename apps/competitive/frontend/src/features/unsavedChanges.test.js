import assert from "node:assert/strict";
import test from "node:test";

import { fileSnapshot, stableSnapshot } from "./unsavedChanges.js";

test("stableSnapshot ignores object key order", () => {
  assert.equal(
    stableSnapshot({ name: "竞品", nested: { b: 2, a: 1 } }),
    stableSnapshot({ nested: { a: 1, b: 2 }, name: "竞品" }),
  );
});

test("stableSnapshot preserves array order", () => {
  assert.notEqual(stableSnapshot(["a", "b"]), stableSnapshot(["b", "a"]));
});

test("fileSnapshot keeps only stable file metadata", () => {
  assert.deepEqual(
    fileSnapshot({ name: "photo.jpg", type: "image/jpeg", size: 128, lastModified: 42 }),
    { name: "photo.jpg", type: "image/jpeg", size: 128, lastModified: 42 },
  );
});
