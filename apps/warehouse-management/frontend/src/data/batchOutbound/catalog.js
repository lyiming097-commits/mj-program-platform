export const OUTBOUND_BATCH_TYPES = [
  {value:'sales',label:'销售出库'}, {value:'production',label:'生产领料'},
  {value:'transfer',label:'调拨'}, {value:'other',label:'其他出库'},
];
export const OUTBOUND_BATCH_STAGES = {
  sales: [['approve','仓库审核'],['prepare','备货'],['post','确认出库'],['archive','归档']],
  production: [['create','创建领料草稿'],['save','保存备货草稿'],['prepare','备货完成'],['post','确认实领'],['defer','转待补领'],['reopen','返回修改']],
  transfer: [['create','创建调拨'],['approve','审核'],['prepare','备货完成'],['dispatch','确认发出'],['arrive','确认到达'],['receive','确认接收']],
  other: [['create','创建其他出库'],['approve','审核'],['post','确认出库'],['archive','归档']],
};
export const batchStageOptions = type => (OUTBOUND_BATCH_STAGES[type] || []).map(([value,label])=>({value,label}));
export const batchStockEffect = (type,stage) => stage==='receive' ? '本步骤增加调入仓库存，生成调拨接收流水。'
  : stage==='dispatch' || stage==='post' ? '本步骤扣减实际出库库存并生成流水。'
  : '本步骤不改变库存，也不预占或锁定库存；确认出库时会重新校验。';
export const batchRecordKind = type => ({production:'requisition',transfer:'transfer'}[type] || 'outbound');
export const manualBatchCreation = (type,stage) => stage==='create' && ['other','transfer'].includes(type);
