export const VERSION_NODE_WIDTH = 248;
export const VERSION_NODE_HEIGHT = 104;
export const BRANCH_ENTRY_HEIGHT = 82;
export const VERSION_VERTICAL_GAP = 176;
export const BRANCH_HORIZONTAL_GAP = 330;
export const BRANCH_ENTRY_VERTICAL_GAP = 116;
export const BRANCH_TREE_VERTICAL_CLEARANCE = 24;

const MAIN_COLOR = "#50657d";
const BRANCH_COLORS = ["#2563eb", "#0f766e", "#b45309", "#7c3aed", "#be123c", "#4d7c0f"];

export function compareVersionChronology(left, right) {
  const leftDate = String(left?.date || "9999-12-31");
  const rightDate = String(right?.date || "9999-12-31");
  return leftDate.localeCompare(rightDate)
    || String(left?.createdAt || "").localeCompare(String(right?.createdAt || ""))
    || Number(left?.id) - Number(right?.id);
}

export function compareBranches(left, right) {
  return String(left?.createdAt || "").localeCompare(String(right?.createdAt || ""))
    || String(left?.name || "").localeCompare(String(right?.name || ""), "zh-CN")
    || Number(left?.id) - Number(right?.id);
}

function versionNodeId(version) {
  return `version-${version.id}`;
}

function branchNodeId(branch) {
  return `branch-${branch.id}-${branch.branchType === "frozen" ? "frozen" : "entry"}`;
}

function applySavedPosition(node, positions) {
  const saved = positions?.[node.id];
  if (Number.isFinite(saved?.x) && Number.isFinite(saved?.y)) {
    node.position = { x: saved.x, y: saved.y };
  }
  return node;
}

function createVersionNode(version, branch, position, color, sequence, isLatest) {
  return {
    id: versionNodeId(version),
    type: "version",
    position,
    draggable: true,
    connectable: false,
    selectable: true,
    focusable: true,
    class: branch.branchType === "main" ? "pd-flow-node-main" : "pd-flow-node-branch",
    style: { width: `${VERSION_NODE_WIDTH}px` },
    data: {
      kind: "version",
      version,
      branch,
      branchColor: color,
      branchName: branch.name,
      branchType: branch.branchType,
      branchStatus: branch.status,
      sequence,
      isLatestInBranch: isLatest,
    },
  };
}

function createBranchNode(branch, sourceVersion, position, color, side, depth, versionCount) {
  return {
    id: branchNodeId(branch),
    type: branch.branchType === "frozen" ? "frozen-branch" : "branch-entry",
    position,
    draggable: true,
    connectable: false,
    selectable: true,
    focusable: true,
    style: { width: `${VERSION_NODE_WIDTH}px` },
    data: {
      kind: branch.branchType === "frozen" ? "frozen-branch" : "branch-entry",
      branch,
      branchColor: color,
      branchName: branch.name,
      branchType: branch.branchType,
      branchStatus: branch.status,
      sourceVersion,
      side,
      depth,
      versionCount,
    },
  };
}

function createEdge({ id, source, target, color, sourceHandle = "bottom-source", targetHandle = "top-target", dashed = false }) {
  return {
    id,
    source,
    target,
    sourceHandle,
    targetHandle,
    type: "bezier",
    curvature: 0.34,
    selectable: false,
    focusable: false,
    interactionWidth: 0,
    markerEnd: { type: "arrowclosed", color, width: 12, height: 12 },
    style: {
      stroke: color,
      strokeWidth: 1.5,
      opacity: 0.78,
      strokeDasharray: dashed ? "7 5" : undefined,
    },
  };
}

function groupVersionsByBranch(versions) {
  const grouped = new Map();
  versions.forEach((version) => {
    const branchId = Number(version.branchId);
    if (!grouped.has(branchId)) grouped.set(branchId, []);
    grouped.get(branchId).push(version);
  });
  grouped.forEach((items) => items.sort(compareVersionChronology));
  return grouped;
}

function sourceVersionId(branch) {
  const rawId = branch?.baseVersionId ?? branch?.baseVersion?.id;
  if (rawId === null || rawId === undefined || rawId === "") return null;
  const id = Number(rawId);
  return Number.isFinite(id) ? id : null;
}

function layoutSideBlocks(blocks) {
  if (!blocks.length) return { placements: [], branchMinY: null, branchMaxY: null };

  const entryCenter = BRANCH_ENTRY_HEIGHT / 2;
  const upperExtent = Math.max(...blocks.map((block) => entryCenter - block.minY));
  const lowerExtent = Math.max(...blocks.map((block) => block.maxY - entryCenter));
  const pitch = Math.max(
    BRANCH_ENTRY_VERTICAL_GAP,
    upperExtent + lowerExtent + BRANCH_TREE_VERTICAL_CLEARANCE,
  );
  const sourceCenter = VERSION_NODE_HEIGHT / 2;
  const placements = blocks.map((block, index) => ({
    block,
    y: sourceCenter
      + (index - (blocks.length - 1) / 2) * pitch
      - entryCenter,
  }));

  return {
    placements,
    branchMinY: Math.min(...placements.map(({ block, y }) => y + block.minY)),
    branchMaxY: Math.max(...placements.map(({ block, y }) => y + block.maxY)),
  };
}

function layoutAttachedBlocks(blocks) {
  const left = layoutSideBlocks(blocks.filter((block) => block.side === "left"));
  const right = layoutSideBlocks(blocks.filter((block) => block.side === "right"));
  const placements = [...left.placements, ...right.placements];
  const branchMinimums = [left.branchMinY, right.branchMinY].filter(Number.isFinite);
  const branchMaximums = [left.branchMaxY, right.branchMaxY].filter(Number.isFinite);
  const minY = Math.min(0, ...branchMinimums);
  const maxY = Math.max(VERSION_NODE_HEIGHT, ...branchMaximums);

  return {
    placements,
    branchMinY: branchMinimums.length ? Math.min(...branchMinimums) : null,
    minY,
    maxY,
    upperExtent: VERSION_NODE_HEIGHT / 2 - minY,
    lowerExtent: maxY - VERSION_NODE_HEIGHT / 2,
  };
}

function layoutVersionLine(sourceLayouts, initialY) {
  const positions = [];
  let y = initialY;
  sourceLayouts.forEach((layout, index) => {
    if (index > 0) {
      const previous = sourceLayouts[index - 1];
      y += Math.max(
        VERSION_VERTICAL_GAP,
        previous.lowerExtent + layout.upperExtent + BRANCH_TREE_VERTICAL_CLEARANCE,
      );
    }
    positions.push(y);
  });
  return positions;
}

export function descendantsOf(mainBranch, branches) {
  if (!mainBranch) return [];
  const childrenByParent = new Map();
  branches.forEach((branch) => {
    const parentId = Number(branch.parentBranchId);
    if (!parentId) return;
    if (!childrenByParent.has(parentId)) childrenByParent.set(parentId, []);
    childrenByParent.get(parentId).push(branch);
  });
  const descendants = [];
  const visit = (parentId) => {
    (childrenByParent.get(Number(parentId)) || []).sort(compareBranches).forEach((branch) => {
      descendants.push(branch);
      visit(branch.id);
    });
  };
  visit(mainBranch.id);
  return descendants;
}

export function buildVersionTree({
  mainBranch = null,
  currentBranch = null,
  viewMode = "main",
  branches = [],
  versions = [],
  nodePositions = {},
} = {}) {
  if (!mainBranch) return { nodes: [], edges: [], latestNodeId: null, branchCount: 0 };

  const versionsByBranch = groupVersionsByBranch(versions);
  const orderedBranches = [...branches].sort(compareBranches);
  const colorByBranchId = new Map(orderedBranches.map((branch, index) => [
    Number(branch.id),
    BRANCH_COLORS[index % BRANCH_COLORS.length],
  ]));

  if (viewMode === "branch") {
    if (!currentBranch || currentBranch.branchType === "main") {
      return { nodes: [], edges: [], latestNodeId: null, branchCount: 0 };
    }
    const branchVersions = versionsByBranch.get(Number(currentBranch.id)) || [];
    const color = colorByBranchId.get(Number(currentBranch.id)) || BRANCH_COLORS[0];
    const nodes = branchVersions.map((version, index) => applySavedPosition(createVersionNode(
      version,
      currentBranch,
      { x: 0, y: index * VERSION_VERTICAL_GAP },
      color,
      index + 1,
      index === branchVersions.length - 1,
    ), nodePositions));
    const edges = branchVersions.slice(1).map((version, index) => createEdge({
      id: `version-${branchVersions[index].id}-${version.id}`,
      source: versionNodeId(branchVersions[index]),
      target: versionNodeId(version),
      color,
      dashed: currentBranch.status === "inactive",
    }));
    return {
      nodes,
      edges,
      latestNodeId: branchVersions.length ? versionNodeId(branchVersions.at(-1)) : null,
      branchCount: 0,
    };
  }

  const nodes = [];
  const edges = [];
  const mainVersions = versionsByBranch.get(Number(mainBranch.id)) || [];

  function branchSourceEdge(sourceVersion, block) {
    return createEdge({
      id: `branch-source-${block.branch.id}`,
      source: versionNodeId(sourceVersion),
      target: block.entryId,
      sourceHandle: block.side === "right" ? "branch-source-right" : "branch-source-left",
      targetHandle: block.side === "right" ? "entry-left-target" : "entry-right-target",
      color: block.color,
      dashed: block.branch.status === "inactive" || block.branch.branchType === "frozen",
    });
  }

  function buildBranchBlock(branch, sourceVersion, side) {
    const direction = side === "right" ? 1 : -1;
    const x = direction * BRANCH_HORIZONTAL_GAP;
    const color = colorByBranchId.get(Number(branch.id)) || BRANCH_COLORS[0];
    const loadedVersionCount = (versionsByBranch.get(Number(branch.id)) || []).length;
    const versionCount = loadedVersionCount || Number(branch.versionCount) || 0;
    const entry = createBranchNode(
      branch,
      sourceVersion,
      { x, y: 0 },
      color,
      side,
      1,
      versionCount,
    );
    return {
      branch,
      branchCount: 1,
      color,
      edges: [],
      entryId: entry.id,
      maxY: BRANCH_ENTRY_HEIGHT,
      minY: 0,
      nodes: [entry],
      side,
    };
  }

  const directBranches = orderedBranches.filter(
    (branch) => Number(branch.parentBranchId) === Number(mainBranch.id),
  );
  const directBySource = new Map();
  directBranches.forEach((branch) => {
    const sourceId = sourceVersionId(branch);
    if (sourceId === null) return;
    if (!directBySource.has(sourceId)) directBySource.set(sourceId, []);
    directBySource.get(sourceId).push(branch);
  });

  const sideByBranch = new Map();
  const sideCount = { left: 0, right: 0 };
  mainVersions.forEach((version) => {
    const sourceBranches = directBySource.get(Number(version.id)) || [];
    if (!sourceBranches.length) return;
    const preferredSide = sideCount.right <= sideCount.left ? "right" : "left";
    const rightCount = Math.floor(sourceBranches.length / 2)
      + (preferredSide === "right" ? sourceBranches.length % 2 : 0);
    sourceBranches.forEach((branch, index) => {
      const side = index < rightCount ? "right" : "left";
      sideByBranch.set(Number(branch.id), side);
      sideCount[side] += 1;
    });
  });

  const rootBlocksBySource = new Map();
  mainVersions.forEach((version) => {
    const blocks = (directBySource.get(Number(version.id)) || [])
      .map((branch) => buildBranchBlock(
        branch,
        version,
        sideByBranch.get(Number(branch.id)) || "right",
      ))
      .filter(Boolean);
    rootBlocksBySource.set(Number(version.id), blocks);
  });
  const rootLayouts = mainVersions.map((version) => (
    layoutAttachedBlocks(rootBlocksBySource.get(Number(version.id)) || [])
  ));
  const firstLayout = rootLayouts[0];
  const initialMainY = Number.isFinite(firstLayout?.branchMinY)
    ? Math.max(0, BRANCH_TREE_VERTICAL_CLEARANCE - firstLayout.branchMinY)
    : 0;
  const mainVersionY = layoutVersionLine(rootLayouts, initialMainY);

  mainVersions.forEach((version, index) => {
    nodes.push(createVersionNode(
      version,
      mainBranch,
      { x: 0, y: mainVersionY[index] },
      MAIN_COLOR,
      index + 1,
      index === mainVersions.length - 1,
    ));
    if (index > 0) {
      edges.push(createEdge({
        id: `version-${mainVersions[index - 1].id}-${version.id}`,
        source: versionNodeId(mainVersions[index - 1]),
        target: versionNodeId(version),
        color: MAIN_COLOR,
      }));
    }
  });

  let branchCount = 0;
  mainVersions.forEach((version, index) => {
    rootLayouts[index].placements.forEach(({ block, y }) => {
      nodes.push(...block.nodes.map((node) => ({
        ...node,
        position: { ...node.position, y: node.position.y + mainVersionY[index] + y },
      })));
      edges.push(branchSourceEdge(version, block), ...block.edges);
      branchCount += block.branchCount;
    });
  });

  const positionedNodes = nodes.map((node) => applySavedPosition(node, nodePositions));
  const versionNodes = positionedNodes.filter((node) => node.data.kind === "version");
  const latestNode = [...versionNodes].sort((left, right) => (
    compareVersionChronology(left.data.version, right.data.version)
  )).at(-1);
  return {
    nodes: positionedNodes,
    edges,
    latestNodeId: latestNode?.id || null,
    branchCount,
  };
}
