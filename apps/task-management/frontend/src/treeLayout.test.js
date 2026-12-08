import assert from "node:assert/strict";
import test from "node:test";

import { createTreeLayout, initialCollapsedTreeNodeIds, TREE_LAYOUT, dailyWorkBoardWidth, viewTaskBoardWidth } from "./treeLayout.js";

test("boards retain space for both confirmation columns and all remaining stages", () => {
  for (const [flag, widthFor, columnWidth, height] of [
    ['viewTaskBoard', viewTaskBoardWidth, TREE_LAYOUT.viewBoardColumnWidth, TREE_LAYOUT.viewBoardHeight],
    ['dailyWorkBoard', dailyWorkBoardWidth, TREE_LAYOUT.dailyBoardColumnWidth, TREE_LAYOUT.outgoingBoardHeight],
  ]) {
    for (const count of [6, 7, 8, 9]) {
      const width = TREE_LAYOUT.outgoingBoardPeopleWidth + columnWidth * count
        + TREE_LAYOUT.dailyBoardColumnGap * (count - 1) + 2 * (TREE_LAYOUT.dailyBoardPadding + TREE_LAYOUT.dailyBoardBorder);
      assert.equal(widthFor(count), width, `${flag}: no displayed column is clipped`);
      const layout = createTreeLayout({ id: 'root', kind: 'map', children: [
        { id: 'board', kind: 'category', [flag]: true, children: [{ id: 'next', kind: 'category' }] },
      ] }, [], new Map([['board', { width, height }]]));
      const board = layout.nodes.find(node => node.id === 'board');
      const next = layout.nodes.find(node => node.id === 'next');
      assert.equal(board.width, width, 'canvas measurements keep the full rendered board width');
      assert.ok(next.x >= board.x + width + TREE_LAYOUT.horizontalGap, 'following branches clear the whole board');
      assert.ok(layout.bounds.maxX >= board.x + width);
    }
  }
});

test("integrated plan filters keep a horizontal calendar connection for empty and growing branches", () => {
  for (const size of [0, 1, 20]) {
    const tree = { id: "calendar", fixedRoot: true, timelineCalendar: true, timelineDayOptions: [],
      timelineMasterOption: true, timelineMemoOption: true, children: [
        { id: "plan", fixedRoot: true, timelineSelectionRoot: true, timelinePlanHorizon: "short",
          children: Array.from({ length: size }, (_, i) => ({ id: `task:${i}`, kind: "task", children: [] })) },
      ] };
    const layout = createTreeLayout(tree);
    const plan = layout.nodes.find(node => node.id === "plan");
    const edge = layout.edges.find(edge => edge.childId === "plan");
    assert.equal(edge.y1, edge.y2, "calendar and integrated plan root share a centre line");
    assert.equal(plan.height, TREE_LAYOUT.personalPlanRootHeight);
    assert.equal(plan.width, TREE_LAYOUT.personalPlanRootWidth);
    assert.equal(plan.afterHeight, 0, "the controls fit inside the root's existing box");
    assert.ok(layout.bounds.maxY >= plan.y + plan.height);
  }
});

test("text map sides stack independently and mirror descendants, edges and bounds", () => {
  const tree = { id: "r", kind: "category", textRoot: true, textDocumentNode: true, children: [
    { id: "left", kind: "category", side: "left", children: [
      { id: "deep", kind: "category", side: "right" },
      { id: "deep2", kind: "category" },
    ] },
    { id: "right", kind: "category" },
    { id: "left2", kind: "category", side: "left" },
  ] };
  const sizes = new Map([["left", { width: 100, height: 40 }], ["deep", { width: 370, height: 60 }]]);
  const layout = createTreeLayout(tree, [], sizes);
  const nodes = new Map(layout.nodes.map((node) => [node.id, node]));
  const root = nodes.get("r"), left = nodes.get("left"), right = nodes.get("right"), deep = nodes.get("deep");
  assert.equal(left.x + left.width + TREE_LAYOUT.horizontalGap, root.x);
  assert.equal(right.x, root.x + root.width + TREE_LAYOUT.horizontalGap);
  assert.equal(deep.x + deep.width + TREE_LAYOUT.horizontalGap, left.x);
  assert.equal(deep.side, "left");
  assert.ok(nodes.get("left2").y >= nodes.get("deep2").y + nodes.get("deep2").height + TREE_LAYOUT.verticalGap);
  assert.equal(right.y + right.height / 2, root.y + root.height / 2);
  assert.ok(layout.bounds.minX < 0);
  const edge = layout.edges.find((edge) => edge.childId === "deep");
  assert.equal(edge.x1, left.x);
  assert.equal(edge.x2, deep.x + deep.width);
  const collapsed = createTreeLayout(tree, ["left"], sizes);
  assert.equal(collapsed.nodes.some((node) => node.id === "deep"), false);
  assert.equal(collapsed.nodes.find((node) => node.id === "left").side, "left");
  const ordinary = createTreeLayout({ ...tree, textDocumentNode: false });
  assert.ok(ordinary.nodes.filter((node) => node.id !== "r").every((node) => node.x > ordinary.root.x), "ordinary task trees retain right layout");
});

test("branch counts include unfinished tasks at every depth, independent of folding and references", () => {
  const tree = { id: "root", kind: "map", children: [{ id: "label", kind: "category", children: [
    { id: "completed-parent", kind: "task", taskId: "1", workflowState: "completed", children: [
      { id: "nested-label", kind: "task", displayType: "label", children: [
        { id: "processing", kind: "task", taskId: "2", workflowState: "processing" },
        { id: "waiting", kind: "task", taskId: "3", workflowState: "pending_confirmation" },
      ] },
    ] },
    { id: "reference", kind: "task", taskId: "2", workflowState: "processing" },
    { id: "scheduled", kind: "task", taskId: "4", workflowState: "not_started" },
    { id: "terminated", kind: "task", taskId: "5", workflowState: "terminated" },
    { id: "draft", kind: "task", quickCreate: true, workflowState: "processing" },
    { id: "context", kind: "task", isProjectionContext: true },
    { id: "label-only", kind: "category", children: [{ id: "text", kind: "category" }] },
  ] }] };
  for (const collapsed of [[], ["label"], ["completed-parent", "nested-label"]]) {
    const layout = createTreeLayout(tree, collapsed);
    assert.equal(layout.nodes.find((node) => node.id === "label").unfinishedTaskCount, 3);
    assert.equal(layout.root.unfinishedTaskCount, 3);
    if (!collapsed.length) {
      assert.equal(layout.nodes.find((node) => node.id === "completed-parent").unfinishedTaskCount, 2);
      assert.equal(layout.nodes.find((node) => node.id === "processing").unfinishedTaskCount, 0);
      assert.equal(layout.nodes.find((node) => node.id === "label-only").unfinishedTaskCount, 0);
    }
  }
  tree.children[0].children[0].children[0].children[1].workflowState = "completed";
  assert.equal(createTreeLayout(tree, ["label"]).root.unfinishedTaskCount, 2, "completion updates a collapsed ancestor");
  tree.children[0].children[0].children[0].children[1].workflowState = "processing";
  assert.equal(createTreeLayout(tree, ["label"]).root.unfinishedTaskCount, 3, "reopening restores the count");
});

test("keeps fixed roots open while collapsing every expandable content node", () => {
  const tree = {
    id: "forest",
    hidden: true,
    children: [
      {
        id: "scope-root:company",
        kind: "map",
        fixedRoot: true,
        children: [
          {
            id: "category:product",
            sourceId: "category:product",
            kind: "category",
            children: [{ id: "category:education", kind: "category", children: [] }],
          },
          { id: "category:leaf", kind: "category", children: [] },
          {
            id: "task:parent",
            kind: "task",
            children: [{ id: "task:child", kind: "task", children: [] }],
          },
        ],
      },
    ],
  };

  assert.deepEqual(initialCollapsedTreeNodeIds(tree), [
    "category:product",
    "task:parent",
  ]);
  assert.deepEqual(createTreeLayout(tree, initialCollapsedTreeNodeIds(tree)).nodes.map((node) => node.id), [
    "scope-root:company",
    "category:product",
    "category:leaf",
    "task:parent",
  ]);
});

test("keeps nested department and person projection roots open", () => {
  const tree = {
    id: "forest",
    hidden: true,
    children: [
      {
        id: "scope-root:department",
        fixedRoot: true,
        children: [{
          id: "department-projection:7",
          fixedRoot: true,
          projectionGroup: true,
          children: [{
            id: "category:department",
            kind: "category",
            children: [{ id: "task:department", kind: "task", children: [] }],
          }],
        }],
      },
      {
        id: "scope-root:others",
        fixedRoot: true,
        children: [{
          id: "person-projection:9",
          fixedRoot: true,
          projectionGroup: true,
          children: [{
            id: "task:other",
            kind: "task",
            children: [{ id: "task:other-child", kind: "task", children: [] }],
          }],
        }],
      },
    ],
  };

  const collapsed = initialCollapsedTreeNodeIds(tree);
  assert.deepEqual(collapsed, [
    "category:department",
    "task:other",
  ]);
  assert.deepEqual(createTreeLayout(tree, collapsed).nodes.map((node) => node.id), [
    "scope-root:department",
    "department-projection:7",
    "category:department",
    "scope-root:others",
    "person-projection:9",
    "task:other",
  ]);
});

test("opening a node exposes only one next level while descendants stay collapsed", () => {
  const tree = {
    id: "scope-root:company",
    fixedRoot: true,
    children: [{
      id: "category:first",
      kind: "category",
      children: [{
        id: "category:second",
        kind: "category",
        children: [{
          id: "task:parent",
          kind: "task",
          children: [{ id: "task:child", kind: "task", children: [] }],
        }],
      }],
    }],
  };
  const collapsed = new Set(initialCollapsedTreeNodeIds(tree));
  const visibleIds = () => createTreeLayout(tree, [...collapsed]).nodes.map((node) => node.id);

  assert.deepEqual(visibleIds(), ["scope-root:company", "category:first"]);
  collapsed.delete("category:first");
  assert.deepEqual(visibleIds(), ["scope-root:company", "category:first", "category:second"]);
  collapsed.delete("category:second");
  assert.deepEqual(visibleIds(), ["scope-root:company", "category:first", "category:second", "task:parent"]);
  collapsed.delete("task:parent");
  assert.deepEqual(visibleIds(), ["scope-root:company", "category:first", "category:second", "task:parent", "task:child"]);
});

test("handles empty and direct-root trees", () => {
  assert.deepEqual(initialCollapsedTreeNodeIds(null), []);
  assert.deepEqual(initialCollapsedTreeNodeIds({ id: "root", fixedRoot: true, children: [] }), []);
});

test("clamps adaptive task and text card measurements to their configured bounds", () => {
  const tree = {
    id: "scope-root:personal",
    fixedRoot: true,
    children: [
      { id: "category:long", kind: "category", children: [] },
      { id: "task:long", kind: "task", children: [] },
    ],
  };
  const metrics = new Map([
    ["category:long", { width: 999, height: 999 }],
    ["task:long", { width: 999, height: 999 }],
  ]);

  const layout = createTreeLayout(tree, [], metrics);
  const category = layout.nodes.find((node) => node.id === "category:long");
  const task = layout.nodes.find((node) => node.id === "task:long");

  assert.equal(category.width, TREE_LAYOUT.maxNodeWidth);
  assert.equal(category.height, TREE_LAYOUT.maxCategoryHeight);
  assert.equal(task.width, TREE_LAYOUT.maxNodeWidth);
  assert.equal(task.height, TREE_LAYOUT.maxTaskHeight);
});

test("keeps short task cards wider while text cards retain their compact measurements", () => {
  const tree = {
    id: "scope-root:personal",
    fixedRoot: true,
    children: [
      { id: "category:short", kind: "category", children: [] },
      { id: "category:measured", kind: "category", children: [] },
      { id: "task:short", kind: "task", children: [] },
    ],
  };
  const metrics = new Map([
    ["category:short", { width: 20, height: TREE_LAYOUT.categoryHeight }],
    ["category:measured", { width: 132, height: TREE_LAYOUT.categoryHeight }],
    ["task:short", { width: 120, height: TREE_LAYOUT.nodeHeight }],
  ]);

  const layout = createTreeLayout(tree, [], metrics);
  const widths = Object.fromEntries(layout.nodes.map((node) => [node.id, node.width]));

  assert.equal(widths["category:short"], TREE_LAYOUT.textNodeMinWidth);
  assert.equal(widths["category:measured"], 132);
  assert.equal(widths["task:short"], TREE_LAYOUT.taskMinWidth);
  assert.ok(widths["category:short"] < TREE_LAYOUT.nodeWidth);
  assert.equal(widths["task:short"], TREE_LAYOUT.taskWidth);
  assert.ok(widths["task:short"] > TREE_LAYOUT.nodeWidth);
});

test("uses the text-node minimum footprint when task information is hidden", () => {
  const tree = {
    id: "scope-root:personal",
    fixedRoot: true,
    children: [{ id: "task:compact", kind: "task", children: [] }],
  };
  const metrics = new Map([
    ["task:compact", { width: 20, height: TREE_LAYOUT.categoryHeight }],
  ]);

  const layout = createTreeLayout(tree, [], metrics, { compactTasks: true });
  const compactTask = layout.nodes.find((node) => node.id === "task:compact");

  assert.equal(compactTask.width, TREE_LAYOUT.textNodeMinWidth);
  assert.equal(compactTask.height, TREE_LAYOUT.categoryHeight);
  assert.equal(
    createTreeLayout(tree, [], new Map(), { compactTasks: true }).nodes.find((node) => node.id === "task:compact").width,
    TREE_LAYOUT.nodeWidth,
    "title-only cards retain their original initial footprint",
  );
});
