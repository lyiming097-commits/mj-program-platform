import assert from "node:assert/strict";
import test from "node:test";
import { assertQuickCreatePlacement, createNodeWithDirectoryRetry } from "./taskQuickCreateRetry.js";

const tree = {
  treeScope: "person", treeUserId: "owner", treeViewId: "20",
  treeDepartmentId: "", projectionRootId: "scope-root:personal",
};
const workspace = {
  projectionRoots: [{ ...tree, id: tree.projectionRootId, canCreateCategory: true, canCreateTask: true }],
  categories: [{ ...tree, id: "1", canView: true, canManage: true, children: [] }],
  nodes: [{ ...tree, id: "2", taskId: "3", categoryId: "1", canCreateNode: true }],
  capabilities: { canCreatePersonalTask: true },
};
const placement = {
  createKind: "category", anchorKind: "task", anchorId: "2",
  payload: { ...tree, parentNodeId: "2", name: "保留草稿" },
};
const conflict = (code = "ORG_REVISION_CONFLICT") => Object.assign(new Error(code), { status: 409, code });
const context = { revision: "1", orgRevision: "1" };
const updatedContext = { revision: "2", orgRevision: "2" };

test("quick creation refreshes once, keeps its content and commits only once", async () => {
  const writes = [];
  let reads = 0;
  const result = await createNodeWithDirectoryRetry(async (value) => {
    writes.push({ payload: placement.payload, context: value });
    if (writes.length === 1) throw conflict();
    return { id: "created" };
  }, context, {
    shouldRetry: () => true,
    refreshContext: async () => { reads += 1; return updatedContext; },
  });
  assert.deepEqual(result, { id: "created" });
  assert.equal(reads, 1);
  assert.deepEqual(writes, [
    { payload: placement.payload, context },
    { payload: placement.payload, context: updatedContext },
  ]);
});

test("stops after a second organization conflict", async () => {
  let writes = 0;
  let reads = 0;
  await assert.rejects(createNodeWithDirectoryRetry(async () => {
    writes += 1;
    throw conflict();
  }, context, {
    shouldRetry: () => true,
    refreshContext: async () => { reads += 1; return updatedContext; },
  }), { code: "ORG_REVISION_CONFLICT" });
  assert.equal(writes, 2);
  assert.equal(reads, 1);
});

test("does not replay network errors, unrelated conflicts, or cancelled editors", async (t) => {
  for (const code of ["NETWORK_ERROR", "REVISION_CONFLICT", "ORG_REVISION_CONFLICT"]) {
    await t.test(code, async () => {
      let reads = 0;
      await assert.rejects(createNodeWithDirectoryRetry(async () => { throw conflict(code); }, context, {
        shouldRetry: () => code !== "ORG_REVISION_CONFLICT",
        refreshContext: async () => { reads += 1; return updatedContext; },
      }), { code });
      assert.equal(reads, 0);
    });
  }
});

test("does not retry after the session or view changes during refresh", async () => {
  let active = true;
  let writes = 0;
  await assert.rejects(createNodeWithDirectoryRetry(async () => {
    writes += 1;
    throw conflict();
  }, context, {
    shouldRetry: () => active,
    refreshContext: async () => { active = false; return updatedContext; },
  }), { code: "ORG_REVISION_CONFLICT" });
  assert.equal(writes, 1);
});

test("does not retry with missing revisions or a failed permission refresh", async (t) => {
  for (const refreshed of [null, {}, { revision: "2" }, { orgRevision: "2" }]) {
    await t.test(JSON.stringify(refreshed), async () => {
      let writes = 0;
      await assert.rejects(createNodeWithDirectoryRetry(async () => {
        writes += 1;
        throw conflict();
      }, context, {
        shouldRetry: () => true,
        refreshContext: async () => refreshed,
      }), { code: "ORG_REVISION_CONFLICT" });
      assert.equal(writes, 1);
    });
  }
});

test("validates task, text, personal root and department root creation", () => {
  assertQuickCreatePlacement(workspace, structuredClone(workspace), placement);
  assertQuickCreatePlacement(workspace, structuredClone(workspace), {
    createKind: "category", anchorKind: "category", anchorId: "1",
    payload: { ...tree, parentId: "1" },
  });
  assertQuickCreatePlacement(workspace, structuredClone(workspace), {
    createKind: "task", anchorKind: "map", anchorId: tree.projectionRootId,
    payload: { ...tree, originScope: "person" },
  });
  const departmentTree = {
    treeScope: "department", treeDepartmentId: "7", treeUserId: "", treeViewId: "",
    projectionRootId: "scope-root:department",
  };
  const departmentWorkspace = {
    projectionRoots: [{ ...departmentTree, treeDepartmentId: "", id: departmentTree.projectionRootId }],
    departmentRoots: [{ id: "7", canCreateCategory: true, canCreateTask: true }],
    capabilities: { canCreateDepartmentTask: true },
  };
  assertQuickCreatePlacement(departmentWorkspace, structuredClone(departmentWorkspace), {
    createKind: "task", anchorKind: "map", anchorId: "department-projection:7",
    payload: { ...departmentTree, originScope: "department" },
  });
});

test("rejects removed or moved anchors, moved ancestors, changed task identity and revoked permissions", async (t) => {
  const changes = {
    removed: (value) => { value.nodes = []; },
    moved: (value) => { value.nodes[0].categoryId = "4"; },
    ancestorMoved: (value) => { value.categories[0].parentId = "4"; },
    differentView: (value) => { value.nodes[0].treeViewId = "21"; },
    differentTask: (value) => { value.nodes[0].taskId = "4"; },
    readOnly: (value) => { value.nodes[0].canCreateNode = false; },
    missingPermission: (value) => { delete value.nodes[0].canCreateNode; },
    contextOnly: (value) => { value.nodes[0].projectionRole = "context"; },
    hiddenAncestor: (value) => { value.nodes[0].categoryHidden = true; },
  };
  for (const [name, change] of Object.entries(changes)) {
    await t.test(name, () => {
      const refreshed = structuredClone(workspace);
      change(refreshed);
      assert.throws(() => assertQuickCreatePlacement(workspace, refreshed, placement), {
        code: "QUICK_CREATE_TARGET_CHANGED",
      });
    });
  }
});

test("sibling creation validates the parent container and task creation capability", () => {
  const refreshed = structuredClone(workspace);
  refreshed.categories[0].canManage = false;
  assert.throws(() => assertQuickCreatePlacement(workspace, refreshed, {
    createKind: "category", anchorKind: "task", anchorId: "2",
    payload: { ...tree, parentId: "1", placement: "after", targetNodeId: "2" },
  }), { code: "QUICK_CREATE_TARGET_CHANGED" });
  refreshed.categories[0].canManage = true;
  refreshed.capabilities.canCreatePersonalTask = false;
  assert.throws(() => assertQuickCreatePlacement(workspace, refreshed, {
    createKind: "task", anchorKind: "category", anchorId: "1",
    payload: { ...tree, originScope: "person", categoryId: "1" },
  }), { code: "QUICK_CREATE_TARGET_CHANGED" });
});
