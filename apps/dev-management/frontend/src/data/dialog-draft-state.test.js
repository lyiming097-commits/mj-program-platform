import assert from "node:assert/strict";
import test from "node:test";

import { dialogDraftSnapshot, sortedDialogIds } from "./dialog-draft-state.js";

test("dialog draft snapshots normalize keys, edge whitespace and undefined values", () => {
  assert.equal(
    dialogDraftSnapshot({ title: " 需求 ", owner: undefined, nested: { b: 2, a: 1 } }),
    dialogDraftSnapshot({ nested: { a: 1, b: 2 }, owner: null, title: "需求" }),
  );
});

test("dialog selection ids ignore order, blanks and duplicates", () => {
  assert.deepEqual(sortedDialogIds([3, "1", 3, "", null, " 2 "]), ["1", "2", "3"]);
});
