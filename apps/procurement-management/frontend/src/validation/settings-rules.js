export function settingsRules(draft) {
  if (!draft) return [];
  const rules = [];
  function list(rows, prefix) {
    (rows || []).forEach((row, index) => rules.push({ key: `${prefix}.${index}.label`, value: row.label, required: true, label: '显示名称' }));
  }
  for (const [key, rows] of Object.entries(draft.options || {})) list(rows, `options.${key}`);
  list(draft.supplier?.statuses, 'supplier.statuses');
  (draft.productRules?.categoryPurchasers || []).forEach((row, index) => {
    for (const [key, label] of [['categoryId', '分类'], ['level', '分类级别'], ['userId', '采购负责人']]) {
      rules.push({ key: `productRules.categoryPurchasers.${index}.${key}`, value: row[key], required: true, choice: key !== 'userId', label });
    }
  });
  (draft.productRules?.materialPurchasers || []).forEach((row,index) => rules.push({key:`productRules.materialPurchasers.${index}.userIds`,value:row.userIds,required:true,label:'允许采购人员',validate:value=>Array.isArray(value)&&value.length?'':'至少选择一名允许采购人员'}));
  for (const [group, values] of Object.entries(draft.workflow || {})) {
    for (const [key, value] of Object.entries(values || {})) rules.push({ key: `workflow.${group}.${key}`, value, required: true, label: '天数', min: 0,
      max: group === 'reminderRules' ? 365 : 3650,
      validate: v => Number.isFinite(Number(v)) && Number.isInteger(Number(v)) ? '' : '请填写整数天数' });
  }
  return rules;
}

export function settingsTabForField(key) {
  if (key.startsWith('options.')) return key.split('.')[1];
  if (key.startsWith('workflow.')) return key.split('.')[1];
  if (key.startsWith('productRules.materialPurchasers')) return 'materialPurchasers';
  if (key.startsWith('productRules.')) return 'seriesPurchasers';
  if (key.startsWith('supplier.statuses')) return 'supplierStatuses';
  return '';
}
