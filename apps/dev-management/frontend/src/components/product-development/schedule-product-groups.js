import { buildRequirementProductPreview } from "./requirement-product-preview.js";
import { projectProducts } from "./project-products.js";
import { resolveArchiveRequirementProduct } from "./archive-product-ownership.js";
import { developmentPeriodParts } from "./requirement-development-period.js";
import { validCalendarDay } from "./project-month-groups.js";

export const SCHEDULE_PRODUCT_ROW_SORT_OPTIONS = [
  { value: "product-name", label: "产品名称" },
  { value: "requirement-priority", label: "需求优先级" },
  { value: "requirement-month", label: "需求执行月份" },
  { value: "project-deadline", label: "项目截止日期" },
];

const text = (value) => String(value ?? "").trim();
const id = (value) => Number.isSafeInteger(Number(value)) && Number(value) > 0 ? Number(value) : null;
const compareGroups = (left, right) => (
  Number(left.type === "unassigned") - Number(right.type === "unassigned")
  || left.name.localeCompare(right.name, "zh-CN")
  || left.path.localeCompare(right.path, "zh-CN")
  || left.key.localeCompare(right.key)
);

function rowSortValue(row, sortBy, priorityRanks) {
  const records = sortBy === "project-deadline" ? row.projects : row.requirements;
  let result = null;
  for (const item of records) {
    let value = null;
    if (sortBy === "requirement-priority") value = priorityRanks.get(item.priority) ?? null;
    else if (sortBy === "requirement-month") value = developmentPeriodParts(item.targetMonth) ? item.targetMonth : null;
    else if (sortBy === "project-deadline") value = validCalendarDay(item.due) || null;
    if (value != null && (result == null || value < result)) result = value;
  }
  return result;
}

function compareSortValues(left, right) {
  if (left == null) return right == null ? 0 : 1;
  if (right == null) return -1;
  return left < right ? -1 : left > right ? 1 : 0;
}

export function scheduleProductIdentity(item = {}, kind = "requirement", catalogProducts = [], catalogLoaded = false) {
  item = resolveArchiveRequirementProduct(item, catalogProducts);
  const source = item.productSource === "custom" ? "custom" : "archive";
  const treeId = id(item.customTreeId);
  const productId = source === "custom"
    ? id(kind === "project" ? item.customProductId : item.customScopeNodeId || item.customProductId)
    : id(item.productArchiveId);
  const pathNodes = Array.isArray(item.productPath) ? item.productPath : [];
  const archivePath = [item.productDomain, item.productCategoryA, item.productCategoryB].map(text);
  const path = source === "custom"
    ? pathNodes.map((node) => text(node?.name)).filter(Boolean)
    : [...archivePath, text(item.product)].filter(Boolean);
  const scope = kind === "project" ? "" : text(item.productScopeLevel);
  const hasProduct = Boolean(productId || text(item.product) || item.customProduct?.name);
  const concrete = ((scope === "product" || scope === "customProduct") && (hasProduct || path.length > 0))
    || (!scope && hasProduct);
  const sourceLabel = source === "custom" ? `自定义产品树 #${treeId || "未知"}` : "产品档案";

  if (concrete) {
    const normalized = { ...item, productScopeLevel: source === "custom" ? "customProduct" : "product" };
    const preview = buildRequirementProductPreview(normalized, catalogProducts);
    const product = preview || {
      name: text(item.customProduct?.name) || text(item.product) || path.at(-1) || "历史产品",
      abbr: text(item.customProduct?.abbr),
      model: text(item.customProduct?.model),
      kingdeeCode: text(item.productKingdeeCode),
      isHistorical: true,
      isActive: item.productIsActive ?? null,
    };
    // A failed or pending catalog request does not prove that a product is historical.
    if (preview && source === "archive" && !catalogLoaded && item.productIsActive !== false) {
      product.isHistorical = false;
    }
    const key = productId
      ? source === "custom" ? `custom:tree:${treeId || 0}:product:${productId}` : `archive:product:${productId}`
      : JSON.stringify([source, treeId, "product-snapshot", path, text(product.name), text(item.productKingdeeCode)]);
    const name = text(product.abbr) || text(product.name) || "历史产品";
    return { key, type: "product", name, path: `${sourceLabel} · ${path.join(" / ") || name}`, product };
  }

  if (path.length || (scope && scope !== "product" && scope !== "customProduct")) {
    const nodeId = source === "custom" ? id(item.customScopeNodeId) || id(pathNodes.at(-1)?.id) : null;
    const scopePath = source === "custom" ? path : archivePath.filter(Boolean);
    const name = scopePath.join(" / ") || "历史目录范围";
    const key = source === "custom" && nodeId
      ? `custom:tree:${treeId || 0}:scope:${nodeId}`
      : JSON.stringify([source, treeId, "scope", scope, source === "custom" ? scopePath : archivePath]);
    return { key, type: "directory", name: `目录范围：${name}`, path: `${sourceLabel} · ${name}`, product: null };
  }

  return { key: "unassigned", type: "unassigned", name: "未指定产品归属", path: "", product: null };
}

export function buildScheduleProductGroups(items = [], options = {}) {
  const groups = new Map();
  for (const item of items) {
    const identities = options.kind === "project"
      ? scheduleProjectProductIdentities(item, options)
      : [scheduleProductIdentity(item, options.kind, options.catalogProducts, options.catalogLoaded)];
    for (const identity of identities) {
      if (!groups.has(identity.key)) groups.set(identity.key, { ...identity, items: [] });
      const group = groups.get(identity.key);
      if (item.id == null || !group.items.some((record) => String(record.id) === String(item.id))) group.items.push(item);
    }
  }
  return [...groups.values()].sort(compareGroups);
}

// Join the two independent lists by product identity, never by a display name
// or by a project's linked requirements. Empty cells do not discard a row.
export function buildScheduleProductRows(requirements = [], projects = [], options = {}) {
  const rows = new Map();
  for (const [column, items, kind] of [["requirements", requirements, "requirement"], ["projects", projects, "project"]]) {
    for (const { items: records, ...identity } of buildScheduleProductGroups(items, { ...options, kind })) {
      if (!rows.has(identity.key)) rows.set(identity.key, { ...identity, requirements: [], projects: [] });
      rows.get(identity.key)[column] = records;
    }
  }
  const sortBy = options.sortBy || "product-name";
  if (!SCHEDULE_PRODUCT_ROW_SORT_OPTIONS.some((option) => option.value === sortBy) || sortBy === "product-name") {
    return [...rows.values()].sort(compareGroups);
  }
  const priorityRanks = new Map((options.priorities || ["P0", "P1", "P2", "P3"])
    .map((priority, index) => [priority, index]));
  // Calculate once per row, not on every comparator call. Card order remains untouched.
  return [...rows.values()].map((row) => ({ row, value: rowSortValue(row, sortBy, priorityRanks) }))
    .sort((left, right) => (
      Number(left.row.type === "unassigned") - Number(right.row.type === "unassigned")
      || compareSortValues(left.value, right.value)
      || compareGroups(left.row, right.row)
    ))
    .map(({ row }) => row);
}

export function scheduleProjectProductIdentities(project, options = {}) {
  const products = projectProducts(project);
  if (!products.length) return [scheduleProductIdentity({}, "project")];
  const unique = new Map(products
    .filter((product) => !options.includeProduct || options.includeProduct(product))
    .map((product) => {
      const identity = scheduleProductIdentity(product, "project", options.catalogProducts, options.catalogLoaded);
      return [identity.key, identity];
    }));
  return [...unique.values()];
}
