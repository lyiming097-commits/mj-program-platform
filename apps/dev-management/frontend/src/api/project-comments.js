import { apiGet, apiPost, apiDelete } from '@/api';
import { normalizeProductCommentAcceptors } from '@/data/product-comments';

const comment = item => ({ ...item, id: Number(item.id), acceptors: normalizeProductCommentAcceptors(item) });
const state = data => ({ count: Number(data.commentCount) || 0, revision: String(data.revision || ''),
  unacknowledgedCount: data.unacknowledgedCount,
  ...(data.item ? { item: comment(data.item) } : {}) });

export function createProjectCommentSource(projectId) {
  const root = `/api/dev-management/projects/${encodeURIComponent(projectId)}/comments`;
  async function read(params) {
    try { return await apiGet(root, params); }
    catch (error) {
      if (error.status === 404 && !['PROJECT_NOT_FOUND', 'PROJECT_COMMENT_NOT_FOUND'].includes(error.code)) {
        error.message = '项目留言服务尚未发布，暂时无法查看或发送留言。请稍后刷新重试。';
      }
      throw error;
    }
  }
  return {
    kind: 'project',
    async list(_source, _id, params) {
      const data = await read(params);
      return { ...data, items: data.items.map(comment), canComment: data.canComment === true };
    },
    async create(_source, _id, content) { return state(await apiPost(root, { content })); },
    async remove(id) { return state(await apiDelete(`${root}/${id}`)); },
    async accept(id) { return state(await apiPost(`${root}/${id}/accept`, {})); },
    async acknowledge(id) {
      try { return state(await apiPost(`${root}/${id}/acknowledge`, {})); }
      catch (error) {
        if (error.status === 404 && !['PROJECT_NOT_FOUND', 'PROJECT_COMMENT_NOT_FOUND'].includes(error.code)) {
          error.message = '当前服务暂不支持标记已知晓。';
        }
        throw error;
      }
    },
  };
}
