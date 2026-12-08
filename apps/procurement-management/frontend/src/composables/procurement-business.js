import { inject } from 'vue';

export const procurementBusinessKey = Symbol('procurement-business');
export function useProcurementBusiness() {
  const business = inject(procurementBusinessKey);
  if (!business) throw new Error('采购业务容器尚未初始化。');
  return business;
}
