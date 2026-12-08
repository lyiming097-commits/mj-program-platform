import { projectCycle } from "./project-cycle.js";

export function scheduleResourceState() {
  return { loaded: false, loading: false, error: null };
}

// Each resource owns its request and write revision; another column never blocks it.
export function createScheduleResource({ state, fetch, commit, isActive }) {
  let revision = 0;
  let request = null;

  function invalidate() {
    revision += 1;
    request = null;
    state.loading = false;
  }

  function load() {
    if (!isActive()) return Promise.resolve(false);
    if (request) return request;
    const currentRevision = ++revision;
    const current = () => currentRevision === revision && isActive();
    state.loading = true;
    const pending = Promise.resolve().then(() => fetch({ isCurrent: current })).then((data) => {
      if (!current()) return false;
      commit(data);
      state.loaded = true;
      state.error = null;
      return true;
    }).catch((error) => {
      if (current()) state.error = error;
      return false;
    }).finally(() => {
      if (currentRevision === revision) state.loading = false;
      if (request === pending) request = null;
    });
    request = pending;
    return pending;
  }

  return { load, invalidate };
}

const PROJECT_SUMMARY_FIELDS = [
  "id", "projectNo", "name", "type", "projectType", "status", "progress", "risk", "projectRiskOverride",
  "ownerUserId", "owner", "start", "due", "currentStageId", "productSource",
  "productArchiveId", "customTreeId", "customProductId", "customProduct", "productPath",
  "productIsActive", "productDomain", "productCategoryA", "productCategoryB", "product",
  "productKingdeeCode", "requirementIds", "softwareDefectIds", "createdAt", "updatedAt",
  "products",
];

export function scheduleProjectSummary(project) {
  return {
    ...Object.fromEntries(PROJECT_SUMMARY_FIELDS.map((key) => [key, project[key]])),
    cycle: projectCycle(project),
    requirementIds: [...(project.requirementIds || [])],
    softwareDefectIds: [...(project.softwareDefectIds || [])],
    ...(Array.isArray(project.products) ? { products: project.products.map((product) => ({
      ...product,
      ...(Array.isArray(product.productPath) ? { productPath: product.productPath.map((entry) => ({ ...entry })) } : {}),
      ...(product.customProduct ? { customProduct: { ...product.customProduct } } : {}),
    })) } : {}),
    _scheduleSummary: true,
  };
}

export function scheduleDetailSnapshot(item) {
  return JSON.parse(JSON.stringify(item));
}
