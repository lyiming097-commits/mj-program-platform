export const PLATFORM_FEEDBACK_CREATE_EVENT = "platform-feedback-create";
export const PLATFORM_FEEDBACK_CREATED_EVENT = "platform-feedback-created";
export const PLATFORM_FEEDBACK_DEFAULT_LIMIT = 20;
export const PLATFORM_FEEDBACK_MAX_LIMIT = 100;
export const PLATFORM_FEEDBACK_MAX_SOURCE_SUMMARIES = 100;

function normalizedText(value) {
  return String(value ?? "").trim();
}

function routePath(value) {
  const text = normalizedText(value);
  if (!text) return "";
  try {
    return new URL(text, "https://platform.invalid").pathname;
  } catch {
    return text.split(/[?#]/, 1)[0];
  }
}

function firstPathSegment(value) {
  return routePath(value).split("/").filter(Boolean)[0] || "";
}

function normalizedLimit(value) {
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < 1 || parsed > PLATFORM_FEEDBACK_MAX_LIMIT) {
    throw new RangeError(`limit must be an integer between 1 and ${PLATFORM_FEEDBACK_MAX_LIMIT}`);
  }
  return parsed;
}

function normalizedOffset(value) {
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < 0) {
    throw new RangeError("offset must be a non-negative integer");
  }
  return parsed;
}

function normalizedSourceIds(values) {
  const sourceIds = [];
  const seen = new Set();
  for (const value of Array.isArray(values) ? values : []) {
    const sourceId = normalizedText(value);
    if (!sourceId) throw new TypeError("sourceIds cannot contain an empty value");
    if (!seen.has(sourceId)) {
      seen.add(sourceId);
      sourceIds.push(sourceId);
    }
  }
  if (!sourceIds.length || sourceIds.length > PLATFORM_FEEDBACK_MAX_SOURCE_SUMMARIES) {
    throw new RangeError(`sourceIds must contain between 1 and ${PLATFORM_FEEDBACK_MAX_SOURCE_SUMMARIES} values`);
  }
  return sourceIds;
}

export function inferPlatformFeedbackAppId({ baseUrl = "", pathname = "" } = {}) {
  const normalizedBaseUrl = normalizedText(baseUrl);
  const baseAppId = firstPathSegment(normalizedBaseUrl);
  const appId = baseAppId
    || (normalizedBaseUrl ? "portal" : firstPathSegment(pathname) || "portal");
  return appId === "feedback" ? "" : appId;
}

export function normalizePlatformFeedbackContext({ appId = "", sourceId = "" } = {}) {
  const normalizedAppId = normalizedText(appId);
  return {
    appId: normalizedAppId,
    sourceId: normalizedAppId ? normalizedText(sourceId) : "",
  };
}

function normalizedFeedbackRequest(value) {
  if (!value || typeof value !== "object") {
    return { sourceId: normalizedText(value) };
  }
  const detail = { sourceId: normalizedText(value.sourceId) };
  for (const key of ["sourceTypeLabel", "sourceLabel", "initialTitle", "titleHint"]) {
    const text = normalizedText(value[key]);
    if (text) detail[key] = text;
  }
  return detail;
}

export function requestPlatformFeedback(sourceIdOrContext = "", eventTarget = globalThis.window) {
  if (!eventTarget?.dispatchEvent || typeof globalThis.CustomEvent !== "function") return false;
  eventTarget.dispatchEvent(new CustomEvent(PLATFORM_FEEDBACK_CREATE_EVENT, {
    detail: normalizedFeedbackRequest(sourceIdOrContext),
  }));
  return true;
}

export function buildPlatformFeedbackLatestItemsUrl(options = {}) {
  const {
    appId,
    limit = PLATFORM_FEEDBACK_DEFAULT_LIMIT,
    offset = 0,
  } = options;
  const normalizedAppId = normalizedText(appId);
  if (!normalizedAppId) throw new TypeError("appId is required");
  const searchParams = new URLSearchParams({ limit: String(normalizedLimit(limit)) });
  const normalizedOffsetValue = normalizedOffset(offset);
  if (normalizedOffsetValue) searchParams.set("offset", String(normalizedOffsetValue));
  if (
    Object.prototype.hasOwnProperty.call(options, "sourceId")
    && options.sourceId !== undefined
    && options.sourceId !== null
  ) {
    searchParams.set("sourceId", normalizedText(options.sourceId));
  }
  return `/api/feedback/apps/${encodeURIComponent(normalizedAppId)}/items?${searchParams.toString()}`;
}

export function loadPlatformFeedbackLatestItems(request, options = {}) {
  if (typeof request !== "function") throw new TypeError("request must be a function");
  return request(buildPlatformFeedbackLatestItemsUrl(options));
}

export function buildPlatformFeedbackSourceSummariesUrl({ appId, sourceIds } = {}) {
  const normalizedAppId = normalizedText(appId);
  if (!normalizedAppId) throw new TypeError("appId is required");
  const searchParams = new URLSearchParams();
  normalizedSourceIds(sourceIds).forEach(sourceId => searchParams.append("sourceId", sourceId));
  return `/api/feedback/apps/${encodeURIComponent(normalizedAppId)}/source-summaries?${searchParams.toString()}`;
}

export function loadPlatformFeedbackSourceSummaries(request, options = {}) {
  if (typeof request !== "function") throw new TypeError("request must be a function");
  return request(buildPlatformFeedbackSourceSummariesUrl(options));
}

export function indexPlatformFeedbackBySource(items = []) {
  const index = new Map();
  for (const item of Array.isArray(items) ? items : []) {
    if (!item || typeof item !== "object") continue;
    const sourceId = normalizedText(item.sourceId ?? item.source_id);
    const sourceItems = index.get(sourceId);
    if (sourceItems) sourceItems.push(item);
    else index.set(sourceId, [item]);
  }
  return index;
}
