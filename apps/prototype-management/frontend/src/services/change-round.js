import { apiGet, apiPatch, apiPost } from '@/api';
import { annotationScenesApi, BASE, fileMeta } from '../school/api.js';

const collection = project => `projects/${encodeURIComponent(project)}/change-rounds/`;
const detail = id => `change-rounds/${encodeURIComponent(id)}/`;
const review = project => `projects/${encodeURIComponent(project)}/proposal-review/`;
const read = (path, signal) => apiGet(BASE + path, null, { signal, cache: 'no-store' });
const write = (path, body, signal) => apiPost(BASE + path, body, { signal });

export function reviewRouteUnavailable(error) {
  const status = Number(error.status || error.code);
  const code = error.data?.code || error.businessCode || '';
  return status === 404 && (!code || code === 'NOT_FOUND' || code === 'CHANGE_ROUND_UNAVAILABLE');
}

export const changeRoundApi = {
  reviewProjects: signal => read('proposal-review/projects/', signal),
  legacyProjects: async signal => {
    const result = [];
    for (let page = 1; ; page++) {
      const response = await read(`projects/?page=${page}`, signal);
      result.push(...response.results.filter(item => item.can_manage_project && item.lifecycle_state === 'active' && item.setup_state === 'ready'));
      if (!response.next) return result;
    }
  },
  review: (project, version, signal) => read(review(project) + (version ? `?${new URLSearchParams({ version_id: version })}` : ''), signal),
  summaryHistory: (project, page, signal) => read(`${review(project)}summary-history/?page=${page}`, signal),
  summaryResult: (project, id, revision, signal) => read(`${review(project)}summary-history/${encodeURIComponent(id)}/result/${revision ? `?revision=${revision}` : ''}`, signal),
  editReview: (project, body, signal) => apiPatch(BASE + review(project), body, { signal }),
  startReview: (project, body, signal) => write(`${review(project)}start/`, body, signal),
  retryRewrite: (id, taskId, signal) => write(`proposals/${encodeURIComponent(id)}/automatic-rewrite/retry/`, { task_id: taskId }, signal),
  list: (project, signal) => read(collection(project), signal),
  scope: (project, params, signal) => read(`${collection(project)}scope/?${new URLSearchParams(params)}`, signal),
  create: (project, body, signal) => write(collection(project), body, signal),
  detail: (id, signal) => read(detail(id), signal),
  update: (id, body, signal) => apiPatch(BASE + detail(id), body, { signal }),
  action: (id, action, body, signal) => write(`${detail(id)}${action}/`, body, signal),
  artifact: (id, signal) => read(`build-artifacts/${encodeURIComponent(id)}/`, signal),
  proposal: (id, signal) => read(`proposals/${encodeURIComponent(id)}/`, signal),
  attachment: async (id, signal) => fileMeta(await read(`attachments/${encodeURIComponent(id)}/`, signal)),
  scenes: annotationScenesApi,
};
