// Finance workbook fields have one definition across tables, drawers, CSV and print.
const field = (key, label, scope = 'document', type = 'text', filter = true) => ({ key, label, scope, type, filter, width: type === 'decimal' ? 135 : 150 });
export const SCREENSHOT_FIELDS = [
  field('sourceApprovalFlag', '来源审核标志', 'document', 'boolean'),
  field('sourceClosedFlag', '来源关闭标志', 'document', 'boolean'),
  field('sourceVoidFlag', '来源作废标志', 'document', 'boolean'),
  field('sourcePostedFlag', '来源记账标志', 'document', 'boolean'),
  field('sourceRedBlue', '来源红蓝字'),
  field('sourceApprovedByName', '来源审核人'), field('sourceApprovedAt', '来源审核日期', 'document', 'date'),
  field('sourceDocumentStatus', '来源单据状态'), field('sourceExecutionStatus', '执行状态'), field('sourceRequisitionStatus', '领料标志'),
  field('releasedDate', '下达日期', 'document', 'date'), field('releasedByName', '下达人'), field('closedDate', '结案日期', 'document', 'date'), field('closedByName', '关闭人'),
  field('createdByName', '本系统制单人'), field('sourceCreatedByName', '来源制单人'), field('buyerName', '采购经办'), field('departmentName', '部门'),
  field('salespersonName', '业务员'), field('custodianName', '保管'), field('acceptorName', '验收'), field('issuerName', '发料'),
  field('documentCategory', '入出库类型'), field('summary', '摘要'), field('purpose', '用途'), field('salesMethod', '销售方式'), field('outsourcedType', '委外类型'),
  field('sourcePrintCount', '来源打印次数', 'document', 'decimal'), field('printCount', '本系统打印发起次数', 'document', 'decimal', false),
  field('warehouseReviewer', '仓库审核人', 'document', 'text', false), field('warehouseReviewedAt', '仓库审核日期', 'document', 'date', false),
  field('warehouseReviewFlag', '本系统审核标志', 'document', 'boolean'), field('stockPosted', '本系统记账标志', 'document', 'boolean'),
  field('postedByName', '本系统记账人', 'document', 'text', false),
  field('unitPrice', '原单单价', 'line', 'decimal'), field('taxInclusiveUnitPrice', '原单实际含税单价', 'line', 'decimal'), field('priceTaxTotal', '原单价税合计', 'line', 'decimal'),
  field('sourceUnitPrice', '来源单价快照', 'line', 'decimal', false), field('sourceAmount', '原单金额快照', 'line', 'decimal'),
  field('sourceTaxInclusiveUnitPrice', '原单含税单价快照', 'line', 'decimal'), field('sourcePriceTaxTotal', '原单价税合计快照', 'line', 'decimal'),
  field('projectName', '工程项目', 'line'), field('costObjectCode', '成本对象代码', 'line'), field('costObjectName', '成本对象', 'line'),
  field('productCode', '产品代码', 'line'), field('productName', '产品名称', 'line'), field('productSpecification', '产品规格型号', 'line'),
  field('auxiliaryAttribute', '辅助属性', 'line'), field('auxiliaryUnit', '辅助单位', 'line'), field('conversionRate', '换算率（快照）', 'line', 'decimal'),
  field('auxiliaryQuantity', '辅助数量（快照）', 'line', 'decimal'), field('plannedUnitPrice', '计划单价（快照）', 'line', 'decimal'), field('plannedAmount', '计划价金额（快照）', 'line', 'decimal'),
  field('planningMode', '计划模式', 'line'), field('planningTrackingNo', '计划跟踪号', 'line'), field('lineNote', '明细备注', 'line'),
  field('componentType', '子项类型', 'line'), field('unitDosage', '单位用量', 'line', 'decimal'), field('standardDosage', '标准用量', 'line', 'decimal'),
  field('lossRate', '损耗率', 'line', 'decimal'), field('scrapQuantity', '报废数量', 'line', 'decimal'), field('plannedIssueDate', '计划发料日期', 'line', 'date'),
  field('unitCost', '库存单位成本', 'line', 'decimal', false), field('costAmount', '本次已记账库存成本', 'line', 'decimal', false),
  field('receivedQuantity', '累计已记账数量', 'line', 'decimal', false), field('pendingQuantity', '待办理数量', 'line', 'decimal', false),
  field('remainingQuantity', '剩余可登记数量', 'line', 'decimal', false),
  field('requiredQuantity', '投料需求数量（来源）', 'line', 'decimal'), field('plannedIssueQuantity', '计划发料数量（来源）', 'line', 'decimal'),
  field('sourceDocumentTypeName', '源单类型'),
  field('lossQuantity', '损耗数量（来源）', 'line', 'decimal'),
  field('receiverName', '领料人'),
];
export const SCREENSHOT_FIELD_MAP = new Map(SCREENSHOT_FIELDS.map(row => [row.key, row]));
const audit = ['sourceApprovalFlag', 'sourceVoidFlag', 'sourcePostedFlag', 'sourceRedBlue'];
const auxiliary = ['auxiliaryAttribute', 'auxiliaryUnit', 'conversionRate', 'auxiliaryQuantity', 'plannedUnitPrice', 'plannedAmount', 'planningMode', 'planningTrackingNo'];
const handlers = ['createdByName', 'departmentName', 'salespersonName', 'acceptorName', 'custodianName', 'issuerName', 'receiverName'];
const amounts = ['sourceUnitPrice', 'sourceAmount'];
export const SCREENSHOT_PROFILES = {
  purchase: [...audit, 'sourceClosedFlag', 'receivedQuantity', 'pendingQuantity', 'remainingQuantity', 'unitPrice', 'taxInclusiveUnitPrice', 'priceTaxTotal', 'projectName', 'buyerName', 'sourceCreatedByName', 'closedByName', 'departmentName', 'sourceApprovedByName', 'sourceApprovedAt'],
  production: [...audit, 'sourceDocumentStatus', 'sourceExecutionStatus', 'sourceRequisitionStatus', 'receivedQuantity', 'pendingQuantity', 'remainingQuantity', 'releasedDate', 'releasedByName', 'closedDate', 'closedByName', 'sourceCreatedByName', 'custodianName', 'acceptorName', 'departmentName', 'sourceApprovedByName', 'sourceApprovedAt', 'sourcePrintCount', 'lineNote'],
  feeding: [...audit, 'sourceDocumentStatus', 'sourceExecutionStatus', 'sourceRequisitionStatus', 'documentCategory', 'departmentName', 'purpose', 'costObjectName', 'costObjectCode', 'productCode', 'productName', 'productSpecification', 'componentType', 'unitDosage', 'standardDosage', 'lossRate', 'scrapQuantity', 'plannedIssueDate', 'lineNote', 'receivedQuantity', 'pendingQuantity', 'remainingQuantity', ...auxiliary, ...amounts, 'sourceCreatedByName', 'issuerName', 'custodianName'],
  outsourced: [...audit, 'sourceClosedFlag', 'closedByName', 'sourceExecutionStatus', 'outsourcedType', 'unitPrice', 'sourceAmount', 'sourceCreatedByName', 'productCode', 'productName', 'productSpecification', 'sourceApprovedByName', 'sourceApprovedAt', 'receivedQuantity', 'pendingQuantity', 'remainingQuantity', 'departmentName', 'lineNote', ...auxiliary, 'componentType', 'unitDosage', 'standardDosage', 'lossRate', 'scrapQuantity', 'plannedIssueDate'],
  sales: [...audit, 'salesMethod', 'departmentName', ...amounts, 'warehouseReviewer', 'warehouseReviewedAt', 'sourcePrintCount', 'printCount', 'createdByName'],
  transfer: [...audit, ...auxiliary, 'sourcePrintCount', 'printCount', 'departmentName', 'salespersonName', 'acceptorName', 'custodianName', 'createdByName', 'lineNote'],
  other: [...audit, 'documentCategory', 'summary', 'purpose', 'projectName', ...auxiliary, ...amounts, ...handlers, 'sourcePrintCount', 'printCount', 'lineNote'],
  all: [...audit, 'createdByName', 'sourcePrintCount', 'printCount'],
};

export function screenshotProfile(record, kind = 'inbound') {
  if (record.sourceType && !['other','all'].includes(record.sourceType)) return record.sourceType === 'production' && kind === 'outbound' ? 'feeding' : record.sourceType;
  if (record.purchaseOrderId) return 'purchase';
  if (record.outsourcedOrderId || record.outsourcedReceiptId) return 'outsourced';
  if (record.salesRequestId || record.type === '销售出库') return 'sales';
  if (record.transferOrderId || record.kind === 'transfer') return 'transfer';
  if (record.productionTaskId || record.type === '生产领料') return kind === 'outbound' ? 'feeding' : 'production';
  return 'other';
}
export function screenshotFields(profile = 'all', { actual = false, configuration = [] } = {}) {
  let keys = SCREENSHOT_PROFILES[profile] || SCREENSHOT_PROFILES.all;
  if (['feeding','outsourced'].includes(profile)) keys=[...keys,'requiredQuantity','plannedIssueQuantity','lossQuantity','receiverName'];
  if (actual) keys = [...keys.filter(key => !['receivedQuantity','pendingQuantity','remainingQuantity'].includes(key)), 'sourceDocumentTypeName', 'createdByName', 'stockPosted', 'postedByName', 'unitCost', 'costAmount'];
  if (actual && profile === 'purchase') keys = [...keys.filter(key => !['unitPrice','taxInclusiveUnitPrice','priceTaxTotal'].includes(key)), ...amounts, 'sourceTaxInclusiveUnitPrice', 'sourcePriceTaxTotal'];
  if (actual && profile === 'outsourced') keys = [...keys.filter(key => key !== 'unitPrice'), ...amounts];
  if (profile === 'other' || profile === 'transfer' || actual || profile === 'feeding') keys = [...keys, 'warehouseReviewFlag', 'warehouseReviewer', 'warehouseReviewedAt'];
  const configured = new Map(configuration.filter(row => (row.key || row.fieldKey) === (row.sourceKey || row.key || row.fieldKey)).map(row => [row.key || row.fieldKey, row]));
  return [...new Set(keys)].map(key => {
    const spec = SCREENSHOT_FIELD_MAP.get(key), override = configured.get(key);
    return { ...spec, label: override?.label || spec.label, enabled: override?.enabled !== false, order: override?.order ?? override?.sortOrder ?? null };
  }).filter(row => row.enabled).sort((a,b) => (a.order ?? keys.indexOf(a.key) + 10000) - (b.order ?? keys.indexOf(b.key) + 10000));
}
export function rawScreenshotValue(record, line, key) {
  if (key === 'warehouseReviewer') return record.warehouseReview?.by ?? record.warehouseReview?.reviewerName ?? record.warehouseReview?.actorName;
  if (key === 'warehouseReviewedAt') return record.warehouseReview?.date ?? record.warehouseReview?.reviewedAt ?? record.warehouseReview?.occurredAt;
  if (key === 'warehouseReviewFlag') return record.warehouseReviewFlag ?? (record.warehouseReview ? true : undefined);
  if (key === 'receivedQuantity') return line?.progress?.received ?? line?.progress?.issued;
  if (key === 'pendingQuantity') return line?.progress?.pending;
  if (key === 'remainingQuantity') return line?.progress?.remaining;
  const definition = SCREENSHOT_FIELD_MAP.get(key);
  return (definition?.scope === 'line' ? line : record)?.[key];
}
export function screenshotValue(record, line, key) {
  const value = rawScreenshotValue(record, line, key);
  if (value === null || value === undefined || value === '') return '未提供';
  if (typeof value === 'boolean') return value ? '是' : '否';
  if (key === 'sourceRedBlue') return { red: '红字', blue: '蓝字' }[value] || '未提供';
  return String(value);
}
export function screenshotExportColumns(rows, kind, actual = false) {
  const keys = new Set();
  for (const row of rows) for (const field of screenshotFields(screenshotProfile(row, kind), {actual})) keys.add(field.key);
  return [...keys].map(key => SCREENSHOT_FIELD_MAP.get(key));
}
