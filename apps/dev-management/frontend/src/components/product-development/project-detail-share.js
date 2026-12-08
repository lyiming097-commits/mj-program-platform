export const PROJECTS_PATH = "/dev-management/projects/";
export const PROJECT_DETAIL_PROJECT_PARAM = "projectId";
export const PROJECT_DETAIL_STAGE_PARAM = "stageId";

function normalizeShareId(value) {
  const normalized = String(value ?? "").trim();
  return /^[1-9]\d*$/.test(normalized) ? normalized : "";
}

export function parseProjectDetailSearch(search = "") {
  const params = new URLSearchParams(search);
  const rawProjectId = params.get(PROJECT_DETAIL_PROJECT_PARAM) || "";
  const rawStageId = params.get(PROJECT_DETAIL_STAGE_PARAM) || "";
  const projectId = normalizeShareId(rawProjectId);
  const stageId = normalizeShareId(rawStageId);
  const hasProjectParam = params.has(PROJECT_DETAIL_PROJECT_PARAM);
  const hasStageParam = params.has(PROJECT_DETAIL_STAGE_PARAM);

  return {
    projectId,
    stageId,
    hasProjectParam,
    hasStageParam,
    valid: (!hasProjectParam || Boolean(projectId))
      && (!hasStageParam || Boolean(stageId))
      && (Boolean(projectId) || !hasStageParam),
  };
}

function projectDetailUrl(currentUrl) {
  return new URL(currentUrl, "http://localhost");
}

export function buildProjectDetailUrl({ currentUrl, projectId, stageId = "" }) {
  const url = projectDetailUrl(currentUrl);
  url.pathname = PROJECTS_PATH;
  url.searchParams.set(PROJECT_DETAIL_PROJECT_PARAM, normalizeShareId(projectId));
  url.searchParams.delete(PROJECT_DETAIL_STAGE_PARAM);
  const normalizedStageId = normalizeShareId(stageId);
  if (normalizedStageId) url.searchParams.set(PROJECT_DETAIL_STAGE_PARAM, normalizedStageId);
  return url.toString();
}

export function clearProjectDetailUrl(currentUrl) {
  const url = projectDetailUrl(currentUrl);
  url.searchParams.delete(PROJECT_DETAIL_PROJECT_PARAM);
  url.searchParams.delete(PROJECT_DETAIL_STAGE_PARAM);
  return url.toString();
}
