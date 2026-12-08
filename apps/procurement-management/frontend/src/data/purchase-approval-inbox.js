import { filterRows, uniqueFilterOptions } from '../domain/table-filters.js';

/** Older backends can preview this fix without loading any other App resources. */
export function purchaseApprovalInbox(get, list) {
  return async (params, { canApprove = false, supported = true } = {}) => {
    const { ledgerId, filters = {}, page = 1, pageSize = 20 } = params;
    const scope = ledgerId && ledgerId !== 'all' ? { ledgerId } : {};
    if (supported) {
      return await get('purchases/approvals', { ...scope, page, pageSize, filters: JSON.stringify(filters) });
    }
    const [orders, people] = await Promise.all([list('purchases', scope), get('access/people')]);
    const names = new Map(people.employees.map(person => [person.userId, person.name]));
    const all = orders.filter(order => order.status === 'pending').flatMap(order => order.lines.map(line => ({
      id: line.id, purchaseId: line.id, orderId: order.id, ledgerId: order.ledgerId,
      title: `${order.number} · ${line.itemName}`, status: canApprove ? '待审批' : '无审批权限',
      by: names.get(order.approverUserId) || order.approverUserId,
      time: order.reviews?.filter(review => review.status === 'pending').at(-1)?.createdAt || order.updatedAt,
      lineNo: line.lineNo,
    }))).sort((a, b) => (Date.parse(b.time) || 0) - (Date.parse(a.time) || 0)
      || a.orderId.localeCompare(b.orderId) || a.lineNo - b.lineNo || a.id.localeCompare(b.id));
    const rows = filterRows(all, filters, { by: { type: 'select' }, status: { type: 'select' }, time: { type: 'date-range' } });
    const totalPages = Math.max(1, Math.ceil(rows.length / pageSize)), current = Math.min(page, totalPages);
    return { items: rows.slice((current - 1) * pageSize, current * pageSize), total: rows.length,
      page: current, pageSize, totalPages, legacy: true,
      filterOptions: Object.fromEntries(['by', 'status'].map(key => [key, uniqueFilterOptions(all, key).map(option => option.value)])) };
  };
}
