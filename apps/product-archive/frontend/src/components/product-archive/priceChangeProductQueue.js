const changedQueue = () => new Error('产品列表已变化，请刷新后重试');

export async function loadPriceChangeProductQueue(fetchPage, isCurrent = () => true) {
  const items = [], seen = new Set();
  let total, totalPages;
  for (let page = 1; totalPages === undefined || page <= totalPages; page++) {
    if (!isCurrent()) return null;
    let response;
    try { response = await fetchPage(page); }
    catch (error) {
      if (!isCurrent()) return null;
      throw error;
    }
    if (!isCurrent()) return null;
    if (!response || !Array.isArray(response.items)
      || !Number.isSafeInteger(response.total) || response.total < 0
      || !Number.isSafeInteger(response.totalPages) || response.totalPages < 1
      || response.page !== page) throw changedQueue();
    if (page === 1) { total = response.total; totalPages = response.totalPages; }
    if (response.total !== total || response.totalPages !== totalPages
      || (!response.items.length && (total !== 0 || totalPages !== 1))) throw changedQueue();
    for (const item of response.items) {
      const id = item.queueItemId ?? item.id;
      if (id != null) {
        if (seen.has(id)) throw changedQueue();
        seen.add(id);
      }
      items.push(item);
    }
    if (items.length > total) throw changedQueue();
  }
  if (items.length !== total) throw changedQueue();
  return { items, total };
}
