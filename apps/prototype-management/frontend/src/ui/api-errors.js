// Keep wire fields on the error object, but show only actionable messages.
const metadata = new Set(['client_id', 'request_id', 'requestId', 'code', 'status', 'ok']);
export const noProposalRecipient = '当前项目没有可用负责人，请联系管理员调整后重试。';

export function apiErrorMessages(value) {
  if (typeof value === 'string') return value.trim() ? [value.trim()] : [];
  if (Array.isArray(value)) return value.flatMap(apiErrorMessages);
  if (value && typeof value === 'object') {
    return Object.entries(value).filter(([key]) => !metadata.has(key)).flatMap(([, child]) => apiErrorMessages(child));
  }
  return [];
}

export function apiErrorMessage(data, fallback = '请求失败，请稍后重试。') {
  if (!data || typeof data !== 'object') return apiErrorMessages(data).join('；') || fallback;
  const detail = apiErrorMessages(data.detail);
  const fields = data.fields && typeof data.fields === 'object' ? data.fields
    : Object.fromEntries(Object.entries(data).filter(([key]) => !['detail', 'error', 'message', 'fields'].includes(key)));
  const messages = detail.length ? detail : apiErrorMessages(fields);
  return [...new Set(messages)].join('；') || apiErrorMessages(data.error || data.message).join('；') || fallback;
}
