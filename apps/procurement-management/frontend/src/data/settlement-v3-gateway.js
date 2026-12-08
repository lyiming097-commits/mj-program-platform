import { apiGet, apiPost, apiPut, apiUpload, apiFetchRaw } from '../api.js';
import { API } from './server/common.js';
import { settlementCommand, sourceOriginOptions } from '../domain/settlement-v3.js';
export { settlementCommand } from '../domain/settlement-v3.js';
const root = `${API}/settlement`;
export function createSettlementV3Gateway() {
  return {
    page: (kind, params) => apiGet(`${root}/v3/${kind}`, params),
    sourceOrigins: async (params, search = '') => {
      // Category candidates come from the full authorised expense scope, not
      // the current source page or its own selected origin filter.
      const { ledgerId, month, dateFrom, dateTo, dateType } = params;
      const result = await apiGet(`${root}/v3/expenses`, {
        ledgerId, month, dateFrom, dateTo, ...(dateType === 'created_at' ? { dateType } : {}), page: 1, pageSize: 20,
      });
      if (!Array.isArray(result.candidates?.category)) throw new Error('来源单据候选读取失败，请重试');
      return { items: sourceOriginOptions(result.candidates.category, search), hasMore: false };
    },
    detail: (kind, id) => apiGet(`${root}/v3-details/${kind}/${id}`, { flowVersion: 3 }),
    source: (kind, id) => apiGet(`${root}/sources/${kind}/${id}`),
    get: (path, params) => apiGet(`${root}/${path}`, params),
    post: (path, body, version) => apiPost(`${root}/${path}`, settlementCommand(body, version)),
    put: (path, body, version) => apiPut(`${root}/${path}`, settlementCommand(body, version)),
    people: () => apiGet(`${API}/access/people`),
    files: (kind, id) => apiGet(`${API}/attachments/`, { objectType: kind, objectId: id }),
    registerAdvance: (body, files, version) => {
      const form = new FormData();
      form.append('payload', JSON.stringify(settlementCommand(body, version)));
      files.forEach(file => form.append('files', file, file.name));
      return apiUpload(`${root}/advances`, form);
    },
    upload: (kind, id, file, version, operationId = crypto.randomUUID()) => {
      const form = new FormData();
      form.append('objectType', kind); form.append('objectId', id); form.append('file', file, file.name); form.append('expectedVersion', String(version));
      form.append('operationId', operationId);
      return apiUpload(`${API}/attachments/`, form);
    },
    download: async (path, filename) => {
      const response = await apiFetchRaw(`${root}/${path}`);
      if (!response.ok) throw new Error('下载失败，请重新核对权限和文件状态');
      const blob = await response.blob(), url = URL.createObjectURL(blob);
      const anchor = document.createElement('a'); anchor.href = url; anchor.download = filename; anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
    stage: (file,ledgerId,operationId) => {const form=new FormData();form.append('file',file,file.name);form.append('ledgerId',ledgerId);form.append('operationId',operationId);form.append('flowVersion','3');return apiUpload(`${root}/recognition-upload`,form);},
    ticketUrl: id => `${root}/requests/${id}/ticket`,
  };
}
