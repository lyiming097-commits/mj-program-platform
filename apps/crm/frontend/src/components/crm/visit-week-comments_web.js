import { apiGet, apiPost } from '@/api';
import { loadLoginSession } from '@/session';

const root = '/api/crm/visits/week-comments';
const previewStores = new Map();
const previewViewers = new Set();
const viewer = () => String(loadLoginSession()?.userId || '');
const key = period => `${period.month}/${period.weekStart}`;
const path = period => `${root}/${encodeURIComponent(period.employeeUserId)}/${period.month}/${period.weekStart}`;
function previewRows(period) {
  const owner = viewer();
  if (!previewStores.has(owner)) previewStores.set(owner, new Map());
  const store = previewStores.get(owner);
  if (!store.has(key(period))) store.set(key(period), []);
  return store.get(key(period));
}
async function readRequest(load, preview) {
  const startedViewer = viewer();
  try {
    const result = await load();
    if (startedViewer !== viewer()) throw new Error('登录身份已切换，请重新打开说明');
    previewViewers.delete(startedViewer); return result;
  }
  catch (error) {
    if (startedViewer !== viewer()) throw new Error('登录身份已切换，请重新打开说明');
    // Never mask auth, permission, network or server failures with a local success.
    if (!import.meta.env.DEV || error?.status !== 404) throw error;
    previewViewers.add(viewer());
    return { ...preview(), preview: true };
  }
}
export function loadVisitWeekSummary(period) {
  return readRequest(() => apiGet(`${root}/summary`, { month: period.month, weekStart: period.weekStart }), () => {
    const rows = previewRows(period), people = [...new Set(rows.map(row => row.employeeUserId))];
    return { items: people.map(employeeUserId => {
      const items = rows.filter(row => row.employeeUserId === employeeUserId);
      return { employeeUserId, count: items.length, hasUnread: items.some(row => row.isUnread), latest: items[0] };
    }) };
  });
}
export function loadVisitWeekComments(period, beforeId = '') {
  return readRequest(() => apiGet(path(period), beforeId ? { beforeId } : {}), () => {
    const items = previewRows(period).filter(row => row.employeeUserId === period.employeeUserId);
    return { items, total: items.length, hasMore: false, nextCursor: '', canComment: true };
  });
}
export async function createVisitWeekComment(period, payload) {
  if (import.meta.env.DEV && previewViewers.has(viewer())) {
    const rows = previewRows(period);
    let item = rows.find(row => row.id === payload.requestId);
    if (!item) {
      const session = loadLoginSession() || {};
      item = { id: payload.requestId, employeeUserId: period.employeeUserId, authorUserId: viewer(),
        authorName: session.name || session.userName || '当前用户', authorAvatarUrl: session.avatarUrl || '',
        createdAt: new Date().toISOString(), content: payload.content, isUnread: false };
      rows.unshift(item);
    }
    return { item, preview: true };
  }
  return apiPost(path(period), payload);
}
export async function markVisitWeekCommentsRead(period, commentIds) {
  if (import.meta.env.DEV && previewViewers.has(viewer())) {
    previewRows(period).filter(row => row.employeeUserId === period.employeeUserId && commentIds.includes(row.id))
      .forEach(row => { row.isUnread = false; });
    return { readIds: commentIds, preview: true };
  }
  return apiPost(`${path(period)}/read`, { commentIds });
}
export function weekCommentTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit',
    day: '2-digit', hour: '2-digit', minute: '2-digit' }).format(date).replaceAll('/', '-');
}
