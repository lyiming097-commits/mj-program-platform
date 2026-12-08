import { sortMovements } from "./movementSorting.js";

export function returnStockStatus(row) {
  return row.returnType === "未入库不合格"
    ? "不扣库存"
    : row.status === "已退回"
      ? "已扣库存"
      : "尚未扣库存";
}

export function selectPurchaseReturns(
  state,
  filters = {},
  orderId = "",
  sort = "date-desc",
) {
  const contains = (value, query) =>
    !query ||
    String(value || "")
      .toLocaleLowerCase()
      .includes(String(query).trim().toLocaleLowerCase());
  return sortMovements(
    (state.purchaseReturns || []).filter(
      (row) =>
        (!orderId || row.purchaseOrderId === orderId) &&
        contains(
          [row.number, row.purchaseOrderNo, row.inboundNo, row.outboundNo].join(
            " ",
          ),
          filters.id,
        ) &&
        contains(row.supplierName, filters.party) &&
        contains(
          (row.items || [])
            .flatMap((line) => [line.code, line.name, line.spec, line.batch])
            .join(" "),
          filters.material,
        ) &&
        (!filters.returnType || row.returnType === filters.returnType) &&
        (!filters.status || row.status === filters.status) &&
        (!filters.dateStart || row.date >= filters.dateStart) &&
        (!filters.dateEnd || row.date <= filters.dateEnd),
    ),
    sort,
  );
}

export function purchaseReturnExport(rows) {
  return {
    headers: [
      "公司编码",
      "公司名称",
      "退货单号",
      "日期",
      "退货类型",
      "状态",
      "库存处理",
      "采购订单",
      "来源收货单",
      "关联出库单",
      "供应商",
      "物料代码",
      "物料名称",
      "规格",
      "单位",
      "退货数量",
      "仓库",
      "库位",
      "批次",
      "退货原因",
    ],
    rows: rows.flatMap((row) =>
      (row.items || []).map((line) => [
        row.companyCode,
        row.companyName,
        row.number,
        row.date,
        row.returnType,
        row.status,
        returnStockStatus(row),
        row.purchaseOrderNo,
        row.inboundNo,
        row.outboundNo,
        row.supplierName,
        line.code,
        line.name,
        line.spec,
        line.unit,
        line.quantity,
        line.warehouseName,
        line.location,
        line.batch,
        row.note,
      ]),
    ),
  };
}
