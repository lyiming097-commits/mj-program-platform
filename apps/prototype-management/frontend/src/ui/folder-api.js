import { apiFetchRaw, apiGet, apiPost, apiDelete, apiUploadWithProgress } from '@/api';
import { readPreviewResponse } from '@/preview-cache';
const base = file => file.buildArtifact ? `/api/prototype-management/workspace/build-artifacts/${file.id}/` : file.downloadUrl ? file.downloadUrl.replace(/content\/.*$/, '') : `/api/prototype-management/${file.internal_project ? 'internal-prototypes' : 'school'}/attachments/${file.id}/`;
const scope = file => file.project_scope === 'deleted' ? '?project_scope=deleted' : '';
/** @returns {Promise<import('./folder-types').FolderManifest>} */
export const folderManifest = async (file, signal) => JSON.parse(await (await readPreviewResponse(base(file) + 'manifest/' + scope(file), signal, 'no-store')).text());
export const folderResource = (file, id, signal) => readPreviewResponse(base(file) + `files/${id}/content/` + scope(file), signal, 'no-store');
export const folderBatch = (file, files, signal) => globalThis.__offlineFolderBatch
  ? globalThis.__offlineFolderBatch(file.id, files, file.project_scope, signal)
  : readPreviewResponse(base(file) + 'files/batch/?ids=' + files.map(f => f.id).join(',') + (scope(file) ? '&project_scope=deleted' : ''), signal, 'no-store');
export const folderPrepare = (project, payload, signal) => apiPost(`/api/prototype-management/${project.type === 'internal' ? 'internal-prototypes' : 'school'}/projects/${project.id || project}/prototype-folders/`, payload, { signal });
const stageBase = project => `/api/prototype-management/${project?.type === 'internal' ? 'internal-prototypes' : 'school'}/prototype-folders/`;
export const folderStatus = (id, signal, project) => apiGet(stageBase(project) + `${id}/`, null, { signal });
export const folderUpload = (id, form, options) => apiUploadWithProgress(stageBase(options.project) + `${id}/files/`, form, { ...options, attachmentTask: false });
export const folderDiscard = (id, project) => apiDelete(stageBase(project) + `${id}/`);

export const folderAuthorize = (file, signal) => readPreviewResponse(base(file) + scope(file), signal, 'no-store');

export async function readPreviewPublicData(file, url, method, signal) {
  const resource = file.buildArtifact ? 'build-artifacts' : 'attachments';
  const query = new URLSearchParams({ url, method });
  const response = await apiFetchRaw(`/api/prototype-management/workspace/${resource}/${encodeURIComponent(file.id)}/public-data/?${query}`,
    { cache: 'no-store' }, null, { signal, timeoutMs: 20000 });
  return response.json();
}
