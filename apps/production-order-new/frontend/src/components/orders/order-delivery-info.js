export const DEFAULT_DELIVERY_TIME_TEXT = '发货日期：客户进行预付款后25天内完成发货。';

// Convert historical structured terms once; subsequent edits remain literal text.
export function deliveryTimeText(delivery = {}) {
  const date = String(delivery.date || '').trim();
  const days = String(delivery.standardLeadDays ?? '').trim();
  const text = String(delivery.leadTimeText ?? '');
  if (date || (days && Number(days) > 0)) {
    return [
      date ? `发货日期：${date}` : '',
      days && Number(days) > 0 ? `标准货期：${days}天` : '',
      text,
    ].filter(Boolean).join('；');
  }
  return Object.hasOwn(delivery, 'leadTimeText') ? text : DEFAULT_DELIVERY_TIME_TEXT;
}
