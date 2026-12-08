import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { softwareDefectMindMapContextActions } from "./software-defect-mind-map-context.js";

const activePath = [
  { id: 10, kind: "domain", active: true },
  { id: 11, kind: "directory", active: true },
];

function customNode(kind, values = {}) {
  const id = values.id || (kind === "domain" ? 10 : kind === "directory" ? 11 : 12);
  return {
    id: `custom:${id}`,
    kind,
    productSource: "custom",
    customScopeNodeId: id,
    effectiveActive: values.effectiveActive !== false,
    sourceNode: {
      id,
      parentId: kind === "domain" ? null : kind === "directory" ? 10 : 11,
      path: kind === "domain" ? activePath.slice(0, 1) : activePath,
      ...values.sourceNode,
    },
    ...values,
  };
}

const allPermissions = {
  canManageCatalog: true,
  canCreateSoftwareDefects: true,
  canAssignSoftwareDefect: true,
  treeActive: true,
};

test("software defect custom nodes append the matching delete action", () => {
  const cases = [
    ["domain", "删除产品域"],
    ["directory", "删除目录"],
    ["product", "删除产品"],
  ];
  for (const [kind, label] of cases) {
    const actions = softwareDefectMindMapContextActions(customNode(kind), allPermissions);
    assert.equal(actions.at(-1).id, "delete-node");
    assert.equal(actions.at(-1).label, label);
    assert.equal(actions.at(-1).kind, "delete");
  }
});

test("software defect delete is unavailable for roots, archive nodes, and users without management permission", () => {
  const root = { id: "custom-tree:7", kind: "root", productSource: "custom" };
  assert.deepEqual(
    softwareDefectMindMapContextActions(root, allPermissions).map((item) => item.id),
    ["edit-tree", "create-root-domain"],
  );
  assert.equal(
    softwareDefectMindMapContextActions(customNode("directory"), {
      ...allPermissions,
      canManageCatalog: false,
    }).some((item) => item.id === "delete-node"),
    false,
  );
  assert.equal(
    softwareDefectMindMapContextActions(
      { kind: "product", productSource: "archive" },
      allPermissions,
    ).some((item) => item.id === "delete-node"),
    false,
  );
});

test("software defect inactive custom nodes can still be sent to backend deletion validation", () => {
  const actions = softwareDefectMindMapContextActions(
    customNode("directory", { effectiveActive: false }),
    { ...allPermissions, canAssignSoftwareDefect: false },
  );
  assert.equal(actions.at(-1).id, "delete-node");
});

test("software defect context delete uses the shared confirmation flow and danger treatment", () => {
  const canvas = readFileSync(new URL("./SoftwareDefectMindMapCanvas.vue", import.meta.url), "utf8");
  const workspace = readFileSync(new URL("./SoftwareDefectCustomTreesWorkspace.vue", import.meta.url), "utf8");

  assert.match(canvas, /Trash2/);
  assert.match(canvas, /'is-danger-action': action\.id === 'delete-node'/);
  assert.match(canvas, /button\.is-danger-action[\s\S]*color: #b42318/);
  assert.match(canvas, /event\.key !== "ContextMenu"/);
  assert.match(canvas, /event\.shiftKey && event\.key === "F10"/);
  assert.match(workspace, /payload\.actionId === "delete-node"[\s\S]*requestRemoveNode\(node\)/);
  assert.match(workspace, /async function confirmPendingDelete\(\)[\s\S]*await deleteCustomProductNode\(action\.target\.id\)/);
  assert.match(workspace, /<UnsavedChangesDialog\s+:open="Boolean\(pendingDelete\)"[\s\S]*:busy="saving"[\s\S]*@cancel="cancelPendingDelete"[\s\S]*@confirm="confirmPendingDelete"/);
});
