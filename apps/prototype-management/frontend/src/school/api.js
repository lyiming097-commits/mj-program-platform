import { saveVersionFolders } from '@/ui/folder-upload.js';
import { readResponseBlob, trackDownload } from '@/ui/attachment-tasks.js';
import { readPreviewResponse } from '@/preview-cache.js';
import DOMPurify from 'dompurify';
import { proposalResultForm } from '../ui/proposal-result-upload.js';
import { inlineImageBlob } from '../ui/inline-image.js';
import { apiGet, apiPost, apiPatch, apiPut, apiUpload, apiUploadWithProgress, apiFetchRaw } from '@/api';
import { AUTH_FAILURE_CODES } from '@platform-ui';
import { API_BASE_URL } from '@/config';
import { applyAuthTokenRefreshFromResponse } from '@/session';
import { apiErrorMessage } from '../ui/api-errors.js';
export const BASE = '/api/prototype-management/workspace/';
export const projectStatuses = [{ value: 'prototype', label: '原型阶段' }, { value: 'developed', label: '已开发' }, { value: 'abandoned', label: '已放弃' }];
export const proposalStatuses = [{ value: 'pending', label: '待受理' }, { value: 'returned', label: '已退回' }, { value: 'processing', label: '处理中' }, { value: 'review', label: '完成待确认' }, { value: 'completed', label: '已完成' }];
export const label = (value, options) => options.find(item => item.value === value)?.label || value;
export const time = value => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '—';
export const fileMeta = (file, recycled = false) => ({ ...file, project_scope: recycled === true || file.project_scope === 'deleted' ? 'deleted' : undefined, contentType: file.type, downloadUrl: `${file.internal_project ? INTERNAL_BASE : BASE}attachments/${file.id}/content/${recycled === true || file.project_scope === 'deleted' ? '?project_scope=deleted' : ''}` });

// The shared API client's timeout controller replaces caller signals. Keep image
// transfers cancellable locally, while delegating session recovery to that client.
export async function proposalImageBlob(file, signal, recycled = false, onProgress) {
  signal.throwIfAborted();
  const controller = new AbortController();
  const abort = () => controller.abort();
  signal.addEventListener('abort', abort, { once: true });
  const timeout = window.setTimeout(abort, 15000);
  try {
    const path = fileMeta(file, recycled).downloadUrl;
    let response = await fetch(new URL(path, API_BASE_URL), { credentials: 'include', signal: controller.signal });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      signal.throwIfAborted();
      if (response.status === 401 || response.status === 403 && (AUTH_FAILURE_CODES.has(data.code) || String(data.error || data.message).includes('登录已失效'))) {
        response = await apiFetchRaw(path);
        signal.throwIfAborted();
      } else {
        const error = new Error(data.error || data.message || '图片加载失败');
        error.status = response.status;
        throw error;
      }
    }
    applyAuthTokenRefreshFromResponse(response);
    return await readResponseBlob(response, { signal: controller.signal, onProgress });
  } finally {
    window.clearTimeout(timeout);
    signal.removeEventListener('abort', abort);
  }
}
export function query(values) { return new URLSearchParams(Object.entries(values).filter(([, value]) => value !== '' && value != null).map(([key, value]) => [key, String(value)])).toString(); }
export const INTERNAL_BASE = BASE;
function projectApi(BASE) { return {
  get: (path, options = {}) => apiGet(BASE + path, null, options),
  list: (path, params, options = {}) => apiGet(BASE + path + '?' + query(params), null, options),
  post: (path, data = {}) => apiPost(BASE + path, data),
  patch: (path, data) => apiPatch(BASE + path, data),
  put: (path, data) => apiPut(BASE + path, data),
  batchProposals: (payload, signal) => apiPost(BASE+'proposals/batch/', payload, {signal,timeoutMs:60000}),
  async completeProposal(id, html, files, options = {}) {
    const form = await proposalResultForm(html, files);
    if (options.revision != null) { const payload = JSON.parse(form.get('payload')); payload.revision = options.revision; form.set('payload', JSON.stringify(payload)); }
    return (apiUploadWithProgress)(BASE + `proposals/${id}/complete/`, form, { timeoutMs: 600000, ...options });
  },
  async editExecution(id, payload, files, options = {}) {
    if (!files.length) return apiPost(BASE + `proposals/${id}/execution-revisions/`, payload);
    const form = new FormData(); form.append('payload', JSON.stringify(payload));
    files.forEach(file => form.append('files', file, file.name));
    return apiUploadWithProgress(BASE + `proposals/${id}/execution-revisions/`, form, { timeoutMs: 600000, ...options });
  },
  async resubmitProposal(id, payload, files, options = {}) {
    if (!files.length) return apiPost(BASE + `proposals/${id}/resubmit/`, payload);
    const form = new FormData(); form.append('payload', JSON.stringify(payload));
    files.forEach(file => form.append('files', file, file.name));
    return apiUploadWithProgress(BASE + `proposals/${id}/resubmit/`, form, { timeoutMs: 600000, ...options });
  },
  async createProposal(input, files, options = {}) {
    const doc = document.createElement('div'); doc.innerHTML = DOMPurify.sanitize(input.detail_html);
    const inline = [];
    for (const image of doc.querySelectorAll('img')) {
      const source = image.getAttribute('src') || '';
      if (!/^data:image\/(png|jpeg|gif|webp);base64,/i.test(source)) throw new Error('正文图片无效，请重新粘贴上传。');
      const blob = inlineImageBlob(source);
      if (blob.size > 40 * 1048576) throw new Error('粘贴图片不能超过 40 MB。');
      image.removeAttribute('src'); image.setAttribute('data-upload-index', String(inline.length));
      inline.push(new File([blob], `详情截图-${inline.length + 1}.${blob.type.split('/')[1]}`, { type: blob.type }));
    }
    if (files.length + inline.length > 20) throw new Error('截图视频与正文图片合计最多 20 个。');
    const form = new FormData(); form.append('payload', JSON.stringify({ ...input, detail_html: doc.innerHTML }));
    files.forEach(file => form.append('files', file, file.name));
    inline.forEach(file => form.append('inline_files', file, file.name));
    return (apiUploadWithProgress)(BASE + 'proposals/', form, { timeoutMs: 600000, ...options });
  },
  async updateVersion(id, payload, groups, options = {}) {
    return saveVersionFolders({ id: payload.projectId, type: BASE === INTERNAL_BASE ? 'internal' : 'school' }, payload.prototypeFolders, async (refs, options) => {
    const { prototypeFolders, projectId, ...values } = payload;
    const form = new FormData(); form.append('payload', JSON.stringify({ ...values, prototype_folders: refs }));
    Object.entries(groups).forEach(([key, files]) => files.forEach(file => form.append(key, file, file.name)));
    return apiUploadWithProgress(BASE + `versions/${id}/`, form, {
  method: 'PATCH',
  timeoutMs: 600000,
  ...options
});

    }, options);
  },
  version(projectId, notes, groups, options = {}) {
    return saveVersionFolders({ id: projectId, type: BASE === INTERNAL_BASE ? 'internal' : 'school' }, options.prototypeFolders, async (refs, options) => {
    const form = new FormData(); form.append('payload', JSON.stringify({ notes, publish: true, prototype_folders: refs }));
    Object.entries(groups).forEach(([key, files]) => files.forEach(file => form.append(key, file, file.name)));
    return (apiUploadWithProgress)(BASE + `projects/${projectId}/versions/`, form, { timeoutMs: 600000, ...options });
    }, options);
  },

}; }
export const schoolApi = projectApi(BASE);
export const internalApi = projectApi(INTERNAL_BASE);
export async function readPreviewProposals(service, query, signal) {
  const data = await service.list('proposals/', query, { signal });
  return {
    total: data.count,
    items: data.results.map(row => ({
      id: row.id, revision: row.revision, allowedActions: row.allowed_actions, canEditExecution: row.can_edit_execution,
      title: row.title, detailHtml: row.detail_html, proposalType: row.proposal_type, status: row.status,
      createdBy: row.created_by_id, creatorName: row.creator_name, createdAt: row.created_at, assigneeName: row.assignee_name,
      projectId: row.project_id, versionId: row.version_id, versionLabel: row.version_label,
      versionPreviewAvailable: row.version_preview_available,
      ...(Object.hasOwn(row, 'preview_anchor') ? { previewAnchor: row.preview_anchor } : {}),
    })),
  };
}
export async function downloadFile(file) {
  const save = blob => {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a'); anchor.href = url; anchor.download = file.name + (file.storage_type === 'folder' ? '.zip' : '');
    document.body.appendChild(anchor); anchor.click(); anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return trackDownload(file, ({ signal, onProgress } = {}) => readPreviewResponse(fileMeta(file).downloadUrl, signal, 'no-store', onProgress), save);
}

export const audit = (record, people = []) => {
  if (record.source_system === 'system') return '系统 · ' + (record.operator_name || '系统调整');
  const name = people.find(person => person.id === record.author_id)?.name || record.platform_user_id || '系统记录';
  return `${name} · ${record.source_system === 'prototype-management' ? '公司内部' : record.source_system === 'linked-account' ? '独立管理入口' : '校方系统'}${record.operator_platform_user_id && record.operator_platform_user_id !== record.platform_user_id ? ` · 代理操作者：${record.operator_name || record.operator_platform_user_id}` : ''}`;
};

export const proposalTime = value => value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : '—';

export const departmentNames = project => project?.departments?.map(d => project.departments.filter(other => other.name === d.name).length > 1 ? `${d.name}（${d.id}）` : d.name).join('、') || project?.department_name || (project?.project_type === 'internal' && project.setup_state !== 'pending' ? '仅指定人员' : '—');

// No attachment-task feedback for card images. The caller owns cancellation and identity lifetime.
async function thumbnailRead(path, signal, options = {}) {
  signal.throwIfAborted();
  const response = await apiFetchRaw(BASE+path,{cache:'no-store',...options},null,{signal,timeoutMs:15000});
  applyAuthTokenRefreshFromResponse(response);
  if(!response.ok){const data=await response.json().catch(()=>({}));const error=new Error(data.detail||data.error||(path.startsWith('annotation-scenes/')?'标注时画面读取失败':'首页缩略图读取失败'));error.status=response.status;throw error;}
  signal.throwIfAborted();return response;
}
const thumbnailState = data => ({attachmentId:data.attachment_id,versionId:data.version_id,signature:data.signature,status:data.status,error:data.error||''});
export const thumbnailApi = {
  status:async(id,signal)=>thumbnailState(await(await thumbnailRead(`attachments/${id}/thumbnail/`,signal)).json()),
  content:async(id,signature,signal)=>(await thumbnailRead(`attachments/${id}/thumbnail/content/?signature=${encodeURIComponent(signature)}`,signal)).blob(),
  retry:async(id,signal)=>thumbnailState(await(await thumbnailRead(`attachments/${id}/thumbnail/retry/`,signal,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})).json()),
};

async function sceneRead(path,signal,options={}){
 try{return await thumbnailRead(path,signal,options);}
 catch(error){if(error.data)error.message=apiErrorMessage(error.data,error.message);throw error;}
}
export const annotationScenesApi = {
 metadata:(id,signal)=>apiGet(BASE+`attachments/${id}/`,null,{signal}),
 async create(id,payload,image,signal){
  const body=new FormData();body.append('payload',JSON.stringify(payload));if(image)body.append('image',image,image.name);
  let response;try{response=await apiFetchRaw(BASE+`attachments/${id}/annotation-scenes/`,{method:'POST',body,cache:'no-store'},null,{signal,timeoutMs:60000});}catch(error){if(error.data)error.message=apiErrorMessage(error.data,error.message);throw error;}
  if(!response.ok){const data=await response.json().catch(()=>({}));const error=new Error(data.detail||JSON.stringify(data)||'标注画面保存失败');error.status=response.status;throw error;}
  signal.throwIfAborted();return response.json();
 },
 status:async(id,signal,scope)=>(await sceneRead(`annotation-scenes/${id}/${scope?'?project_scope=deleted':''}`,signal)).json(),
 content:async(id,signal,scope)=>(await sceneRead(`annotation-scenes/${id}/content/${scope?'?project_scope=deleted':''}`,signal)).blob(),
 remove:async id=>{const response=await apiFetchRaw(BASE+`annotation-scenes/${id}/`,{method:'DELETE'},null,{timeoutMs:15000});if(!response.ok)throw new Error('标注暂存清理失败，将由定时任务清理。');},
};

export const proposalExportApi = {
  candidates: (id, params, signal) => apiGet(BASE+`attachments/${id}/proposal-export/?`+query(params),null,{signal}),
  async archive(id, payload, {signal,onProgress}) {
    signal?.throwIfAborted();
    const response=await apiFetchRaw(BASE+`attachments/${id}/proposal-export/`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),cache:'no-store'},null,{signal,timeoutMs:600000});
    if(!response.ok){const data=await response.json().catch(()=>({}));const error=new Error(data.detail||data.error||JSON.stringify(data)||'导出失败');error.status=response.status;throw error;}
    signal?.throwIfAborted();return readResponseBlob(response,{signal,onProgress});
  },
};
