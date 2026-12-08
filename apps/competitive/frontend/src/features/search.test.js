import assert from "node:assert/strict";
import test from "node:test";

import { matchesSearch, normalizeSearchText, pinyinInitials } from "./search.js";

test("normalizes full-width characters and letter case", () => {
  assert.equal(normalizeSearchText("  ＡBC  "), "abc");
});

test("matches substrings while ignoring whitespace", () => {
  assert.equal(matchesSearch("杭 州", "华东 / 杭州"), true);
  assert.equal(matchesSearch("pro max", "Projector ProMax"), true);
});

test("matches Chinese text by pinyin initials", () => {
  assert.equal(pinyinInitials("华东杭州"), "hdhz");
  assert.equal(matchesSearch("hz", "华东 / 杭州"), true);
});

test("does not match unrelated values", () => {
  assert.equal(matchesSearch("成都", ["华东", "杭州"]), false);
});
