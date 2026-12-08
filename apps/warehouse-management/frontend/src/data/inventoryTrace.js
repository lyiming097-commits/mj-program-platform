export function ledgerMovementLabel(entry) {
  if (Number(entry.quantityDelta) === 0 && Number(entry.lockedQuantityDelta)) return Number(entry.lockedQuantityDelta) > 0 ? "库存锁定" : "解除锁定";
  return ({ inbound: "入库", outbound: "出库", transfer_out: "调拨发出", transfer_in: "调拨接收", adjustment: "库存调整", count: "盘点差异", initial: "期初导入" })[entry.movementType] || entry.movementType;
}

export function ledgerSource(state, entry) {
  for (const [field, collection, kind] of [
    ["inboundOrderLineId", "inbound", "inbound"],
    ["outboundOrderLineId", "outbound", "outbound"],
    ["transferOrderLineId", "transfers", "transfer"],
    ["countLineId", "counts", "count"],
  ]) {
    if (!entry[field]) continue;
    const record = (state[collection] || []).find(row => row.items?.some(line => String(kind === "count" ? line.lineId : line.id) === String(entry[field])));
    if (record) return { kind, record };
  }
  return null;
}

export function ledgerExport(record, entries) {
  return {
    headers: ["公司编码", "公司名称", "物料编码", "批次", "仓库", "库位", "时间", "业务类型", "来源单号", "数量变动", "锁定变动", "结存数量", "经办人", "说明"],
    rows: entries.map(row => [record.companyCode, record.companyName, record.code, record.batch, record.warehouse, record.location, row.occurredAt, ledgerMovementLabel(row), row.sourceDocumentNo, row.quantityDelta, row.lockedQuantityDelta, row.onHandAfter, row.effectiveUserName || row.actorName, row.reason]),
  };
}
