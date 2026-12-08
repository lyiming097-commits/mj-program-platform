import { editableDescriptionFields } from './descriptions.js';
import { SCREENSHOT_FIELD_MAP, screenshotFields } from './screenshotFields.js';

const REVIEW_KEYS = ['warehouseReviewFlag', 'warehouseReviewer', 'warehouseReviewedAt'];
const ACTUAL_KEYS = ['createdByName', 'printCount', 'stockPosted', 'postedByName', 'unitCost', 'costAmount', ...REVIEW_KEYS];
const PROGRESS_KEYS = ['receivedQuantity', 'pendingQuantity', 'remainingQuantity'];
const FEEDING_KEYS = ['requiredQuantity', 'plannedIssueQuantity', 'lossQuantity', 'receiverName', 'componentType', 'unitDosage', 'standardDosage', 'lossRate', 'scrapQuantity', 'plannedIssueDate'];

// These are presentation profiles, not API allowlists. Prefer actual document
// types and real relations over the broad "other" grouping used by list tabs.
export function snapshotDetailProfile(record, kind = 'inbound') {
  const type = record.inboundType || record.outboundType || record.type;
  if (type === '退料入库') return 'production-return';
  if (type === '采购退货') return 'purchase-return';
  if (record.kind === 'transfer' || record.transferOrderId || record.sourceType === 'transfer'
    || record.transferType && record.fromWarehouseId && record.toWarehouseId) return 'transfer';
  if (record.purchaseOrderId) return 'purchase';
  if (record.outsourcedOrderId || record.outsourcedReceiptId) return 'outsourced';
  if (record.salesRequestId || type === '销售出库') return 'sales';
  if (record.productionTaskId || record.productionRequisitionId || record.requisitionId || type === '生产领料') return kind === 'outbound' ? 'feeding' : 'production';
  if (['purchase', 'production', 'outsourced', 'sales', 'feeding'].includes(record.sourceType)) {
    return record.sourceType === 'production' && kind === 'outbound' ? 'feeding' : record.sourceType;
  }
  if (type === '其他入库') return 'other-inbound';
  if (type === '其他出库') return 'other-outbound';
  if (record.sourceType === 'other' && !type) return `other-${kind}`;
  return 'unknown';
}

function detailKeys(record, kind, actual) {
  const profile = snapshotDetailProfile(record, kind);
  let keys;
  if (['other-inbound', 'other-outbound', 'transfer'].includes(profile)) {
    keys = [false, true].flatMap(line => editableDescriptionFields(profile, line).map(field => field.key));
  } else if (profile === 'production-return') {
    // Return lines inherit descriptive snapshots from the actual issue. Demand,
    // dosage and remaining-to-issue fields describe a different operation.
    keys = screenshotFields('feeding', { actual: true }).filter(field => field.scope === 'line'
      && ![...FEEDING_KEYS, ...PROGRESS_KEYS, 'unitCost', 'costAmount'].includes(field.key)).map(field => field.key);
  } else if (profile === 'purchase-return' || profile === 'unknown') {
    keys = [];
  } else {
    keys = screenshotFields(profile, { actual }).map(field => field.key).filter(key => !ACTUAL_KEYS.includes(key));
    if (profile === 'outsourced' && kind === 'inbound') keys = keys.filter(key => !FEEDING_KEYS.includes(key));
  }
  if (actual) {
    keys.push('createdByName');
    if (profile !== 'unknown') {
      keys.push('printCount', 'postedByName', 'unitCost', 'costAmount');
      if (profile !== 'transfer') keys.push('stockPosted');
      if (['transfer', 'sales', 'other-outbound'].includes(profile) || record.warehouseReviewFlag === true || record.warehouseReview) keys.push(...REVIEW_KEYS);
    }
  }
  return [...new Set(keys)];
}

const configKey = field => field.sourceKey || field.key || field.fieldKey;
const ownKey = field => field.key || field.fieldKey;
const order = (field, fallback) => field.order ?? field.sortOrder ?? fallback;

export function canonicalDetailKey(key, configuration = []) {
  return configKey(configuration.find(field => ownKey(field) === key) || { key });
}

// Field identity, rather than its label or current value, determines duplicates.
// Configuration aliases can rename/reorder an applicable field but cannot make
// an unrelated workflow's field applicable.
export function snapshotDetailFields(record, {
  kind = 'inbound', actual = true, configuration = [], displayedHeaderKeys = [], displayedLineKeys = [],
} = {}) {
  const excluded = {
    document: new Set(displayedHeaderKeys.map(key => canonicalDetailKey(key, configuration))),
    line: new Set(displayedLineKeys.map(key => canonicalDetailKey(key, configuration))),
  };
  const fields = detailKeys(record, kind, actual).flatMap((key, index) => {
    const spec = SCREENSHOT_FIELD_MAP.get(key);
    if (!spec || excluded[spec.scope].has(key)) return [];
    const candidates = configuration.map((field, position) => ({ ...field, position }))
      .filter(field => configKey(field) === key);
    const enabled = candidates.filter(field => field.enabled !== false)
      .sort((left, right) => order(left, left.position + 10000) - order(right, right.position + 10000) || left.position - right.position);
    if (candidates.length && !enabled.length) return [];
    const override = enabled[0];
    return [{ ...spec, configKey: override ? ownKey(override) : key, label: override?.label || spec.label,
      order: order(override || {}, index + 10000) }];
  }).sort((left, right) => left.order - right.order);
  return { headers: fields.filter(field => field.scope === 'document'), columns: fields.filter(field => field.scope === 'line') };
}
