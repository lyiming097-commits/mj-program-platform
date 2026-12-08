import assert from "node:assert/strict";
import test from "node:test";
import { personalFallbackRole, withoutAutomaticMemoBranches } from "./taskPersonalFallback.js";

test("fallback uses creation origin, never assignee or current private arrangement", () => {
  for (const sourceScope of ["company", "department", "person"]) {
    for (const assigneeUserId of ["", "me", "other"]) {
      const task = { id: "1", isTask: true, createdByUserId: "me", assigneeUserId, sourceScope };
      assert.equal(personalFallbackRole(task, "me"), "external-created");
      assert.equal(personalFallbackRole({ ...task, personalWorkOwnerId: "me" }, "me"), "");
      for (const extra of [{ isDeleted: true }, { isTask: false }, { sourceViewKey: "memo" },
        { canViewDetails: false }, { detailsRedacted: true }]) {
        assert.equal(personalFallbackRole({ ...task, ...extra }, "me"), "");
      }
    }
  }
  assert.equal(personalFallbackRole({ createdByUserId: "other", assigneeUserId: "me" }, "me"), "incoming");
  assert.equal(personalFallbackRole({ createdByUserId: "other", assigneeUserId: "other" }, "me"), "");
});

test("manual memo omits automatic branches by role without changing data or same-name labels", () => {
  const manual = { id: "manual", title: "他人交办我的", children: [{ id: "manually-arranged-task" }] };
  const tree = { id: "tree", children: [{ id: "plan", children: [{ id: "planned-reference" }] },
    { id: "memo", timelineMemoRoot: true, children: [manual,
      { id: "a", timelineDefaultRole: "incoming", title: "已改名", children: [{ id: "auto-task" }] },
      { id: "folder", children: [{ id: "b", defaultRole: "external-created", children: [{ id: "auto-own" }] }] },
    ] }] };
  const saved = structuredClone(tree);
  const result = withoutAutomaticMemoBranches(tree);
  assert.equal(result.children[0], tree.children[0]);
  assert.equal(result.children[1].children[0], manual);
  assert.deepEqual(result.children[1].children.map(node => node.id), ["manual", "folder"]);
  assert.deepEqual(result.children[1].children[1].children, []);
  assert.deepEqual(tree, saved);
  assert.equal(withoutAutomaticMemoBranches(result), result, "unchanged projections reuse their structure");
  const empty = withoutAutomaticMemoBranches({ id: "scope-root:memo", children: [tree.children[1].children[1]] });
  assert.deepEqual(empty.children, []);
});
