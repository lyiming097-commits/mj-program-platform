import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";

import {
  BRANCH_ENTRY_HEIGHT,
  BRANCH_ENTRY_VERTICAL_GAP,
  BRANCH_HORIZONTAL_GAP,
  BRANCH_TREE_VERTICAL_CLEARANCE,
  buildVersionTree,
  compareVersionChronology,
  descendantsOf,
  VERSION_NODE_HEIGHT,
  VERSION_VERTICAL_GAP,
} from "./version-tree-layout.js";
import {
  adjustBranchVersionCount,
  reuseEqualVersionCollection,
  shouldRevealVersionTreeAddition,
  upsertVersionEntity,
} from "./version-state.js";

const mainBranch = { id: 1, name: "稳定主干", branchType: "main", status: "active" };

function version(id, branchId, date) {
  return { id, branchId, date, version: `V${id}` };
}

function nodeCenterY(node) {
  const height = node.data.kind === "version" ? VERSION_NODE_HEIGHT : BRANCH_ENTRY_HEIGHT;
  return node.position.y + height / 2;
}

function branchBounds(nodes, branchId) {
  return nodes
    .filter((node) => Number(node.data.branch?.id) === Number(branchId))
    .reduce((bounds, node) => {
      const height = node.data.kind === "version" ? VERSION_NODE_HEIGHT : BRANCH_ENTRY_HEIGHT;
      return {
        minY: Math.min(bounds.minY, node.position.y),
        maxY: Math.max(bounds.maxY, node.position.y + height),
      };
    }, { minY: Number.POSITIVE_INFINITY, maxY: Number.NEGATIVE_INFINITY });
}

function assertLanesDoNotOverlap(nodes) {
  const lanes = new Map();
  nodes.forEach((node) => {
    if (!lanes.has(node.position.x)) lanes.set(node.position.x, []);
    lanes.get(node.position.x).push(node);
  });
  lanes.forEach((laneNodes) => {
    const ordered = [...laneNodes].sort((left, right) => left.position.y - right.position.y);
    ordered.slice(1).forEach((node, index) => {
      const previous = ordered[index];
      const previousHeight = previous.data.kind === "version" ? VERSION_NODE_HEIGHT : BRANCH_ENTRY_HEIGHT;
      assert(previous.position.y + previousHeight + BRANCH_TREE_VERTICAL_CLEARANCE <= node.position.y);
    });
  });
}

test("主干版本按时间由上至下布局", () => {
  const result = buildVersionTree({
    mainBranch,
    versions: [version(12, 1, "2026-03-01"), version(10, 1, "2026-01-01"), version(11, 1, "2026-02-01")],
  });
  const positions = Object.fromEntries(result.nodes.map((node) => [node.id, node.position]));

  assert.equal(positions["version-10"].y, 0);
  assert.equal(positions["version-11"].y, VERSION_VERTICAL_GAP);
  assert.equal(positions["version-12"].y, VERSION_VERTICAL_GAP * 2);
  assert.equal(result.latestNodeId, "version-12");
  assert.deepEqual(result.edges.map((edge) => [edge.source, edge.target]), [
    ["version-10", "version-11"],
    ["version-11", "version-12"],
  ]);
  assert(result.edges.every((edge) => edge.type === "bezier"));
  assert(result.edges.every((edge) => edge.curvature === 0.34));
});

test("同一来源版本的多个子分支在父版本两侧展开", () => {
  const branches = [
    { id: 2, parentBranchId: 1, name: "客户 A", branchType: "iterating", status: "active", baseVersionId: 10 },
    { id: 3, parentBranchId: 1, name: "客户 B", branchType: "iterating", status: "active", baseVersionId: 10 },
  ];
  const result = buildVersionTree({ mainBranch, branches, versions: [version(10, 1, "2026-01-01")] });
  const entries = result.nodes.filter((node) => node.data.kind === "branch-entry");

  assert.deepEqual(entries.map((node) => node.position.x).sort((a, b) => a - b), [
    -BRANCH_HORIZONTAL_GAP,
    BRANCH_HORIZONTAL_GAP,
  ]);
  assert.equal(result.edges.filter((edge) => edge.id.startsWith("branch-source-")).length, 2);
});

test("单个派生分支与来源版本中线严格对齐", () => {
  const branch = { id: 2, parentBranchId: 1, name: "单分支", branchType: "iterating", status: "active", baseVersionId: 10 };
  const result = buildVersionTree({ mainBranch, branches: [branch], versions: [version(10, 1, "2026-01-01")] });
  const source = result.nodes.find((node) => node.id === "version-10");
  const entry = result.nodes.find((node) => node.id === "branch-2-entry");

  assert.equal(nodeCenterY(entry), nodeCenterY(source));
});

test("同源奇偶分支入口围绕来源版本上下对称", () => {
  const branches = Array.from({ length: 5 }, (_, index) => ({
    id: index + 2,
    parentBranchId: 1,
    name: `分支 ${index + 1}`,
    branchType: "iterating",
    status: "active",
    baseVersionId: 10,
    createdAt: `2026-01-0${index + 1}`,
  }));
  const result = buildVersionTree({ mainBranch, branches, versions: [version(10, 1, "2026-01-01")] });
  const source = result.nodes.find((node) => node.id === "version-10");
  const sourceCenter = nodeCenterY(source);
  const entryOffsets = (side) => result.nodes
    .filter((node) => node.data.kind === "branch-entry" && node.data.side === side)
    .map((node) => nodeCenterY(node) - sourceCenter)
    .sort((left, right) => left - right);

  assert.deepEqual(entryOffsets("right"), [-BRANCH_ENTRY_VERTICAL_GAP, 0, BRANCH_ENTRY_VERTICAL_GAP]);
  assert.deepEqual(entryOffsets("left"), [-BRANCH_ENTRY_VERTICAL_GAP / 2, BRANCH_ENTRY_VERTICAL_GAP / 2]);
});

test("主干画板只渲染主干版本和直接派生的一级分支入口", () => {
  const branches = [
    { id: 2, parentBranchId: 1, name: "一级", branchType: "iterating", status: "active", baseVersionId: 10 },
    { id: 3, parentBranchId: 2, name: "二级", branchType: "iterating", status: "active", baseVersionId: 20 },
  ];
  const result = buildVersionTree({
    mainBranch,
    branches,
    versions: [version(10, 1, "2026-01-01"), version(20, 2, "2026-02-01"), version(30, 3, "2026-03-01")],
  });

  assert.equal(result.nodes.find((node) => node.id === "branch-2-entry").position.x, BRANCH_HORIZONTAL_GAP);
  assert.equal(result.nodes.find((node) => node.id === "branch-2-entry").data.versionCount, 1);
  assert.equal(result.nodes.some((node) => node.id === "branch-3-entry"), false);
  assert.equal(result.nodes.some((node) => node.id === "version-20"), false);
  assert.equal(result.nodes.some((node) => node.id === "version-30"), false);
  assert.equal(result.branchCount, 1);
  assert.deepEqual(descendantsOf(mainBranch, branches).map((branch) => branch.id), [2, 3]);
});

test("分支画板只按时间渲染当前分支的版本链", () => {
  const currentBranch = {
    id: 2,
    parentBranchId: 1,
    name: "交付分支",
    branchType: "iterating",
    status: "active",
    baseVersionId: 10,
  };
  const result = buildVersionTree({
    mainBranch,
    currentBranch,
    viewMode: "branch",
    branches: [
      currentBranch,
      { id: 3, parentBranchId: 2, name: "二级", branchType: "iterating", status: "active", baseVersionId: 21 },
    ],
    versions: [
      version(10, 1, "2026-01-01"),
      version(21, 2, "2026-03-01"),
      version(20, 2, "2026-02-01"),
      version(30, 3, "2026-04-01"),
    ],
  });

  assert.deepEqual(result.nodes.map((node) => node.id), ["version-20", "version-21"]);
  assert.deepEqual(result.nodes.map((node) => node.position.y), [0, VERSION_VERTICAL_GAP]);
  assert.deepEqual(result.edges.map((edge) => [edge.source, edge.target]), [["version-20", "version-21"]]);
  assert(result.edges.every((edge) => edge.type === "bezier" && edge.curvature === 0.34));
  assert.equal(result.latestNodeId, "version-21");
  assert.equal(result.branchCount, 0);
});

test("不迭代分支生成终止节点且不生成版本节点", () => {
  const frozen = { id: 4, parentBranchId: 1, name: "交付基线", branchType: "frozen", status: "active", baseVersionId: 10 };
  const result = buildVersionTree({ mainBranch, branches: [frozen], versions: [version(10, 1, "2026-01-01")] });
  const node = result.nodes.find((item) => item.id === "branch-4-frozen");

  assert.equal(node.data.kind, "frozen-branch");
  assert.equal(node.data.sourceVersion.id, 10);
  assert.equal(result.nodes.filter((item) => item.data.branch?.id === 4).length, 1);
  assert.equal(result.edges.find((edge) => edge.id === "branch-source-4").style.strokeDasharray, "7 5");
});

test("日期相同时按创建时间和 ID 保持稳定顺序", () => {
  const values = [
    { id: 3, date: "2026-01-01", createdAt: "2026-01-01T09:00:00Z" },
    { id: 2, date: "2026-01-01", createdAt: "2026-01-01T08:00:00Z" },
    { id: 1, date: "2026-01-01", createdAt: "2026-01-01T08:00:00Z" },
  ];
  assert.deepEqual(values.sort(compareVersionChronology).map((item) => item.id), [1, 2, 3]);
});

test("持久化坐标仅在数值有效时覆盖布局", () => {
  const result = buildVersionTree({
    mainBranch,
    versions: [version(10, 1, "2026-01-01")],
    nodePositions: { "version-10": { x: 420, y: 128 } },
  });
  const fallback = buildVersionTree({
    mainBranch,
    versions: [version(10, 1, "2026-01-01")],
    nodePositions: { "version-10": { x: "invalid", y: null } },
  });

  assert.deepEqual(result.nodes[0].position, { x: 420, y: 128 });
  assert.deepEqual(fallback.nodes[0].position, { x: 0, y: 0 });
});

test("同侧多分支自动布局保持稳定且不会重叠", () => {
  const versions = [
    version(10, 1, "2026-01-01"),
    version(11, 1, "2026-02-01"),
    version(20, 2, "2026-01-15"),
  ];
  const branches = [
    { id: 4, parentBranchId: 1, name: "右侧二", branchType: "iterating", status: "active", baseVersionId: 11, createdAt: "2026-01-03" },
    { id: 2, parentBranchId: 1, name: "右侧一", branchType: "iterating", status: "active", baseVersionId: 10, createdAt: "2026-01-01" },
    { id: 3, parentBranchId: 1, name: "左侧一", branchType: "iterating", status: "active", baseVersionId: 10, createdAt: "2026-01-02" },
  ];
  const first = buildVersionTree({ mainBranch, branches, versions });
  const second = buildVersionTree({ mainBranch, branches: [...branches].reverse(), versions: [...versions].reverse() });
  const positions = first.nodes.map((node) => [node.id, node.position]);
  const rightEntries = first.nodes.filter((node) => node.data.kind === "branch-entry" && node.position.x > 0);

  assert.deepEqual(second.nodes.map((node) => [node.id, node.position]), positions);
  assert.equal(new Set(rightEntries.map((node) => node.position.y)).size, rightEntries.length);
});

test("密集一级分支扩大对称间距并自动拉伸主干", () => {
  const versions = [
    version(10, 1, "2026-01-01"),
    version(11, 1, "2026-02-01"),
  ];
  const branches = Array.from({ length: 6 }, (_, index) => ({
    id: index + 2,
    parentBranchId: 1,
    name: `分支 ${index + 1}`,
    branchType: "iterating",
    status: "active",
    baseVersionId: 10,
    createdAt: `2026-01-0${index + 1}`,
  }));
  const result = buildVersionTree({ mainBranch, branches, versions });
  const source = result.nodes.find((node) => node.id === "version-10");
  const nextMain = result.nodes.find((node) => node.id === "version-11");
  const rightEntries = result.nodes
    .filter((node) => node.data.kind === "branch-entry" && node.data.side === "right")
    .sort((left, right) => left.position.y - right.position.y);
  const upperBounds = branchBounds(result.nodes, rightEntries[0].data.branch.id);
  const lowerBounds = branchBounds(result.nodes, rightEntries.at(-1).data.branch.id);

  assert.equal(
    nodeCenterY(rightEntries[0]) - nodeCenterY(source),
    -(nodeCenterY(rightEntries.at(-1)) - nodeCenterY(source)),
  );
  assert(upperBounds.maxY + BRANCH_TREE_VERTICAL_CLEARANCE <= lowerBounds.minY);
  assert(nextMain.position.y - source.position.y > VERSION_VERTICAL_GAP);
  assert(result.edges.every((edge) => edge.type === "bezier" && edge.curvature === 0.34));
  assertLanesDoNotOverlap(result.nodes);
});

test("空分支画板返回空节点并保留当前分支上下文", () => {
  const currentBranch = { id: 2, parentBranchId: 1, name: "空分支", branchType: "iterating", status: "active" };
  const result = buildVersionTree({
    mainBranch,
    currentBranch,
    viewMode: "branch",
    branches: [currentBranch],
    versions: [version(10, 1, "2026-01-01")],
  });

  assert.deepEqual(result, { nodes: [], edges: [], latestNodeId: null, branchCount: 0 });
});

test("创建接口返回值可以立即合并到版本状态并同步计数", () => {
  const original = [{ id: 1, version: "V1" }];
  const inserted = upsertVersionEntity(original, { id: 2, version: "V2" });
  const updated = upsertVersionEntity(inserted, { id: 2, version: "V2.1" });
  const branches = adjustBranchVersionCount([{ id: 9, versionCount: 1 }], 9, 1);

  assert.deepEqual(original, [{ id: 1, version: "V1" }]);
  assert.deepEqual(updated, [{ id: 1, version: "V1" }, { id: 2, version: "V2.1" }]);
  assert.equal(branches[0].versionCount, 2);
});

test("相同版本数据刷新时复用现有数组", () => {
  const current = [{ id: 1, name: "稳定主干", nested: { status: "active" } }];
  const unchanged = [{ id: 1, name: "稳定主干", nested: { status: "active" } }];
  const changed = [{ id: 1, name: "稳定主干", nested: { status: "inactive" } }];

  assert.equal(reuseEqualVersionCollection(current, unchanged), current);
  assert.equal(reuseEqualVersionCollection(current, changed), changed);
});

test("只在当前画板真正新增节点时自动定位", () => {
  const stableWorkspace = {
    addedNodeCount: 1,
    initializedWorkspaceKey: "product:main:branch:2",
    previousWorkspaceKey: "product:main:branch:2",
    viewportReady: true,
    workspaceKey: "product:main:branch:2",
  };

  assert.equal(shouldRevealVersionTreeAddition(stableWorkspace), true);
  assert.equal(shouldRevealVersionTreeAddition({
    ...stableWorkspace,
    previousWorkspaceKey: "product:main:main:1",
  }), false);
  assert.equal(shouldRevealVersionTreeAddition({ ...stableWorkspace, viewportReady: false }), false);
  assert.equal(shouldRevealVersionTreeAddition({ ...stableWorkspace, addedNodeCount: 0 }), false);
});

test("版本画布同步新增节点并使旧布局缓存失效", async () => {
  const componentDirectory = path.dirname(new URL(import.meta.url).pathname);
  const canvas = await readFile(path.join(componentDirectory, "VersionTreeCanvas.vue"), "utf8");
  const board = await readFile(path.join(componentDirectory, "VersionsBoard.vue"), "utf8");

  assert.match(canvas, /version-tree-node-positions\.v5/);
  assert.match(canvas, /version-tree-viewports\.v5/);
  assert.doesNotMatch(canvas, /version-tree-(?:node-positions|viewports)\.v[34]/);
  assert.match(canvas, /layoutSignature/);
  assert.match(canvas, /isBranchView\.value \? "branch" : "main"/);
  assert.match(canvas, /props\.currentBranch\?\.id/);
  assert.match(canvas, /setNodes\(nextTree\.nodes\)/);
  assert.match(canvas, /setEdges\(nextTree\.edges\)/);
  assert.match(canvas, /revealNode\(addedNodes\.at\(-1\)\)/);
  assert.match(board, /versionLogs\.value = upsertVersionEntity\(versionLogs\.value, saved\)/);
  assert.match(board, /branches\.value = upsertVersionEntity\(branches\.value, saved\)/);
  assert.match(board, /activeCanvasBranchId\.value = null/);
  assert.match(board, /writeRevision !== \[branchStateRevision, versionStateRevision\]\.join\(":"\)/);
  assert.match(board, /sequence !== productRequestSequence/);
  assert.match(board, /key !== versionProductIdentity\(currentProductTarget\(\)\)/);
  assert.match(board, /loadVersionWorkspaceSelection\(browserStorage\)/);
  assert.match(board, /const productCatalog = useSharedProductCatalog\(\)/);
  assert.match(board, /const catalogRequest = includeCatalog[\s\S]*?forceCatalog \? productCatalog\.reload\(\) : productCatalog\.load\(\)[\s\S]*?Promise\.resolve\(null\)/);
  assert.match(board, /productDataCache\.write\(target, \{ branches:/);
  assert.match(board, /refreshProductSummary\(\)/);
  assert.doesNotMatch(board, /loadUntilProduct|getProductCatalogNodes|view: "taxonomy"|pageSize/);
  assert.match(board, /workspacePersistenceReady = true/);
  assert.match(board, /saveVersionWorkspaceSelection\(browserStorage, currentWorkspaceSelection\(\)\)/);
  assert.match(board, /viewRevision === workspaceViewRevision[\s\S]*?await reconcileWorkspaceSelection\(restore\)/);
});

test("版本画板支持进入一级分支、返回主干并禁止继续派生", async () => {
  const componentDirectory = path.dirname(new URL(import.meta.url).pathname);
  const canvas = await readFile(path.join(componentDirectory, "VersionTreeCanvas.vue"), "utf8");
  const board = await readFile(path.join(componentDirectory, "VersionsBoard.vue"), "utf8");

  assert.match(canvas, /"enter-branch"/);
  assert.match(canvas, /"return-main"/);
  assert.match(canvas, /data-testid="return-main-canvas"/);
  assert.match(canvas, /<button[\s\S]*?:aria-label="`进入分支 \$\{data\.branchName\} 的版本画板`"/);
  assert.match(canvas, /selectedBranch\?\.branchType === workflow\.mainBranchType/);
  assert.match(board, /:view-mode="canvasViewMode"/);
  assert.match(board, /:current-branch="activeCanvasBranch"/);
  assert.match(board, /@enter-branch="enterBranchCanvas"/);
  assert.match(board, /@return-main="returnToMainCanvas"/);
  assert.match(board, /activeCanvasBranch\.value[\s\S]*sourceBranch\?\.branchType !== mainType\.value/);
});

test("版本分支使用分支和客户定制文案及对应图标", async () => {
  const componentDirectory = path.dirname(new URL(import.meta.url).pathname);
  const canvas = await readFile(path.join(componentDirectory, "VersionTreeCanvas.vue"), "utf8");
  const board = await readFile(path.join(componentDirectory, "VersionsBoard.vue"), "utf8");

  assert.match(board, /<GitFork :size="14" \/>分支<\/button>/);
  assert.match(board, /<UserRound :size="14" \/>客户定制<\/button>/);
  assert.match(board, /<UserRound v-else-if="branchCreateMode === frozenType"/);
  assert.match(canvas, /`客户定制 \$\{branch\.name\}`/);
  assert.match(canvas, /<UserRound :size="16" \/>/);
  assert.match(canvas, /客户定制 · 不再迭代/);
  assert.doesNotMatch(board, /LockKeyhole|>迭代分支<|>不迭代分支</);
  assert.doesNotMatch(canvas, /LockKeyhole|查看迭代分支|查看不迭代分支/);
});

test("版本弹窗按桌面与手机顺序组织附件和关联需求", async () => {
  const componentDirectory = path.dirname(new URL(import.meta.url).pathname);
  const board = await readFile(path.join(componentDirectory, "VersionsBoard.vue"), "utf8");
  const editor = board.match(
    /<div v-if="versionModalOpen && canManageVersions"[\s\S]*?(?=\n\s*<div v-if="branchCreateOpen)/,
  )?.[0] || "";
  const desktopCards = editor;
  const card = (headingId) => editor.match(new RegExp(
    `<section class="[^"]*pd-version-form-card[^"]*" aria-labelledby="${headingId}">[\\s\\S]*?</section>`,
  ))?.[0] || "";
  const cardOrder = (source) => [...source.matchAll(/<h3 id="version-(relations|attachments)-heading">/g)].map((match) => match[1]);

  assert.ok(editor);
  assert.match(editor, /editingVersion \? "编辑版本" : "新增版本"/);
  assert.equal((editor.match(/<section class="pd-version-form-card(?: [^"]+)?"/g) || []).length, 5);
  assert.deepEqual(
    [...editor.matchAll(/<h3 id="version-(?:scope|release|content)-heading">([^<]+)<\/h3>/g)].map((match) => match[1]),
    ["归属信息", "发布信息", "版本内容"],
  );
  assert.deepEqual(cardOrder(desktopCards), ["attachments", "relations"]);
  assert.doesNotMatch(board, /desktopMainNavigation/);
  assert.match(board, /version: ""/);
  assert.match(board, /data-ai-action="version\.form\.fixed-prefix"/);

  assert.match(card("version-scope-heading"), />产品</);
  assert.match(card("version-scope-heading"), />版本线</);
  assert.match(card("version-release-heading"), />版本号/);
  assert.doesNotMatch(editor, /pd-version-status-field|选择版本状态|<span>状态<\/span>/);
  assert.match(card("version-release-heading"), />日期</);
  assert.match(card("version-release-heading"), />记录人</);
  assert.match(card("version-release-heading"), /pd-form-field pd-form-row"><span>客户信息/);
  assert.match(card("version-content-heading"), />版本标题/);
  assert.match(card("version-content-heading"), />变更内容</);
  assert.match(card("version-relations-heading"), /历史关联，可取消/);
  assert.match(card("version-relations-heading"), /当前产品范围内暂无可关联硬件需求/);
  assert.match(card("version-attachments-heading"), /editingVersion\?\.attachments/);
  assert.match(card("version-attachments-heading"), /versionPendingFiles/);

  assert.match(board, /\.pd-version-modal-body \{ background: #f7f7f8; \}/);
  assert.match(board, /\.pd-version-form-card \{[^}]*border-radius: 7px;[^}]*background: #fff;/);

});
