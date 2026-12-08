const collator = new Intl.Collator("zh-CN", {numeric: true, sensitivity: "base"});
const stages = ["待收货", "待入库", "部分收货", "待质检", "待确认库位", "待上架", "待完成入库", "部分入库", "待退供应商", "待退货", "已下推采购", "已入库", "已完成", "已结案", "作废"];
export const MOVEMENT_SORT_FIELDS = [
  {key:"number",label:"单据号"}, {key:"date",label:"登记日期"},
  {key:"postedAt",label:"入库日期",recordsOnly:true}, {key:"status",label:"当前环节"},
  {key:"source",label:"来源单据"}, {key:"party",label:"往来方"}, {key:"owner",label:"负责人"},
];

export function movementSortFields(kind) {
  return MOVEMENT_SORT_FIELDS.map((field) => field.key === 'party'
    ? { ...field, label: kind === 'outbound' ? '去向' : '往来方' }
    : field);
}

export function sortMovements(rows, sort = "date-desc") {
  const separator = sort.lastIndexOf("-");
  const key = sort.slice(0, separator) || "date";
  const direction = sort.slice(separator + 1) === "asc" ? 1 : -1;
  return rows.map((row, index) => ({row,index})).sort((a,b) => {
    const av = a.row[key] || (key === "date" ? a.row.planDate : "");
    const bv = b.row[key] || (key === "date" ? b.row.planDate : "");
    if (!av || !bv) return !av && !bv ? a.index-b.index : !av ? 1 : -1;
    const rank = value => stages.includes(value) ? stages.indexOf(value) : stages.length;
    const compared = key === "status" ? rank(av)-rank(bv) || collator.compare(av,bv) : collator.compare(String(av),String(bv));
    return direction * compared || a.index-b.index;
  }).map(({row}) => row);
}
