import { developmentPeriodParts, formatDevelopmentPeriod, isUnplannedDevelopmentPeriod } from "./requirement-development-period.js";

export const REQUIREMENT_LANE_VIEWS = Object.freeze(["priority", "month", "stage", "type", "self-made"]);
const OTHER = "__other__";
const text = (value) => String(value ?? "").trim();
const keyFor = (...parts) => JSON.stringify(parts);

export function supportsRequirementLaneGrouping(view) {
  return REQUIREMENT_LANE_VIEWS.includes(view);
}

export function requirementLaneGroupingOptions(view, kind = "hardware") {
  if (!supportsRequirementLaneGrouping(view)) return [];
  const entity = kind === "software" ? "软件需求" : "硬件需求";
  return [
    { value: "none", label: "不分组" },
    { value: "priority", label: "按优先级分组" },
    { value: "month", label: "按执行月份分组" },
    { value: "stage", label: `按${entity}阶段分组` },
    { value: "type", label: `按${entity}类型分组` },
    { value: "self-made", label: "按产品系列分组" },
  ].filter((option) => option.value !== view);
}

function seriesCatalog({ taxonomy = [], products = [], customTrees = [] }) {
  const entries = new Map();
  const addArchive = (domain, categoryA, categoryB) => {
    const path = [domain, categoryA, categoryB].map(text);
    if (!path[2]) return;
    const key = keyFor("archive", ...path);
    if (!entries.has(key)) entries.set(key, { key, label: path[2], path: path.filter(Boolean).join(" / ") });
  };
  taxonomy.filter((row) => !row.isHistorical).forEach((row) => addArchive(row.productDomain, row.categoryA, row.categoryB));
  products.filter((row) => !row.isHistorical).forEach((row) => addArchive(row.productDomain, row.categoryA, row.categoryB));
  for (const tree of customTrees) {
    (tree.nodes || []).filter((node) => node.parentId == null && !node.isHistorical)
      .sort((a, b) => Number(a.sortOrder || 0) - Number(b.sortOrder || 0)
        || text(a.name).localeCompare(text(b.name), "zh-CN") || Number(a.id) - Number(b.id))
      .forEach((node) => {
        const key = keyFor("custom", text(tree.id), text(node.id));
        entries.set(key, { key, label: node.name || "未命名产品系列", path: [tree.name, node.name].filter(Boolean).join(" / ") });
      });
  }
  return entries;
}

function seriesFor(item, context) {
  if (item.productSource !== "custom") {
    const path = [item.productDomain, item.productCategoryA, item.productCategoryB].map(text);
    return path[2] ? { key: keyFor("archive", ...path), label: path[2], path: path.filter(Boolean).join(" / ") } : null;
  }
  const treeId = text(item.customTreeId);
  if (!treeId) return null;
  const tree = (context.customTrees || []).find((entry) => text(entry.id) === treeId);
  const nodes = new Map((tree?.nodes || []).map((node) => [text(node.id), node]));
  let node = nodes.get(text(item.customScopeNodeId || item.customProductId));
  const seen = new Set();
  while (node && node.parentId != null && !seen.has(text(node.id))) {
    seen.add(text(node.id));
    node = nodes.get(text(node.parentId));
  }
  const snapshot = Array.isArray(item.productPath) ? item.productPath[0] : null;
  const root = node && node.parentId == null ? node : snapshot;
  const rootId = text(root?.id);
  if (!rootId) return null;
  const label = text(root.name) || "未命名产品系列";
  return { key: keyFor("custom", treeId, rootId), label, path: `${tree?.name || `历史产品树 ${treeId}`} / ${label}` };
}

/** Partitions only the supplied lane: no workflow, terminal-state or catalog filtering. */
export function buildRequirementLaneSections(items = [], strategy = "none", context = {}) {
  if (!REQUIREMENT_LANE_VIEWS.includes(strategy)) {
    return [{ key: "__all__", label: "", items, collapsible: false }];
  }
  const groups = new Map();
  const add = (key, label, path = "") => {
    if (!groups.has(key)) groups.set(key, { key, label, path, items: [], collapsible: true });
    return groups.get(key);
  };
  let descriptor;
  if (strategy === "self-made") {
    const catalog = seriesCatalog(context);
    for (const entry of catalog.values()) add(entry.key, entry.label, entry.path);
    descriptor = (item) => seriesFor(item, context) || { key: OTHER, label: "未指定产品系列" };
  } else if (strategy === "month") {
    add("__unplanned__", "待规划");
    const months = [...new Set(items.map((item) => item.targetMonth).filter(developmentPeriodParts))].sort();
    months.forEach((month) => add(month, formatDevelopmentPeriod(month)));
    descriptor = (item) => isUnplannedDevelopmentPeriod(item.targetMonth)
      ? { key: "__unplanned__", label: "待规划" }
      : developmentPeriodParts(item.targetMonth)
        ? { key: item.targetMonth, label: formatDevelopmentPeriod(item.targetMonth) }
        : { key: OTHER, label: "其他／未指定" };
  } else {
    const field = { priority: "priority", stage: "stage", type: "requirementType" }[strategy];
    const values = [...new Set((context[{ priority: "priorities", stage: "stages", type: "types" }[strategy]] || []).filter(Boolean))];
    const known = new Set(values);
    values.forEach((value) => add(value, value));
    descriptor = (item) => known.has(item[field])
      ? { key: item[field], label: item[field] }
      : { key: OTHER, label: "其他／未指定" };
  }
  items.forEach((item) => {
    const entry = descriptor(item);
    add(entry.key, entry.label, entry.path).items.push(item);
  });
  if (groups.has(OTHER)) {
    const other = groups.get(OTHER);
    groups.delete(OTHER);
    groups.set(OTHER, other);
  }
  const visible = [...groups.values()].filter((group) => group.items.length);
  if (strategy === "self-made") {
    const counts = new Map();
    visible.forEach((group) => counts.set(group.label, (counts.get(group.label) || 0) + 1));
    visible.forEach((group) => { if (counts.get(group.label) > 1 && group.path) group.label = group.path; });
  }
  return visible;
}

export function requirementLaneSectionKey(view, strategy, laneKey, sectionKey) {
  return keyFor(view, strategy, String(laneKey), String(sectionKey));
}

export function requirementLaneSectionDomId(kind, view, strategy, laneKey, sectionKey) {
  return `requirement-lane-section-${kind}-${encodeURIComponent(requirementLaneSectionKey(view, strategy, laneKey, sectionKey)).replaceAll("%", "_")}`;
}

export const requirementLaneGroupingStorageKey = (kind) => `mj-dev-management.${kind}.lane-grouping.v2`;

export function normalizeRequirementLaneGroupingState(value) {
  const strategies = Object.fromEntries(REQUIREMENT_LANE_VIEWS.map((view) => {
    const selected = value?.strategies?.[view];
    return [view, selected !== view && REQUIREMENT_LANE_VIEWS.includes(selected) ? selected : "none"];
  }));
  const expanded = {};
  for (const [key, open] of Object.entries(value?.expanded || {})) {
    try {
      const parts = JSON.parse(key);
      if (open === true && Array.isArray(parts) && parts.length === 4
        && supportsRequirementLaneGrouping(parts[0]) && REQUIREMENT_LANE_VIEWS.includes(parts[1])
        && parts[0] !== parts[1] && parts.every((part) => typeof part === "string")) expanded[key] = true;
    } catch { /* Ignore corrupt preference entries. */ }
  }
  return { strategies, expanded };
}

export function loadRequirementLaneGroupingState(kind, browser = globalThis.window) {
  try {
    const storage = browser?.localStorage;
    const raw = storage?.getItem(requirementLaneGroupingStorageKey(kind));
    if (raw != null) return normalizeRequirementLaneGroupingState(JSON.parse(raw));
    const oldKey = kind === "software" ? "software-defect" : "requirement";
    const legacy = JSON.parse(storage?.getItem(`mj-dev-management.${oldKey}-lane-folding.v1`) || "null");
    const state = normalizeRequirementLaneGroupingState(null);
    if (legacy?.enabled === true) {
      REQUIREMENT_LANE_VIEWS.filter((view) => view !== "type").forEach((view) => { state.strategies[view] = "type"; });
    }
    for (const [key, open] of Object.entries(legacy?.expanded || {})) {
      try {
        const parts = JSON.parse(key);
        if (open === true && Array.isArray(parts) && parts.length === 3
          && parts.every((part) => typeof part === "string") && parts[0] !== "type"
          && supportsRequirementLaneGrouping(parts[0])) {
          state.expanded[requirementLaneSectionKey(parts[0], "type", parts[1], parts[2])] = true;
        }
      } catch { /* Preserve the rest of a partially damaged legacy preference. */ }
    }
    return state;
  } catch {
    return normalizeRequirementLaneGroupingState(null);
  }
}

export function saveRequirementLaneGroupingState(kind, state, browser = globalThis.window) {
  try {
    if (!browser?.localStorage?.setItem) return false;
    browser.localStorage.setItem(requirementLaneGroupingStorageKey(kind), JSON.stringify(normalizeRequirementLaneGroupingState(state)));
    return true;
  } catch {
    return false;
  }
}
