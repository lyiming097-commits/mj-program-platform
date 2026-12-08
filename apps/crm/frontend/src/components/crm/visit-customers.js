import { apiGet } from '@/api';

export async function searchVisitCustomers(query = '', { limit = 20, offset = 0 } = {}) {
  try {
    const data = await apiGet('/api/crm/visits/customers', { q: query.trim(), limit, offset });
    return { items: Array.isArray(data.items) ? data.items : [], hasMore: Boolean(data.hasMore) };
  } catch (error) {
    if (Number(error?.status) === 404) throw new Error('全局客户搜索接口尚未发布，请待统一部署后使用');
    throw error;
  }
}

export function visitCustomerOwnerLabel(customer) {
  if (customer?.isOwnCustomer === true) return '我的客户';
  if (customer?.isPublic === true) return '公海客户';
  return customer?.owner ? `业务员：${customer.owner}` : '未分配业务员';
}

export function visitCustomerSummary(customer) {
  return [visitCustomerOwnerLabel(customer), [customer?.province, customer?.city].filter(Boolean).join(' / '),
    customer?.categoryLevel2 || customer?.categoryLevel1].filter(Boolean).join(' · ');
}
