import { isCooperativeEquipment } from './productPriceCalculation.js';

export const PRICE_CHANGE_FIELDS = [
  ['bomPrice', 'BOM价格'], ['a0Factor', 'A0系数'], ['a1Factor', 'A1系数'], ['a1Approved', 'A1手工价'],
  ['salespersonFactor', '业务员系数'], ['dealerFactor', '经销商系数'], ['budgetFactor', '预算系数'], ['marketFactor', '市场系数'],
  ['bomLink', 'BOM链接', 'text'], ['costDescription', '成本说明', 'text'],
].map(([key, label, type = 'number']) => ({ key, label, type }));
export const FLOW_STATUSES = { draft: '草稿', first: '待价格审核', second: '待价格发布', published: '已发布', ignored: '已忽略', rejected: '已退回', withdrawn: '已撤回', partial: '部分已处理', superseded: '已被替代' };
export const CONFIG_STAGES = [{ key: 'initiation', label: '价格申请' }, { key: 'first', label: '价格审核' }, { key: 'second', label: '价格发布' }];
export const emptyFlowScopes = () => Object.fromEntries(CONFIG_STAGES.map(({ key }) => [key, { departments: [], employees: [], excludedEmployees: [] }]));
export const samePriceValue = (key, a, b) => ['bomLink', 'costDescription'].includes(key) ? String(a ?? '') === String(b ?? '')
  : a == null || a === '' || b == null || b === '' ? (a == null || a === '') && (b == null || b === '') : Number(a) === Number(b);
export const flowChanges = item => Object.fromEntries(PRICE_CHANGE_FIELDS.filter(({ key }) => Object.hasOwn(item.after, key) && !samePriceValue(key, item.before[key], item.after[key])).map(({ key }) => [key, item.after[key]]));
export function flowEntryStage(userId, members) { return members.second.some(row => row.id === userId) ? 'second' : 'first'; }
export function availableFlowEntryStages(userId, config) {
  const available = config.availableEntryStages ?? CONFIG_STAGES.filter(({ key }) =>
    (config.members?.[key] || []).some(row => String(row.id) === String(userId))).map(({ key }) => key);
  return CONFIG_STAGES.filter(({ key }) => available.includes(key)).map(({ key }) => key);
}
export function validateSingleApprovers(scopes) {
  for (const stage of ['first', 'second']) {
    if (scopes[stage].departments.length || scopes[stage].excludedEmployees.length || scopes[stage].employees.length !== 1) throw new Error('价格审核和价格发布各只能指定一位人员');
  }
}
export function itemFromProduct(product, context) {
  const before = { ...(product.priceInfo || {}) };
  const after = { ...before };
  if (isCooperativeEquipment(product.productDomain) && (before.bomPrice == null || before.bomPrice === '')
    && context.productFieldVisible?.('priceInfo.bomPrice', product.productDomain) !== false
    && context.productFieldEditable('priceInfo.a0Factor', product.productDomain)) after.a0Factor = 1;
  const imageVisible = context.productFieldVisible?.('imageData', product.productDomain) !== false;
  return { productId: product.id, productDomain: product.productDomain, name: product.shortName || product.name, model: product.model,
    shortName: product.shortName || '', imageThumb: imageVisible ? String(product.imageThumb || '') : '', imageTone: imageVisible ? String(product.imageTone || '') : '',
    kingdeeCode: product.kingdeeCode, productRevision: product.revision, remark: '', a0Remark: '', before, after, current: { ...before }, changedKeys: [],
    editableKeys: PRICE_CHANGE_FIELDS.filter(({ key }) => context.productFieldEditable(`priceInfo.${key}`, product.productDomain)).map(({ key }) => key), sourceChanged: false };
}
export function flowProductSummary(products = []) {
  const names = products.slice(0, 2).map(item => String(item.shortName || item.name || item.model || `产品 #${item.productId}`).slice(0, 45));
  const summary = names.join('、');
  return products.length > 2 ? `${summary} 等 ${products.length} 个产品` : summary;
}
export const flowPayload = flow => ({ products: flow.products.map(item => ({
  productId: item.productId, productRevision: item.productRevision, priceInfo: flowChanges(item),
  ...(Object.hasOwn(item, 'remark') ? { remark: item.remark } : {}), ...(Object.hasOwn(item, 'a0Remark') ? { a0Remark: item.a0Remark } : {}),
  ...(item.confirmSourceChange ? { confirmSourceChange: true } : {}),
})), ...(CONFIG_STAGES.some(stage => stage.key === flow.entryStage) ? { entryStage: flow.entryStage } : {}) });

// Approval edits patch the saved proposal, including an explicit return to the original price.
export function approvalProductsPayload(flow, savedProducts) {
  const saved = new Map(savedProducts.map(item => [item.productId, item]));
  return flow.products.map(item => ({
    productId: item.productId, productRevision: item.productRevision,
    priceInfo: Object.fromEntries(PRICE_CHANGE_FIELDS.filter(({ key }) => item.editableKeys?.includes(key)
      && Object.hasOwn(item.after, key) && !samePriceValue(key, saved.get(item.productId)?.after?.[key], item.after[key]))
      .map(({ key }) => [key, item.after[key]])),
    remark: item.remark || '', a0Remark: item.a0Remark || '',
  }));
}

export function publicationInputPrices(row, item = row.products[0]) {
  if (item.stageInput && typeof item.stageInput === 'object' && !Array.isArray(item.stageInput)) return { ...item.stageInput };
  // Existing APIs already return audited edits. Undo only this round's
  // publication edits until the explicit stage-input response is deployed.
  const prices = { ...item.after };
  for (const event of [...(row.events || [])].reverse()) {
    if (event.round !== row.round || event.action !== '价格发布调整产品内容') continue;
    for (const change of event.productChanges || []) {
      if (String(change.productId) !== String(item.productId)) continue;
      for (const [key, values] of Object.entries(change.priceInfo || {})) {
        if (values && Object.hasOwn(values, 'before')) prices[key] = values.before;
      }
    }
  }
  return prices;
}
