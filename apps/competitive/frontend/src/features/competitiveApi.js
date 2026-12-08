import {
  apiDelete,
  apiFetchRaw,
  apiGet,
  apiPatch,
  apiPost,
  apiUpload,
} from "@/api";
import { API_BASE_URL } from "@/config";
import { UPLOAD_TIMEOUT_MS, validateUploadFiles } from "@/features/uploadLimits";

const API_ROOT = "/api/competitive";
const PRODUCT_CACHE_TTL_MS = 60_000;
const BOARD_SUMMARY_CACHE_TTL_MS = 15_000;

let allProductsCache = null;
let allProductsCachedAt = 0;
let allProductsPromise = null;
let productOptionsCache = null;
let productOptionsCachedAt = 0;
let productOptionsPromise = null;
let boardSummaryCache = null;
let boardSummaryCachedAt = 0;
let boardSummaryPromise = null;
let mapConfigCache = null;
let mapConfigPromise = null;

function endpoint(path) {
  return `${API_ROOT}${path}`;
}

function normalizeError(error) {
  const detail = error?.data?.detail;
  if (typeof detail === "string") error.message = detail;
  if (detail?.error) error.message = detail.error;
  return error;
}

async function call(operation) {
  try {
    return await operation();
  } catch (error) {
    throw normalizeError(error);
  }
}

function params(values) {
  return Object.fromEntries(
    Object.entries(values).filter(([, value]) => value !== undefined && value !== ""),
  );
}

async function fetchRemainingPages(totalPages, fetchPage) {
  const items = [];
  const batchSize = 8;
  for (let start = 2; start <= totalPages; start += batchSize) {
    const end = Math.min(start + batchSize, totalPages + 1);
    const pages = await Promise.all(
      Array.from({ length: end - start }, (_, index) => fetchPage(start + index)),
    );
    pages.forEach((page) => items.push(...page.items));
  }
  return items;
}

export function fetchSession() {
  return call(() => apiGet(endpoint("/session/")));
}

export function fetchPermissions() {
  return call(() => apiGet(endpoint("/permissions/current")));
}

export function fetchSidebarMetrics() {
  return call(() => apiGet(endpoint("/sidebar-metrics")));
}

export function fetchBootstrap() {
  return call(() => apiGet(endpoint("/bootstrap")));
}

export function fetchExpirySummary() {
  return call(() => apiGet(endpoint("/expiry-summary"), { days: 30 }));
}

export function fetchProducts(input = {}, { force = false } = {}) {
  return call(() =>
    apiGet(endpoint("/products"), params(input), force ? { cache: "no-store" } : {}),
  );
}

export async function fetchAllProducts({ force = false } = {}) {
  if (!force && allProductsCache && Date.now() - allProductsCachedAt < PRODUCT_CACHE_TTL_MS) {
    return allProductsCache;
  }
  if (!force && allProductsPromise) return allProductsPromise;
  allProductsPromise = (async () => {
    const firstPage = await fetchProducts(
      { page: 1, pageSize: 100 },
      { force },
    );
    const items = [...firstPage.items];
    if (firstPage.pages > 1) {
      items.push(
        ...(await fetchRemainingPages(firstPage.pages, (page) =>
          fetchProducts({ page, pageSize: 100 }, { force }),
        )),
      );
    }
    allProductsCache = items;
    allProductsCachedAt = Date.now();
    return items;
  })();
  try {
    return await allProductsPromise;
  } finally {
    allProductsPromise = null;
  }
}

export async function fetchProductOptions({ force = false } = {}) {
  if (!force && productOptionsCache && Date.now() - productOptionsCachedAt < PRODUCT_CACHE_TTL_MS) {
    return productOptionsCache;
  }
  if (!force && productOptionsPromise) return productOptionsPromise;
  productOptionsPromise = call(() =>
    apiGet(endpoint("/products/options"), null, force ? { cache: "no-store" } : {}),
  );
  try {
    productOptionsCache = await productOptionsPromise;
    productOptionsCachedAt = Date.now();
    return productOptionsCache;
  } finally {
    productOptionsPromise = null;
  }
}

export async function fetchCompetitorBoardSummary({ force = false } = {}) {
  if (!force && boardSummaryCache && Date.now() - boardSummaryCachedAt < BOARD_SUMMARY_CACHE_TTL_MS) {
    return boardSummaryCache;
  }
  if (!force && boardSummaryPromise) return boardSummaryPromise;
  boardSummaryPromise = call(() =>
    apiGet(
      endpoint("/competitors/board-summary"),
      null,
      force ? { cache: "no-store" } : {},
    ),
  );
  try {
    const result = await boardSummaryPromise;
    boardSummaryCache = result.items || [];
    boardSummaryCachedAt = Date.now();
    return boardSummaryCache;
  } finally {
    boardSummaryPromise = null;
  }
}

export function invalidateBoardDataCache() {
  allProductsCache = null;
  allProductsCachedAt = 0;
  productOptionsCache = null;
  productOptionsCachedAt = 0;
  boardSummaryCache = null;
  boardSummaryCachedAt = 0;
}

export function fetchProductDetail(id) {
  return call(() => apiGet(endpoint(`/products/${id}`)));
}

export function fetchCompetitors(input = {}, { force = false } = {}) {
  return call(() =>
    apiGet(endpoint("/competitors"), params(input), force ? { cache: "no-store" } : {}),
  );
}

export async function fetchAllCompetitors(input = {}, { force = false } = {}) {
  const firstPage = await fetchCompetitors(
    { ...input, page: 1, pageSize: 100 },
    { force },
  );
  const items = [...firstPage.items];
  if (firstPage.pages > 1) {
    items.push(
      ...(await fetchRemainingPages(firstPage.pages, (page) =>
        fetchCompetitors({ ...input, page, pageSize: 100 }, { force }),
      )),
    );
  }
  return items;
}

export function fetchCompetitorDetail(id, versionId = "") {
  return call(() => apiGet(
    endpoint(`/competitors/${id}/detail`),
    params({ versionId }),
  ));
}

export async function updateCompetitor(id, payload) {
  const result = await call(() => apiPatch(endpoint(`/competitors/${id}`), payload));
  invalidateBoardDataCache();
  return result;
}

export function fetchSubmissions(input = {}, mine = false) {
  const suffix = mine ? "/submissions/mine" : "/submissions";
  return call(() => apiGet(endpoint(suffix), params(input)));
}

export async function fetchAllSubmissions(input = {}, mine = false) {
  const firstPage = await fetchSubmissions(
    { ...input, page: 1, pageSize: 100 },
    mine,
  );
  const items = [...firstPage.items];
  for (let page = 2; page <= firstPage.pages; page += 1) {
    items.push(
      ...(await fetchSubmissions({ ...input, page, pageSize: 100 }, mine)).items,
    );
  }
  return items;
}

export function fetchSubmission(id) {
  return call(() => apiGet(endpoint(`/submissions/${id}`)));
}

export function patchSubmission(id, payload) {
  return call(() => apiPatch(endpoint(`/submissions/${id}`), payload));
}

export function returnSubmission(id, submission, reviewComment) {
  return call(() =>
    apiPost(endpoint(`/submissions/${id}/return`), { submission, reviewComment }),
  );
}

export function resubmitSubmission(id) {
  return call(() => apiPost(endpoint(`/submissions/${id}/resubmit`)));
}

export async function createCompetitor(id, submission) {
  const result = await call(() =>
    apiPost(endpoint(`/submissions/${id}/create-competitor`), { submission }),
  );
  invalidateBoardDataCache();
  return result;
}

export async function mergeSubmission(id, resolution) {
  const response = await call(() =>
    apiPost(endpoint(`/submissions/${id}/merge`), resolution),
  );
  invalidateBoardDataCache();
  return response;
}

export function extendSubmission(id, expires) {
  return call(() =>
    apiPost(endpoint(`/submissions/${id}/extend-expiry`), { expires }),
  );
}

export async function deleteCompetitor(id) {
  const result = await call(() => apiDelete(endpoint(`/competitors/${id}`)));
  invalidateBoardDataCache();
  return result;
}

export function createSubmission(payload, files = []) {
  validateUploadFiles(files);
  const form = new FormData();
  form.append("payload", JSON.stringify(payload));
  files.forEach((file) => form.append("files", file));
  return call(() => apiUpload(endpoint("/submissions"), form, { timeoutMs: UPLOAD_TIMEOUT_MS }));
}

export function fetchLatestDraft() {
  return call(() => apiGet(endpoint("/drafts/latest")));
}

export function saveCollectionDraft(payload, files = [], draftId = "") {
  validateUploadFiles(files);
  const form = new FormData();
  form.append("payload", JSON.stringify(payload));
  if (draftId) form.append("draftId", draftId);
  files.forEach((file) => form.append("files", file));
  return call(() => apiUpload(endpoint("/drafts"), form, { timeoutMs: UPLOAD_TIMEOUT_MS }));
}

export function deleteCollectionDraft(id) {
  return call(() => apiDelete(endpoint(`/drafts/${id}`)));
}

export function addAttachment(submissionId, file, category) {
  validateUploadFiles([file]);
  const form = new FormData();
  form.append("file", file);
  form.append("category", category);
  return call(() =>
    apiUpload(endpoint(`/submissions/${submissionId}/attachments`), form, { timeoutMs: UPLOAD_TIMEOUT_MS }),
  );
}

export function patchAttachment(submissionId, attachmentId, category) {
  return call(() =>
    apiPatch(
      endpoint(`/submissions/${submissionId}/attachments/${attachmentId}`),
      { category },
    ),
  );
}

export function deleteAttachment(submissionId, attachmentId) {
  return call(() =>
    apiDelete(endpoint(`/submissions/${submissionId}/attachments/${attachmentId}`)),
  );
}

export function fetchSettings() {
  return call(() => apiGet(endpoint("/settings")));
}

export function createSetting(payload) {
  return call(() => apiPost(endpoint("/settings/items"), payload));
}

export function patchSetting(id, payload) {
  return call(() => apiPatch(endpoint(`/settings/items/${id}`), payload));
}

export function fetchPermissionRules() {
  return call(() => apiGet(endpoint("/permissions")));
}

export function fetchPermissionDirectory() {
  return call(() => apiGet(endpoint("/permissions/directory")));
}

export function savePermissionRules(items, revision, orgRevision) {
  return call(() =>
    apiPost(endpoint("/permissions"), { items, revision, orgRevision }),
  );
}

export async function fetchMapConfig() {
  if (mapConfigCache) return mapConfigCache;
  if (mapConfigPromise) return mapConfigPromise;
  mapConfigPromise = call(() => apiGet(endpoint("/location/map-config")));
  try {
    mapConfigCache = await mapConfigPromise;
    return mapConfigCache;
  } finally {
    mapConfigPromise = null;
  }
}

export function attachmentUrl(submissionId, attachmentId, download = false) {
  const url = new URL(
    endpoint(`/submissions/${submissionId}/attachments/${attachmentId}/content`),
    API_BASE_URL,
  );
  if (download) url.searchParams.set("download", "1");
  return url.toString();
}

export function productImageUrl(productId, variant = "thumbnail") {
  const url = new URL(endpoint(`/products/${productId}/image`), API_BASE_URL);
  url.searchParams.set("variant", variant === "preview" ? "preview" : "thumbnail");
  return url.toString();
}

export async function fetchProtectedMedia(url) {
  return call(async () => {
    const response = await apiFetchRaw(url, {}, null, { timeoutMs: 60_000 });
    return response.blob();
  });
}

export async function downloadProtectedMedia(url, filename) {
  const blob = await fetchProtectedMedia(url);
  const objectUrl = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = filename || "附件";
    link.style.display = "none";
    document.body.appendChild(link);
    try { link.click(); } finally { link.remove(); }
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  }
}
