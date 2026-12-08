// Validate server results before replacing editable state. A proxy's HTML/empty
// 200 response must never count as a successful save or crash the workspace.
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const integer = value => Number.isSafeInteger(value) && value >= 0;
const drawing = value => object(value) && typeof value.id === 'string'
  && typeof value.name === 'string' && integer(value.size) && typeof value.downloadUrl === 'string';

export function validTask(item, detail = false) {
  return object(item) && typeof item.id === 'string' && Boolean(item.id)
    && typeof item.sourceOrderId === 'string' && object(item.source) && typeof item.source.productName === 'string'
    && ['pending', 'in_progress', 'completed'].includes(item.status)
    && integer(item.revision) && item.revision > 0 && integer(item.cycle) && item.cycle > 0
    && typeof item.canManage === 'boolean' && typeof item.canEdit === 'boolean'
    && (!detail || (object(item.pendingSource) && Array.isArray(item.drafts) && item.drafts.every(drawing)
      && Array.isArray(item.deliveries) && item.deliveries.every(row => object(row) && integer(row.version)
        && Array.isArray(row.drawings) && row.drawings.every(drawing))
      && Array.isArray(item.events) && item.events.every(object)));
}

export function taskResult(data, expectedId) {
  if (data?.ok === false || !validTask(data?.item, true) || data.item.id !== expectedId) {
    throw new Error('设计服务返回数据异常，无法确认操作结果。请重新加载核对，当前输入已保留。');
  }
  return data.item;
}

export function listResult(data) {
  if (data?.ok === false || !Array.isArray(data?.items) || !data.items.every(item => validTask(item))
    || !object(data.counts) || !Object.values(data.counts).every(integer)
    || !integer(data.total) || !integer(data.page) || data.page < 1 || data.pageSize !== 30) {
    throw new Error('设计服务返回数据异常，请重试。');
  }
  return data;
}
