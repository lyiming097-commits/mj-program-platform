// The shared Vite preview uses the production API. Until the backend is released,
// collect every filtered page so its date sorting is still global, never page-local.
// Production builds use the backend's ORDER BY and do not call this fallback.
export async function loadDateSortedPreviewPage(apiGet, query, initial, isCurrent) {
  const batchSize = 100;
  const fetchPage = (page) => apiGet("/api/feedback/items", { ...query, page, pageSize: batchSize });
  const first = initial.totalPages === 1 ? initial : await fetchPage(1);
  if (!isCurrent()) return null;
  const items = [...first.items];
  for (let page = 2; page <= first.totalPages; page += 1) {
    const data = await fetchPage(page);
    if (!isCurrent()) return null;
    if (data.total !== first.total) throw new Error("任务列表已变化，请重试");
    items.push(...data.items);
  }
  if (items.length !== first.total || new Set(items.map((item) => item.id)).size !== first.total) {
    throw new Error("任务列表已变化，请重试");
  }
  const [field, direction] = query.dateSort.split("-");
  const key = field === "expected" ? "expectedCompletionDate" : "estimatedCompletionDate";
  items.sort((left, right) => {
    const a = left[key] || "";
    const b = right[key] || "";
    if (!a && b) return 1;
    if (a && !b) return -1;
    const byDate = a < b ? -1 : a > b ? 1 : 0;
    return byDate * (direction === "asc" ? 1 : -1)
      || Date.parse(right.createdAt) - Date.parse(left.createdAt)
      || right.id - left.id;
  });
  const totalPages = Math.max(1, Math.ceil(first.total / query.pageSize));
  const page = Math.min(query.page, totalPages);
  return {
    ...first,
    items: items.slice((page - 1) * query.pageSize, page * query.pageSize),
    page,
    pageSize: query.pageSize,
    totalPages,
    dateSort: query.dateSort,
  };
}
