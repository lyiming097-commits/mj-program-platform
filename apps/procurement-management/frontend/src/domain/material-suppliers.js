import { formatMoney } from './money.js';
import { supplyValueFilterKeys } from './supplier-table-filters.js';

export const materialFilterKeys = ['q', 'itemCode', 'itemName', 'model', 'unit', 'unitExact', 'supplierCountMin', 'supplierCountMax',
  ...supplyValueFilterKeys, 'supplier', 'association', 'kind', 'enabled'];
export const materialColumns = [
  {key:'itemCode',label:'物料编码',width:140}, {key:'itemName',label:'物料名称',width:180},
  {key:'model',label:'规格型号',width:160}, {key:'unit',label:'单位',width:80},
  {key:'supplierCount',label:'供应商家数',width:130}, {key:'association',label:'物料状态',width:100},
  {key:'supplierName',label:'供应商',width:200}, {key:'referencePrice',label:'含税参考价（元）',width:140},
  {key:'referencePriceDate',label:'价格日期',width:120}, {key:'kind',label:'供货类型',width:110},
  {key:'enabled',label:'供货状态',width:100},
];
const mergedKeys = materialColumns.slice(0, 6).map(column => column.key);

export function materialTable(groups) {
  const rows = [], rowSpans = {}, rowClasses = {};
  groups.forEach((material, groupIndex) => {
    const children = material.supplies?.length ? material.supplies : [null];
    children.forEach((supply, index) => {
      const row = { ...supply, ...material, supplies: undefined, supply,
        id: `${material.id}/${supply?.id || 'empty'}`, supplierName: supply?.supplierName || '', firstSupply: index === 0 };
      rows.push(row);
      rowSpans[row.id] = Object.fromEntries(mergedKeys.map(key => [key, index === 0 ? children.length : 0]));
      rowClasses[row.id] = groupIndex % 2 ? 'pm-material-group-alt' : 'pm-material-group';
    });
  });
  return { rows, rowSpans, rowClasses };
}

export function referencePriceText(supply) {
  if (!supply) return '—';
  return supply.referencePrice != null ? `¥ ${formatMoney(supply.referencePrice)}` : supply.referencePriceStatus === 'conflict' ? '待确认' : '未维护';
}
