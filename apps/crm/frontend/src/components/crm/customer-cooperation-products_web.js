export const CUSTOMER_PRODUCT_NAMES = ['讲台', '互联板', '中控', '平台', '录播', '扩声', '家具', '线缆', '其他'];

const productKeys = ['lectern', 'interconnected-board', 'central-control', 'platform', 'recording', 'audio', 'furniture', 'cable', 'other'];
const previousNames = { 平台: '校园管理平台', 录播: '录播主机', 扩声: '扩声系统' };
const text = value => String(value ?? '').trim();

// Keep attachment slot IDs stable. New categories must never reuse a numbered
// legacy slot just because their positions in the table happen to match.
export function normalizeCustomerProducts(value = []) {
  const rows = (Array.isArray(value) ? value : []).filter(row => row && typeof row === 'object')
    .map((row, index) => ({ ...row, name: text(row.name), slotKey: text(row.slotKey) || `cooperation-product-${index + 1}` }));
  const usedKeys = new Set(rows.map(row => row.slotKey));
  const consumed = new Set();
  const current = CUSTOMER_PRODUCT_NAMES.map((name, index) => {
    let sourceIndex = rows.findIndex((row, i) => !consumed.has(i) && row.name === name);
    if (sourceIndex < 0 && previousNames[name]) {
      sourceIndex = rows.findIndex((row, i) => !consumed.has(i) && row.name === previousNames[name]);
    }
    const source = sourceIndex >= 0 ? rows[sourceIndex] : {};
    if (sourceIndex >= 0) consumed.add(sourceIndex);
    let slotKey = source.slotKey;
    if (!slotKey) {
      const base = `customer-product-${productKeys[index]}`;
      slotKey = base;
      for (let suffix = 2; usedKeys.has(slotKey); suffix += 1) slotKey = `${base}-${suffix}`;
      usedKeys.add(slotKey);
    }
    return { ...source, slotKey, name,
      status: ['can', 'cannot'].includes(source.status) ? source.status : 'unknown',
      localCompetitor: String(source.localCompetitor || ''), reason: String(source.reason || '') };
  });
  // Unmatched historical rows (including their attachment keys) survive saves,
  // but do not add obsolete categories or requirements to the current form.
  return [...current, ...rows.filter((_, index) => !consumed.has(index))];
}

export function currentCustomerProducts(products = []) {
  return CUSTOMER_PRODUCT_NAMES.map(name => products.find(row => row.name === name)).filter(Boolean);
}
