import { headerMap } from './purchases.js';

const aliases = {
  supplierProfileId: 'supplier', buyerUserId: 'buyer', approverUserId: 'approver',
  requiredDate: 'due', requestedDueDate: 'due', itemCode: 'code', itemName: 'name', unitPrice: 'price',
  ...Object.fromEntries(Object.entries(headerMap).map(([field, apiField]) => [apiField, field])),
};

/** API paths must point to the displayed field and the correct contract line. */
export function contractFieldErrors(fields = {}, draft) {
  const result = {}, lines = {};
  for (const [path, message] of Object.entries(fields)) {
    const parts = path.split('.'), key = parts.at(-1), field = aliases[key] || key;
    if (['products', 'lines'].includes(parts[0]) && /^\d+$/.test(parts[1])) {
      const line = draft.server?.lines?.[Number(parts[1])];
      if (line && line.id !== draft.server.lineId) {
        (lines[line.id] ||= {})[field] = message;
        continue;
      }
    }
    result[field] = message;
  }
  if (Object.keys(lines).length) result.lineErrors = lines;
  return result;
}
