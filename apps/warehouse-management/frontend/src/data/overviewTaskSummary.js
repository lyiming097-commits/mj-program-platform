import { describeQuantities } from "../utils/quantities.js";

export function overviewTaskSummary(row = {}, kind = "inbound") {
  const transfer = row.kind === 'transfer';
  const lines = (Array.isArray(row.items) ? row.items : []).map(line => transfer && kind === 'inbound'
    ? {...line, materialId:line.toMaterialId, name:line.toMaterialName, code:line.toMaterialCode, unit:line.toUnit??line.unit}
    : line);
  const uniqueMaterials = new Map();

  for (const line of lines) {
    const name = String(line.name || line.materialName || line.code || line.materialCode || "").trim();
    const key = String(line.materialId || line.code || line.materialCode || name || line.id || uniqueMaterials.size);
    if (!uniqueMaterials.has(key) || (!uniqueMaterials.get(key) && name)) uniqueMaterials.set(key, name);
  }

  const names = [...uniqueMaterials.values()].filter(Boolean);
  const materialLabel = names.length
    ? `${names.slice(0, 2).join("、")}${uniqueMaterials.size > 2 ? `等 ${uniqueMaterials.size} 种` : ""}`
    : [row.type, kind === "inbound" ? row.party : row.target, row.warehouse]
      .map(value => String(value || "").trim())
      .find(Boolean) || "物料信息暂缺";
  const quantityLabel = lines.length
    ? describeQuantities(lines, line => kind === "inbound"
      ? line.registeredQuantity ?? line.quantity ?? "0"
      : line.quantity ?? "0")
    : "";
  const contextLabel = (transfer ? [row.type || '调拨',
    `${row.fromCompanyName || row.companyName || '未提供'} → ${row.toCompanyName || row.companyName || '未提供'}`,
    `${row.from || '未提供'} → ${row.to || '未提供'}`] : [
    row.type || (kind === "inbound" ? "入库" : "出库"),
    kind === "inbound" ? row.party : row.target,
    row.warehouse,
  ]).map(value => String(value || "").trim()).filter(Boolean).join(" · ");

  return {
    materialLabel,
    quantityLabel,
    contextLabel,
    documentNumber: String(row.number || row.code || "未编号"),
  };
}
