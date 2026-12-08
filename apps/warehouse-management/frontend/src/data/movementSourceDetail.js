import { describeQuantities, formatQuantity } from "../utils/quantities.js";
import { formatDate } from "../utils/dateTime.js";
import { SCREENSHOT_FIELD_MAP, screenshotValue } from './finance/screenshotFields.js';
import { snapshotDetailFields } from './finance/detailFields.js';

const LINE_FIELDS = new Set(["code", "name", "spec", "unit", "quantity", "warehouse", "location", "batch"]);
const CORE_ALIASES = { companyName:'company', documentNo:'number', ownerName:'owner', documentDate:'date', inboundType:'type', outboundType:'type',
  sourceDisplay:'source', materialCode:'code', materialName:'name', specification:'spec', locationCode:'location', batchNo:'batch' };
const text = value => value === undefined || value === null || String(value).trim() === "" ? null : String(value);
const column = (key, label, quantity = false, width = 130) => ({ key, label, quantity, width });

function sourceLines(source, kind) {
  if (source.sourceType === "production") return (kind === "outbound" ? source.feedingLines : source.lines) || source.items || [];
  return source.items || source.lines || [];
}

function sourceStatus(source) {
  const labels = [];
  if (source.sourceValid === false) labels.push("来源失效");
  else if (source.sourceValid === true) labels.push("来源有效");
  if (typeof source.sourceApprovalFlag === "boolean") labels.push(source.sourceApprovalFlag ? "已审批" : "未审批");
  const status = source.sourceDocumentStatus || source.currentApprovalStatus || source.approvalStatus;
  if (status) labels.push(status);
  if (source.closedDate || source.sourceClosedFlag) labels.push("已结案");
  return labels.join(" · ") || null;
}

function progressColumns(source, kind) {
  if (source.sourceType === "transfer") return [
    column("quantity", "计划调拨", true), column("dispatched", "实际发出", true), column("received", "实际接收", true),
  ];
  if (source.sourceType === "other") return [column("quantity", "登记数量", true), column("posted", "实际记账", true)];
  const inbound = kind === "inbound";
  const production = source.sourceType === "production";
  return [
    column("quantity", production && inbound ? "计划数量" : "需求数量", true),
    column("posted", inbound ? "已入库" : production ? "已领料" : "已出库", true),
    column("pending", inbound ? (production ? "待上架" : "待办理") : "待出库", true),
    column("remaining", inbound ? (production ? "剩余可登记" : "剩余可收") : production ? "剩余可领" : "剩余可出", true),
  ];
}

function actualQuantity(flag, quantity) {
  return flag === true ? quantity : flag === false ? "0" : null;
}

function lineValues(source, kind, line) {
  const progress = line.progress || {};
  const quantity = text(progress.planned ?? line.quantity);
  const values = {
    code: text(line.code), name: text(line.name), spec: text(line.spec), unit: text(line.unit) || "未标注单位",
    quantity, posted: text(kind === "inbound" ? progress.received : progress.issued),
    pending: text(progress.pending), remaining: text(progress.remaining),
    warehouse: text(line.warehouseName || source.warehouse), location: text(line.location || source.location), batch: text(line.batch),
  };
  if (source.sourceType === "transfer") Object.assign(values, {
    dispatched: actualQuantity(source.transferDispatched ?? source.dispatched, quantity),
    received: actualQuantity(source.transferReceived ?? source.received, quantity),
    fromWarehouse: text(source.from), fromLocation: text(line.fromLocation),
    toWarehouse: text(source.to), toLocation: text(line.toLocation),
    toMaterialCode:text(line.toMaterialCode||line.code),toMaterialName:text(line.toMaterialName||line.name),
    toBatch:text(line.toBatchNo),
  });
  if (source.sourceType === "other") {
    values.quantity = text(line.registeredQuantity ?? line.quantity);
    values.posted = actualQuantity(source.stockPosted, text(line.quantity));
  }
  return values;
}

function summary(lines, rows, key) {
  if (!rows.length || rows.some(row => row.values[key] === null)) return null;
  return describeQuantities(lines.map((line, index) => ({ unit: line.unit, quantity: rows[index].values[key] })));
}

// Project only the supplied source snapshot. Missing progress is not reconstructed
// from partially loaded document collections, and configured fields never hide core facts.
export function movementSourceDetail(source, kind, fields = []) {
  const lines = sourceLines(source, kind);
  const information = [
    { key: "company", label: "公司", value: text(source.companyName) },
    { key: "number", label: "来源单号", value: text(source.number) },
    { key: "type", label: "业务类型", value: text(source.type) },
    { key: "date", label: "业务日期", value: formatDate(source.date || source.planDate) },
  ];
  if (source.sourceType === "transfer") information.push(
    { key: "fromCompany", label: "调出公司", value: text(source.fromCompanyName||source.companyName) },
    { key: "toCompany", label: "调入公司", value: text(source.toCompanyName||source.companyName) },
    { key: "from", label: "调出仓库", value: text(source.from) },
    { key: "to", label: "调入仓库", value: text(source.to) },
  );
  else information.push({
    key: "party", label: ({ purchase: "供应商", outsourced: "供应商", production: "车间 / 部门", sales: "客户" })[source.sourceType] || (kind === "inbound" ? "往来方" : "去向"),
    value: text(source.party || source.target || source.supplier || source.workshop || source.customer),
  });
  information.push(
    { key: "owner", label: "负责人", value: text(source.owner || source.ownerName || source.buyer || source.buyerName || source.applicant || source.applicantName) },
    { key: "sourceStatus", label: "来源状态", value: sourceStatus(source) },
    { key: "note", label: "备注", value: text(source.note), wide: true },
  );
  if (source.source && source.source !== source.number) information.push({ key: "source", label: "关联来源", value: text(source.source) });

  const progress = progressColumns(source, kind);
  const columns = [column("code", "物料编码", false, 140), column("name", "物料名称", false, 160), column("spec", "规格", false, 120), column("unit", "单位", false, 90), ...progress];
  columns.push(...(source.sourceType === "transfer" ? [
    column("fromWarehouse", "调出仓库"), column("fromLocation", "调出库位"),
    column("toMaterialCode","调入物料编码"),column("toMaterialName","调入物料名称"),column("toBatch","调入批次"),
    column("toWarehouse", "调入仓库"), column("toLocation", "调入库位"), column("batch", "批次"),
  ] : [column("warehouse", "仓库"), column("location", "库位")]));
  const rows = lines.map((line, index) => ({ key: `${line.id || line.materialId || "line"}:${index}`, values: lineValues(source, kind, line) }));

  const headerKeys = new Set(information.map(field => field.key));
  headerKeys.add('status');
  const lineKeys = new Set(columns.map(field => field.key));
  const configured = fields.filter(field => field.enabled !== false && !SCREENSHOT_FIELD_MAP.has(field.sourceKey || field.key) && field.builtIn !== true)
    .slice().sort((left, right) => (left.order ?? left.sortOrder ?? 0) - (right.order ?? right.sortOrder ?? 0));
  for (const field of configured) {
    const key = field.sourceKey || field.key;
    const identity = CORE_ALIASES[key] || key;
    if (headerKeys.has(identity) || lineKeys.has(identity)) continue;
    const label = field.label || field.key;
    if (LINE_FIELDS.has(key) || field.scope === "line") {
      const fieldKey = `custom:${field.key}:${key}`;
      columns.push(column(fieldKey, label, key === 'quantity'));
      rows.forEach((row, index) => { row.values[fieldKey] = row.values[key] ?? text(lines[index][key]); });
      lineKeys.add(identity);
    } else {
      const value = key === "itemCount" ? String(lines.length)
        : source[key];
      information.push({ key: `custom:${field.key}`, label, value: text(value), wide: key === "note" });
      headerKeys.add(identity);
    }
  }
  const displayedHeaderKeys = [];
  if (typeof source.sourceApprovalFlag === 'boolean') displayedHeaderKeys.push('sourceApprovalFlag');
  if (source.sourceDocumentStatus) displayedHeaderKeys.push('sourceDocumentStatus');
  if (source.sourceClosedFlag || source.closedDate) displayedHeaderKeys.push('sourceClosedFlag');
  if (!source.owner && !source.ownerName && (source.buyer || source.buyerName)) displayedHeaderKeys.push('buyerName');
  const snapshot = snapshotDetailFields(source, { kind, actual:false, configuration:fields, displayedHeaderKeys,
    displayedLineKeys:['receivedQuantity','pendingQuantity','remainingQuantity'] });
  for (const field of [...snapshot.headers, ...snapshot.columns]) {
    if (field.scope === 'line') {
      columns.push(column(field.key, field.label, false, field.width));
      rows.forEach((row, index) => { row.values[field.key] = screenshotValue(source, lines[index], field.key); });
    } else if (!information.some(row => row.key === field.key)) {
      information.push({ key: field.key, label: field.label, value: screenshotValue(source, null, field.key) });
    }
  }
  return {
    information, columns, rows, stage: text(source.status),
    metrics: progress.map(item => ({ key: item.key, label: item.label, value: summary(lines, rows, item.key) })),
  };
}

export function sourceDetailCell(value, quantity = false) {
  return value === null || value === undefined || value === "" ? "未提供" : quantity ? formatQuantity(value) : String(value);
}
