import { selectMovementRecords } from "./movementSelectors.js";
import { documentBarcode, locationBarcode, materialBarcode, warehouseBarcode } from "./warehouseSelectors.js";

export function movementExport(state, filters, months) {
  const records = ["inbound", "outbound"].flatMap((kind) => {
    const rows = selectMovementRecords(state, kind, filters[kind]);
    const visible = filters[kind] !== null ? rows : rows.filter((row) => row.date === state.meta.businessDate || row.date?.startsWith(months[kind]));
    return [...new Map(visible.map((row) => [row.id, row])).values()].map((row) => ({ ...row, kind }));
  }).sort((a, b) => String(b.date).localeCompare(String(a.date)) || String(b.id).localeCompare(String(a.id)));
  return {
    headers: ["公司编码", "公司名称", "方向", "单据号", "单据条码", "业务类型", "往来方/去向", "来源单据", "仓库", "库位", "数量", "状态", "日期", "负责人"],
    rows: records.map((row) => [row.companyCode, row.companyName, row.kind === "inbound" ? "入库" : "出库", row.number || row.id, documentBarcode(row), row.type, row.kind === "inbound" ? row.party : row.target, row.source, row.warehouse, row.location, row.quantity, row.status, row.date, row.owner]),
  };
}

export function settingsExport(state, tab) {
  const exports = {
    materials: {
      label: "物料", headers: ["物料编码", "物料条码", "物料名称", "种类", "规格", "单位", "常用单位", "状态", "分类完整路径"],
      rows: state.materials.map((row) => [row.code, materialBarcode(row), row.name, row.category, row.spec, row.unit, row.commonUnit, row.status, row.categoryPath]),
    },
    warehouses: {
      label: "仓库", headers: ["仓库编码", "仓库条码", "仓库名称", "仓库分类", "位置", "库容", "负责人", "状态"],
      rows: state.warehouses.map((row) => [row.code, warehouseBarcode(row), row.name, row.type, row.location, row.capacity, row.manager, row.status]),
    },
    locations: {
      label: "库位", headers: ["库位编码", "库位条码", "所属仓库", "库区", "库位分类", "载具类型", "周转策略", "智能能力", "路径标签", "设计容量", "占用率", "状态"],
      rows: state.locations.map((row) => [row.code, locationBarcode(state, row.warehouseId, row.code), row.warehouse, row.zone, row.category, row.carrier, row.strategy, row.smart, row.route, row.capacity, row.occupied, row.status]),
    },
    barcodes: {
      label: "条码", headers: ["条码编号", "条码类型", "绑定对象", "使用环节", "最近打印", "状态"],
      rows: state.barcodeLabels.map((row) => [row.code, row.type, row.target, row.scene, row.printed, row.status]),
    },
  };
  const result = exports[tab];
  if (!result) return null;
  if (tab === 'materials') return result;
  const records = { materials: state.materials, warehouses: state.warehouses, locations: state.locations, barcodes: state.barcodeLabels }[tab];
  return { ...result, headers: ["公司编码", "公司名称", ...result.headers], rows: result.rows.map((row, index) => [records[index].companyCode, records[index].companyName, ...row]) };
}
