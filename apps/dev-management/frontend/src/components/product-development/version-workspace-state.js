export const VERSION_CATALOG_EXPANSION_STORAGE_KEY = "mj-dev-management.version-catalog-expansion.v1";
export const VERSION_WORKSPACE_SELECTION_STORAGE_KEY = "mj-dev-management.version-workspace-selection.v1";

function text(value) {
  return String(value ?? "").trim();
}

function positiveId(value) {
  const normalized = Number(value);
  return Number.isInteger(normalized) && normalized > 0 ? normalized : null;
}

function normalizeProductPath(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const path = {
    productDomain: text(value.productDomain),
    categoryA: text(value.categoryA),
    categoryB: text(value.categoryB),
  };
  return Object.values(path).every(Boolean) ? path : null;
}

export function getVersionWorkspaceStorage(browser = globalThis) {
  try {
    return browser?.localStorage || null;
  } catch {
    return null;
  }
}

export function loadVersionCatalogExpansion(storage) {
  if (!storage) return {};
  try {
    const saved = JSON.parse(storage.getItem(VERSION_CATALOG_EXPANSION_STORAGE_KEY) || "{}");
    if (!saved || typeof saved !== "object" || Array.isArray(saved)) return {};
    return Object.fromEntries(
      Object.entries(saved).filter(([key, value]) => typeof key === "string" && value === true),
    );
  } catch {
    return {};
  }
}

export function saveVersionCatalogExpansion(storage, expanded) {
  if (!storage) return;
  try {
    storage.setItem(VERSION_CATALOG_EXPANSION_STORAGE_KEY, JSON.stringify(expanded));
  } catch {
    // Browser storage is optional; directory expansion still works for this session.
  }
}

export function normalizeVersionWorkspaceSelection(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const productArchiveId = positiveId(value.productArchiveId);
  if (!productArchiveId) return null;
  const mainBranchId = positiveId(value.mainBranchId);
  return {
    productArchiveId,
    productPath: normalizeProductPath(value.productPath),
    mainBranchId,
    activeCanvasBranchId: mainBranchId ? positiveId(value.activeCanvasBranchId) : null,
    includeInactive: value.includeInactive === true,
  };
}

export function loadVersionWorkspaceSelection(storage) {
  if (!storage) return null;
  try {
    return normalizeVersionWorkspaceSelection(JSON.parse(
      storage.getItem(VERSION_WORKSPACE_SELECTION_STORAGE_KEY) || "null",
    ));
  } catch {
    return null;
  }
}

export function saveVersionWorkspaceSelection(storage, value) {
  if (!storage) return;
  try {
    const normalized = normalizeVersionWorkspaceSelection(value);
    if (normalized) {
      storage.setItem(VERSION_WORKSPACE_SELECTION_STORAGE_KEY, JSON.stringify(normalized));
    } else if (typeof storage.removeItem === "function") {
      storage.removeItem(VERSION_WORKSPACE_SELECTION_STORAGE_KEY);
    } else {
      storage.setItem(VERSION_WORKSPACE_SELECTION_STORAGE_KEY, "null");
    }
  } catch {
    // Browser storage is optional; workspace selection still works for this session.
  }
}

export function resolveVersionWorkspaceSelection(value, branches = [], {
  activeStatus = "active",
  iteratingType = "iterating",
  mainType = "main",
  includeInactive,
} = {}) {
  const normalized = normalizeVersionWorkspaceSelection(value);
  if (!normalized) return null;
  const visible = (branch) => (includeInactive ?? normalized.includeInactive) || branch?.status === activeStatus;
  const productBranches = branches.filter((branch) => (
    positiveId(branch?.productArchiveId) === normalized.productArchiveId
  ));
  const mainBranches = productBranches.filter((branch) => branch?.branchType === mainType && visible(branch));
  const savedMain = mainBranches.find((branch) => positiveId(branch?.id) === normalized.mainBranchId);
  const mainBranch = savedMain
    || mainBranches.find((branch) => branch?.status === activeStatus)
    || mainBranches[0]
    || null;
  const activeCanvasBranch = mainBranch && productBranches.find((branch) => (
    positiveId(branch?.id) === normalized.activeCanvasBranchId
    && positiveId(branch?.parentBranchId) === positiveId(mainBranch.id)
    && branch?.branchType === iteratingType
    && visible(branch)
  ));
  return {
    ...normalized,
    mainBranchId: positiveId(mainBranch?.id),
    activeCanvasBranchId: positiveId(activeCanvasBranch?.id),
  };
}

export function expandedVersionCatalogLeafPaths(expanded) {
  return Object.entries(expanded || {}).flatMap(([nodeKey, isExpanded]) => {
    if (!isExpanded) return [];
    try {
      const [level, productDomain, categoryA, categoryB, ...extra] = JSON.parse(nodeKey);
      if (
        level !== "categoryB"
        || extra.length
        || ![productDomain, categoryA, categoryB].every((value) => typeof value === "string" && value)
      ) return [];
      return [{ productDomain, categoryA, categoryB }];
    } catch {
      return [];
    }
  });
}
