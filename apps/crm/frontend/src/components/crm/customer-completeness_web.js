import { currentCustomerProducts, normalizeCustomerProducts } from './customer-cooperation-products_web.js';
export { CUSTOMER_PRODUCT_NAMES } from './customer-cooperation-products_web.js';

// Count editable business fields, not attachments, row IDs or automatic timestamps.
const emptyLabels = new Set(['-', '—', '未填写', '未评级', '无评级', '未了解']);
export const CUSTOMER_RATING_KEYS = ['localStatus', 'businessFit', 'officeScale', 'annualRevenue', 'techCapability', 'deliveryCapability', 'userRelations', 'cooperationProductRating'];
const strengthKeys = ['headcount', 'orgCompleteness', 'officeEnvironment', 'buildingQuality', 'registeredCapital', 'atmosphere',
  'businessCapability', 'leadingSalesperson', 'productDecisionMaker', 'purchaseDecisionMaker', 'bossInfluence', 'orgNotes', 'strengthNotes'];
export function hasInformation(value) {
  if (Array.isArray(value)) return value.some(hasInformation);
  if (typeof value === 'number') return Number.isFinite(value);
  if (typeof value === 'boolean') return true;
  return typeof value === 'string' && Boolean(value.trim()) && !emptyLabels.has(value.trim());
}

function result(filled, total) {
  return { filled, total, percent: total ? Math.round(filled * 100 / total) : 0 };
}

export function informationCompleteness(values) {
  return result(values.filter(hasInformation).length, values.length);
}

export function combineCompleteness(sections) {
  return result(sections.reduce((sum, section) => sum + section.filled, 0),
    sections.reduce((sum, section) => sum + section.total, 0));
}

export function customerBasicCompleteness(customer = {}) {
  return informationCompleteness([
    customer.registryProfile?.source, customer.name, customer.registryProfile?.creditNo,
    customer.categoryLevel1 || customer.categoryLevel1Id,
    customer.categoryLevel2 === '未分类' ? '' : (customer.categoryLevel2 || customer.categoryLevel2Id),
    ...(customer.addressScope === 'overseas' ? [customer.countryCode] : [customer.province, customer.city]), customer.address,
  ]);
}

function recordFieldsCompleteness(rows, target, fieldsForRow) {
  const filled = rows.reduce((sum, row) => sum + fieldsForRow(row).filter(hasInformation).length, 0);
  return result(Math.min(filled, target), target);
}

export function customerContactsCompleteness(contacts = []) {
  // Phone and WeChat are two ways to complete the same contact-method field.
  return recordFieldsCompleteness(contacts, 3 * 4, row => [row.name, [row.phone, row.wechat], row.position, row.remark]);
}

export function customerRelationshipsCompleteness(relations = []) {
  return recordFieldsCompleteness(relations, 2 * 6, row => [
    row.userName || row.userCustomerId, row.relationshipStrength, row.relationshipType,
    row.currentCustomerContact || row.currentCustomerContactId,
    row.relatedCustomerContact || row.relatedCustomerContactId, row.relationshipNote,
  ]);
}

export function cooperationProductsCompleteness(products = []) {
  return informationCompleteness(products.flatMap(product => [
    ['can', 'cannot'].includes(product.status) ? product.status : '',
    product.localCompetitor, product.reason,
  ]));
}

export function customerSummaryCompleteness(profile = {}, portrait = {}) {
  return informationCompleteness([
    Number(profile.level) > 0 ? profile.level : '', portrait.salesRating,
    profile.scope?.coverage, profile.scope?.areas, profile.scope?.focus, profile.summary,
  ]);
}

export function customerRatingCompleteness(portrait = {}, dimensionKeys = []) {
  const scores = portrait.ratingScores || {};
  const values = dimensionKeys.flatMap(key => [scores[key], scores.reasons?.[key]]);
  // A completely blank, newly added dimension is a draft row, not a new requirement.
  for (const row of portrait.customDimensions || []) {
    const fields = [row.name, row.rating, row.value];
    if (fields.some(hasInformation)) values.push(...fields);
  }
  if (hasInformation(portrait.ratingReason)) values.push(portrait.ratingReason);
  return informationCompleteness(values);
}

export function customerStrengthCompleteness(profile = {}) {
  return informationCompleteness(strengthKeys.map(key => profile.strength?.[key]));
}

export function customerRecordCompleteness(customer, contacts = [], portrait = {}, profile = {}) {
  const products = Array.isArray(portrait.cooperationProducts) ? portrait.cooperationProducts : [];
  const normalizedProducts = currentCustomerProducts(normalizeCustomerProducts(products));
  const relations = (portrait.dealerUserRelations || []).map(row => ({ ...row,
    currentCustomerContactId: row.currentCustomerContactId || row.maintainerContactId,
    currentCustomerContact: row.currentCustomerContact || row.maintainer,
    relationshipNote: row.relationshipNote || row.note,
  }));
  const ratingPortrait = { ...portrait, customDimensions: (portrait.customDimensions || []).map(row => ({ ...row,
    rating: ['高', '中', '低'].includes(row.rating) ? row.rating : '',
  })) };
  return combineCompleteness([
    customerBasicCompleteness(customer), customerContactsCompleteness(contacts),
    customerRelationshipsCompleteness(relations), cooperationProductsCompleteness(normalizedProducts),
    ...(['经销商', '大客户'].includes(customer.categoryLevel1) ? [
      customerSummaryCompleteness(profile, ratingPortrait), customerStrengthCompleteness(profile),
      customerRatingCompleteness(ratingPortrait, CUSTOMER_RATING_KEYS),
    ] : []),
  ]);
}
