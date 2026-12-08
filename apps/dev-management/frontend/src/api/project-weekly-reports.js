import { apiGet, apiPost, apiPatch, apiDelete } from '@/api';
import { receiveWeeklySummary } from '@/components/product-development/weekly-report-state.js';
export { receiveWeeklySummary } from '@/components/product-development/weekly-report-state.js';

const root = (projectId) => `/api/dev-management/projects/${encodeURIComponent(projectId)}/weekly-reports`;
export async function listProjectWeeklyReports(projectId) {
  const first = await apiGet(root(projectId), { pageSize: 100 });
  const items = [...(first.items || [])];
  for (let page = 2; page <= Number(first.totalPages || 1); page += 1) {
    const next = await apiGet(root(projectId), { pageSize: 100, page });
    items.push(...(next.items || []));
  }
  return { ...first, items, current: receiveWeeklySummary(first.current) };
}
export const saveProjectWeeklyReport = (projectId, reportId, body) => reportId
  ? apiPatch(`${root(projectId)}/${reportId}`, body)
  : apiPost(root(projectId), body);
export const deleteProjectWeeklyReport = (projectId, reportId, body) => apiDelete(`${root(projectId)}/${reportId}`, { body });
export const discardWeeklyReportUpload = (attachmentId) => apiDelete(`/api/dev-management/attachments/${attachmentId}`);
