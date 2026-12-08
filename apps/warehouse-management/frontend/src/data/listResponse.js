export const INVALID_LIST_RESPONSE = "INVALID_LIST_RESPONSE";

function responseError(message, details = {}) {
  const error = new Error(message);
  error.code = INVALID_LIST_RESPONSE;
  Object.assign(error, details);
  return error;
}

function validNonNegativeInteger(value) {
  const number = Number(value);
  return Number.isInteger(number) && number >= 0;
}

export function validateListResponse(response, { paginated = false } = {}) {
  if (!response || typeof response !== "object" || Array.isArray(response)) {
    throw responseError("返回数据格式异常，请重试");
  }
  if (response.ok === false) {
    throw responseError(response.error || response.message || "返回数据格式异常，请重试");
  }
  if (!Array.isArray(response.items)) {
    throw responseError("返回数据格式异常，请重试");
  }
  if (!paginated) return response;

  const pagination = response.pagination;
  if (!pagination || typeof pagination !== "object"
    || !validNonNegativeInteger(pagination.page)
    || Number(pagination.page) < 1
    || !validNonNegativeInteger(pagination.pageSize)
    || Number(pagination.pageSize) < 1
    || !validNonNegativeInteger(pagination.total)) {
    throw responseError("返回数据格式异常，请重试");
  }
  return response;
}
