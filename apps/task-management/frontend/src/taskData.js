export const TASK_STORAGE_KEY = "task-management.frontend.v1";

export function normalizeTaskTitle(value) {
  return String(value ?? "");
}

export const STATUS_OPTIONS = [
  { value: "todo", label: "未开始" },
  { value: "doing", label: "进行中" },
  { value: "risk", label: "有风险" },
  { value: "blocked", label: "受阻" },
  { value: "done", label: "已完成" },
];

export const PRIORITY_OPTIONS = [
  { value: "low", label: "低" },
  { value: "normal", label: "普通" },
  { value: "high", label: "高" },
  { value: "urgent", label: "紧急" },
];

export const KIND_LABELS = {
  map: "主题",
  category: "标签",
  project: "项目",
  task: "任务",
  group: "分组",
  view: "视图",
};

export const DEPARTMENTS = [
  "产品部",
  "售前部",
  "售中部",
  "售后部",
  "商务部",
  "销售部",
  "硬件研发部",
  "嵌入式研发部",
  "软件研发部",
  "采购部",
  "人事行政部",
  "财务部",
  "总经办",
  "钣金车间",
  "木工车间",
  "喷塑车间",
  "装配车间",
  "仓储部",
];

export const PEOPLE = [
  "杨伟华",
  "谢佳文",
  "泮丽",
  "彭仕华",
  "王磊",
  "李丽",
  "江颂扬",
  "胡文涛",
  "郑婷",
  "杨惠涵",
  "朱慧敏",
  "沈建芬",
  "徐丽芳",
  "施绮颖",
  "李璟",
  "李芮",
  "肖春蕾",
  "张策",
  "吴志来",
  "姚欣",
];

function dateKey(date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function dateOffset(days) {
  const date = new Date();
  date.setHours(0, 0, 0, 0);
  date.setDate(date.getDate() + days);
  return dateKey(date);
}

export function createId(prefix = "node") {
  if (globalThis.crypto?.randomUUID) {
    return `${prefix}-${globalThis.crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 9)}`;
}

export function cloneValue(value) {
  return JSON.parse(JSON.stringify(value));
}

export function createTaskNode(overrides = {}) {
  const kind = overrides.kind || "task";
  const defaultDueOffset = kind === "task" ? 7 : 21;
  return {
    id: overrides.id || createId(kind),
    kind,
    title: overrides.title || (kind === "project" ? "新项目" : "新任务"),
    status: overrides.status || "todo",
    progress: Number(overrides.progress || 0),
    start: overrides.start || dateOffset(0),
    due: overrides.due || dateOffset(defaultDueOffset),
    planType: overrides.planType || "short",
    plannedMonths: Array.isArray(overrides.plannedMonths) ? overrides.plannedMonths : [],
    durationWeeks: Number(overrides.durationWeeks || (kind === "task" ? 1 : 4)),
    earlyStart: Boolean(overrides.earlyStart),
    closeResult: overrides.closeResult || "",
    owner: overrides.owner || "待分配",
    company: overrides.company || "",
    department: overrides.department || "",
    person: overrides.person || "",
    priority: overrides.priority || "normal",
    note: overrides.note || "",
    processRecords: Array.isArray(overrides.processRecords) ? overrides.processRecords : [],
    reopenRecords: Array.isArray(overrides.reopenRecords) ? overrides.reopenRecords : [],
    assignees: Array.isArray(overrides.assignees) ? overrides.assignees : [],
    children: Array.isArray(overrides.children) ? overrides.children : [],
  };
}

export function createInitialTaskState() {
  const categoryDefaults = {
    kind: "category",
    status: "todo",
    progress: 0,
    start: dateOffset(0),
    due: dateOffset(21),
    planType: "short",
    durationWeeks: 4,
    owner: "待分配",
    priority: "high",
    note: "记录目标、验收标准或关键上下文",
  };

  const selectedTask = createTaskNode({
    id: "task-new",
    title: "新任务",
    start: dateOffset(0),
    due: dateOffset(7),
  });
  const companyMap = createTaskNode({
    id: "map-company-management",
    kind: "map",
    title: "公司管理",
    note: "公司管理任务系统",
    owner: "",
    priority: "normal",
    children: [
      createTaskNode({
        ...categoryDefaults,
        id: "category-product",
        title: "产品",
        children: [
          createTaskNode({
            ...categoryDefaults,
            id: "category-maijie-education",
            title: "迈杰教育",
            priority: "normal",
          }),
        ],
      }),
      createTaskNode({ ...categoryDefaults, id: "category-sales", title: "销售" }),
      createTaskNode({
        ...categoryDefaults,
        id: "category-production",
        title: "生产",
        children: [selectedTask],
      }),
      createTaskNode({ ...categoryDefaults, id: "category-management", title: "管理" }),
    ],
  });

  return {
    schemaVersion: 1,
    maps: [companyMap],
    activeMapId: companyMap.id,
    selectedId: selectedTask.id,
    updatedAt: new Date().toISOString(),
  };
}

function normalizeNode(raw, fallbackKind = "task") {
  const source = raw && typeof raw === "object" ? raw : {};
  const normalized = createTaskNode({ ...source, kind: source.kind || fallbackKind });
  normalized.children = Array.isArray(source.children)
    ? source.children.map((child) => normalizeNode(child))
    : [];
  return normalized;
}

export function normalizeTaskState(raw) {
  if (!raw || typeof raw !== "object" || !Array.isArray(raw.maps)) {
    throw new Error("备份数据缺少任务主题");
  }
  const maps = raw.maps.map((map) => normalizeNode(map, "map"));
  if (!maps.length) {
    throw new Error("备份数据至少需要一个任务主题");
  }
  const activeMapId = maps.some((map) => map.id === raw.activeMapId)
    ? raw.activeMapId
    : maps[0].id;
  return {
    schemaVersion: 1,
    maps,
    activeMapId,
    selectedId: typeof raw.selectedId === "string" ? raw.selectedId : "",
    updatedAt: typeof raw.updatedAt === "string" ? raw.updatedAt : new Date().toISOString(),
  };
}

export function loadTaskState() {
  const raw = window.localStorage.getItem(TASK_STORAGE_KEY);
  if (!raw) return createInitialTaskState();
  try {
    return normalizeTaskState(JSON.parse(raw));
  } catch {
    return createInitialTaskState();
  }
}

export function persistTaskState(state) {
  const snapshot = {
    ...cloneValue(state),
    updatedAt: new Date().toISOString(),
  };
  window.localStorage.setItem(TASK_STORAGE_KEY, JSON.stringify(snapshot));
  return snapshot.updatedAt;
}

export function walkTaskNodes(maps, visitor) {
  function visit(node, parent = null, map = null, depth = 0) {
    visitor(node, parent, map || node, depth);
    node.children.forEach((child) => visit(child, node, map || node, depth + 1));
  }
  maps.forEach((map) => visit(map));
}

export function flattenTaskNodes(maps) {
  const nodes = [];
  walkTaskNodes(maps, (node, parent, map, depth) => {
    nodes.push({ node, parent, map, depth });
  });
  return nodes;
}

export function findTaskNode(maps, id) {
  return flattenTaskNodes(maps).find((entry) => entry.node.id === id) || null;
}

export function replaceTaskNode(maps, replacement) {
  function replace(nodes) {
    return nodes.map((node) => {
      if (node.id === replacement.id) return cloneValue(replacement);
      return { ...node, children: replace(node.children || []) };
    });
  }
  return replace(maps);
}

export function appendTaskNode(maps, parentId, child) {
  function append(nodes) {
    return nodes.map((node) => {
      if (node.id === parentId) {
        return { ...node, children: [...(node.children || []), cloneValue(child)] };
      }
      return { ...node, children: append(node.children || []) };
    });
  }
  return append(maps);
}

export function insertTaskSibling(maps, siblingId, nodeToInsert) {
  function insert(nodes) {
    const next = [];
    for (const node of nodes) {
      next.push({ ...node, children: insert(node.children || []) });
      if (node.id === siblingId) next.push(cloneValue(nodeToInsert));
    }
    return next;
  }
  return insert(maps);
}

export function removeTaskNode(maps, id) {
  function remove(nodes) {
    return nodes
      .filter((node) => node.id !== id)
      .map((node) => ({ ...node, children: remove(node.children || []) }));
  }
  return remove(maps);
}

export function canContainKind(parentKind, childKind) {
  // The remote task API stores a single node kind. A map is a visual root,
  // so it must accept persisted tasks as well as legacy category/project
  // nodes used by the offline starter data.
  if (parentKind === "map") return ["category", "project", "task"].includes(childKind);
  if (parentKind === "category") return ["category", "task"].includes(childKind);
  if (parentKind === "project") return ["category", "project", "task"].includes(childKind);
  if (parentKind === "task") return ["category", "task"].includes(childKind);
  return false;
}

function hasValidChildKinds(node) {
  return (node.children || []).every((child) => (
    canContainKind(node.kind, child.kind) && hasValidChildKinds(child)
  ));
}

export function moveTaskNode(maps, sourceId, parentId, replacement = null) {
  const source = findTaskNode(maps, sourceId);
  const target = findTaskNode(maps, parentId);

  if (!source || !target) {
    return { ok: false, moved: false, maps, reason: "not-found", source, target };
  }
  if (source.node.kind === "map" || !source.parent) {
    return { ok: false, moved: false, maps, reason: "source-is-root", source, target };
  }
  if (source.node.id === target.node.id) {
    return { ok: false, moved: false, maps, reason: "same-node", source, target };
  }
  if (source.map.id !== target.map.id) {
    return { ok: false, moved: false, maps, reason: "cross-map", source, target };
  }
  const childKind = replacement?.kind || source.node.kind;
  if (!canContainKind(target.node.kind, childKind)) {
    return { ok: false, moved: false, maps, reason: "invalid-kind", source, target };
  }

  const descendantIds = new Set(
    flattenTaskNodes([source.node]).map(({ node }) => node.id),
  );
  if (descendantIds.has(target.node.id)) {
    return { ok: false, moved: false, maps, reason: "target-is-descendant", source, target };
  }

  const nextNode = replacement
    ? {
      ...cloneValue(source.node),
      ...cloneValue(replacement),
      id: source.node.id,
      children: cloneValue(source.node.children || []),
    }
    : cloneValue(source.node);

  if (replacement && !hasValidChildKinds(nextNode)) {
    return { ok: false, moved: false, maps, reason: "invalid-kind", source, target };
  }

  if (source.parent.id === target.node.id) {
    return {
      ok: true,
      moved: false,
      maps: replacement ? replaceTaskNode(maps, nextNode) : maps,
      reason: "same-parent",
      source,
      target,
    };
  }

  const detachedMaps = removeTaskNode(maps, source.node.id);
  return {
    ok: true,
    moved: true,
    maps: appendTaskNode(detachedMaps, target.node.id, nextNode),
    reason: "moved",
    source,
    target,
  };
}
