import { validDate, nonnegative, positive } from '../domain/command-helpers.js';

export function procurementRules(kind, draft, action) {
  if (!draft) return [];
  const fields = [];
  const add = (key, label, extra = {}) => fields.push({ key, label, value: draft[key], required: true, ...extra });
  if (['review', 'purchaseReview'].includes(kind) && (action ?? draft.decision) === 'return') {
    add('note', '退回原因'); return fields;
  }
  if (kind === 'review') {
    (draft.assignments || []).forEach((row, index) => fields.push({ key: `assignments.${index}.purchaser`, value: row.purchaser, required: true, label: '采购负责人' }));
  }
  if (kind === 'receive' && 'productIds' in draft) add('productIds', '本次办理的产品');
  if (kind === 'purchaseOrder') {
    add('supplier','供应商'); add('buyer','采购负责人');
    (draft.orderLines || []).forEach((row,index)=>{
      fields.push({key:`orderLines.${index}.price`,value:row.price,label:'含税单价',required:true,validate:v=>nonnegative(v)?'':'单价不能小于 0'});
      fields.push({key:`orderLines.${index}.due`,value:row.due,label:'计划到货日期',required:true,validate:v=>validDate(v)?'':'请选择有效日期'});
    });
  }
  if (kind === 'demand') {
    for (const [key, label] of [['name', '需求名称'], ['requester', '申请人'], ['due', '要求交期']]) add(key, label);
    if (draft.id) add('correctionNote', '修改说明');
    if (draft.kind === 'stock') add('note', '备库原因');
    if (draft.kind === 'purchase') add('department', '需求部门');
    if (draft.detailMode !== 'remark' || draft.kind !== 'purchase') {
      fields.push({ key: 'products', value: draft.products, required: true, label: '至少一条产品明细' });
      (draft.products || []).forEach((line, index) => {
        for (const [key, label] of [['name', '物料名称'], ['unit', '单位'], ['quantity', '数量'], ['due', '交货日期']]) {
          fields.push({ key: `products.${index}.${key}`, value: line[key], label, required: true,
            validate: key === 'quantity' ? v => positive(v) ? '' : '数量必须大于 0' : key === 'due' ? v => validDate(v) ? '' : '请选择有效交货日期' : undefined });
        }
        // Hand-entered auxiliary materials intentionally allow an unknown estimate.
        if (line.price !== '' && line.price != null) fields.push({ key: `products.${index}.price`, value: line.price, label: '单价', validate: v => nonnegative(v) ? '' : '单价不能小于 0' });
      });
    }
  }
  if (kind === 'return') { add('quantity', '退货数量', { validate: v => positive(v) ? '' : '退货数量必须大于 0' }); add('note', '退货原因'); }
  if (kind === 'urge' && 'nodeKey' in draft) {
    add('nodeKey', '流程节点'); add('recipientUserId', '催办接收人');
    fields.push({ key:'content', value:draft.content || (draft.files?.length ? '附件' : ''), required:true, label:'催办内容或附件' });
  }
  if (kind === 'requestSourceChange') add('note', '修改原因');
  return fields;
}
