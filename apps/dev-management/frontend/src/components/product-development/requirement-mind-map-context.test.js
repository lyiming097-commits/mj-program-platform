import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  requirementMindMapContextActions,
  resolveCustomProductContextTarget,
} from "./requirement-mind-map-context.js";

const activePath = [
  { id: 10, kind: "domain", active: true },
  { id: 11, kind: "directory", active: true },
];

function customNode(kind, values = {}) {
  const id = values.id || (kind === "domain" ? 10 : 11);
  return {
    id: `custom:${id}`,
    kind,
    productSource: "custom",
    customScopeNodeId: id,
    effectiveActive: values.effectiveActive !== false,
    sourceNode: {
      id,
      parentId: kind === "domain" ? null : 10,
      path: kind === "domain" ? activePath.slice(0, 1) : activePath,
      ...values.sourceNode,
    },
    ...values,
  };
}

const allPermissions = {
  canManageCatalog: true,
  canCreateRequirements: true,
  canAssignRequirement: true,
  treeActive: true,
};

test("custom product nodes expose only the planned context actions", () => {
  assert.deepEqual(
    requirementMindMapContextActions(customNode("domain"), allPermissions).map((item) => item.id),
    ["edit-node", "create-sibling-domain", "create-child-directory", "create-child-product", "create-requirement", "delete-node"],
  );
  assert.deepEqual(
    requirementMindMapContextActions(customNode("directory"), allPermissions).map((item) => item.id),
    ["edit-node", "create-sibling-directory", "create-sibling-product", "create-child-directory", "create-child-product", "create-requirement", "delete-node"],
  );
  assert.deepEqual(
    requirementMindMapContextActions(customNode("product"), allPermissions).map((item) => item.id),
    ["edit-node", "create-sibling-directory", "create-sibling-product", "create-requirement", "delete-node"],
  );
  assert.equal(requirementMindMapContextActions(customNode("domain"), allPermissions)[0].label, "编辑产品域");
  assert.equal(requirementMindMapContextActions(customNode("directory"), allPermissions)[0].label, "编辑目录");
  assert.equal(requirementMindMapContextActions(customNode("product"), allPermissions)[0].label, "编辑产品");
  assert.equal(requirementMindMapContextActions(customNode("domain"), allPermissions).at(-1).label, "删除产品域");
  assert.equal(requirementMindMapContextActions(customNode("directory"), allPermissions).at(-1).label, "删除目录");
  assert.equal(requirementMindMapContextActions(customNode("product"), allPermissions).at(-1).label, "删除产品");
});

test("custom tree roots expose editing and active roots can create their first domain", () => {
  const root = { id: "custom-tree:7", kind: "root", productSource: "custom" };
  assert.deepEqual(
    requirementMindMapContextActions(root, allPermissions).map((item) => item.id),
    ["edit-tree", "create-root-domain"],
  );
  assert.deepEqual(
    requirementMindMapContextActions(root, { ...allPermissions, treeActive: false }).map((item) => item.id),
    ["edit-tree"],
  );
  assert.deepEqual(requirementMindMapContextActions(root, { ...allPermissions, canManageCatalog: false }), []);
});

test("archive nodes only expose requirement creation and roots stay native", () => {
  const options = { canCreateRequirements: true, canAssignRequirement: true };
  assert.deepEqual(
    requirementMindMapContextActions({ kind: "category-a", productSource: "archive" }, options).map((item) => item.id),
    ["create-requirement"],
  );
  assert.deepEqual(
    requirementMindMapContextActions({ kind: "product", productSource: "archive" }, options).map((item) => item.id),
    ["create-requirement"],
  );
  assert.deepEqual(requirementMindMapContextActions({ kind: "root" }, options), []);
  assert.deepEqual(requirementMindMapContextActions({ kind: "requirement" }, options), []);
});

test("product nodes append comments without changing existing action order", () => {
  assert.deepEqual(
    requirementMindMapContextActions(customNode("product"), {
      ...allPermissions,
      canComment: true,
    }).map((item) => item.id),
    ["edit-node", "create-sibling-directory", "create-sibling-product", "create-requirement", "add-product-comment", "delete-node"],
  );
  assert.deepEqual(
    requirementMindMapContextActions(
      { kind: "product", productSource: "archive" },
      { canCreateRequirements: false, canAssignRequirement: false, canComment: true },
    ).map((item) => item.id),
    ["add-product-comment"],
  );
  assert.deepEqual(
    requirementMindMapContextActions(
      { kind: "category-b", productSource: "archive" },
      { canComment: true },
    ),
    [],
  );
  assert.equal(
    requirementMindMapContextActions(
      { kind: "product", productSource: "archive" },
      { canComment: true },
    ).find((item) => item.id === "add-product-comment")?.label,
    "查看留言",
  );
});

test("permissions and inactive custom paths filter non-executable actions", () => {
  const inactiveNode = customNode("directory", { effectiveActive: false });
  assert.deepEqual(
    requirementMindMapContextActions(inactiveNode, {
      ...allPermissions,
      canAssignRequirement: false,
    }).map((item) => item.id),
    ["edit-node", "create-sibling-directory", "create-sibling-product", "delete-node"],
  );

  const inactiveParent = customNode("directory", {
    effectiveActive: false,
    sourceNode: {
      id: 11,
      parentId: 10,
      path: [{ id: 10, kind: "domain", active: false }, { id: 11, kind: "directory", active: true }],
    },
  });
  assert.deepEqual(
    requirementMindMapContextActions(inactiveParent, allPermissions).map((item) => item.id),
    ["edit-node", "delete-node"],
  );
  assert.deepEqual(requirementMindMapContextActions(customNode("directory"), {
    ...allPermissions,
    treeActive: false,
  }).map((item) => item.id), ["edit-node", "delete-node"]);
  assert.deepEqual(
    requirementMindMapContextActions(customNode("product"), {
      ...allPermissions,
      canManageCatalog: false,
    }).map((item) => item.id),
    ["create-requirement"],
  );
});

test("custom context placements resolve sibling and child parents", () => {
  const directory = customNode("directory");
  assert.deepEqual(resolveCustomProductContextTarget("create-sibling-product", directory), {
    kind: "product", parentId: 10, expandNodeId: "custom:10",
  });
  assert.deepEqual(resolveCustomProductContextTarget("create-child-directory", directory), {
    kind: "directory", parentId: 11, expandNodeId: "custom:11",
  });
  assert.deepEqual(resolveCustomProductContextTarget("create-sibling-domain", customNode("domain")), {
    kind: "domain", parentId: null, expandNodeId: "",
  });
  assert.deepEqual(resolveCustomProductContextTarget("create-root-domain", {
    id: "custom-tree:7", kind: "root", productSource: "custom",
  }), {
    kind: "domain", parentId: null, expandNodeId: "",
  });
  assert.equal(resolveCustomProductContextTarget("edit-node", directory), null);
  assert.equal(resolveCustomProductContextTarget("create-child-product", customNode("product")), null);
});

test("mind map context menu keeps native fallback and keyboard access", () => {
  const canvas = readFileSync(new URL("./RequirementMindMapCanvas.vue", import.meta.url), "utf8");
  const board = readFileSync(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
  const customWorkspace = readFileSync(new URL("./CustomProductTreesWorkspace.vue", import.meta.url), "utf8");

  assert.match(canvas, /@contextmenu="openNodeContextMenu\(data, \$event\)"/);
  assert.doesNotMatch(canvas, /@contextmenu\.(?:prevent|stop)="openNodeContextMenu/);
  assert.match(canvas, /role="menu"/);
  assert.match(canvas, /role="menuitem"/);
  assert.match(canvas, /event\.key !== "ContextMenu"/);
  assert.match(canvas, /event\.shiftKey && event\.key === "F10"/);
  assert.match(canvas, /\["ArrowDown", "ArrowUp", "Home", "End"\]/);
  assert.match(canvas, /contextActions\.length[\s\S]*event\.preventDefault\(\)/);
  assert.match(board, /@context-action="handleRequirementMindMapContextAction"/);
  assert.match(customWorkspace, /@context-action="handleContextAction"/);
  assert.match(customWorkspace, /payload\.actionId === "edit-tree"/);
  assert.match(customWorkspace, /payload\.actionId === "edit-node"/);
  assert.match(customWorkspace, /payload\.actionId === "delete-node"[\s\S]*requestRemoveNode\(node\)/);
  assert.match(customWorkspace, /node\.kind === "root"/);
  assert.match(canvas, /Trash2/);
  assert.match(canvas, /'is-danger-action': action\.id === 'delete-node'/);
  const menuStyles = readFileSync(new URL("./product-catalog-context-menu.css", import.meta.url), "utf8");
  assert.match(canvas, /import "\.\/product-catalog-context-menu\.css"/);
  assert.match(canvas, /class="requirement-map-context-menu product-catalog-context-menu"/);
  assert.match(menuStyles, /button\.is-danger-action[\s\S]*color: #b42318/);
  assert.match(canvas, /#node-catalog-root[\s\S]*@contextmenu="openNodeContextMenu\(data, \$event\)"/);
  assert.match(customWorkspace, /"create-requirement"/);
});
