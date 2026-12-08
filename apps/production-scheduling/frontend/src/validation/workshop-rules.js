/** Actual routes are editable draft fields; stock and unit conflicts remain workflow blockers. */
export function productionRouteRules(draft, prefix = '') {
  if (!draft) return [];
  const rules = [{ key: `${prefix}routes`, value: draft.routes, required: true, label: '生产明细' }];
  (draft.routes || []).forEach((route, index) => {
    rules.push({ key: `${prefix}routes.${index}.steps`, value: route.steps, required: true,
      message: `请为第 ${index + 1} 条生产明细确认至少一道实际工序` });
    (route.steps || []).forEach((step, position) => rules.push({
      key: `${prefix}routes.${index}.steps.${position}.processCode`, value: step.processCode,
      required: true, choice: true, label: `第 ${position + 1} 道工序`,
    }));
  });
  return rules;
}

export function assemblySheetRules(draft) {
  if (!draft) return [];
  const rules = [
    ...Object.entries({ taskId: '来源订单', documentDate: '制单日期', contractName: '合同名称', orderNumber: '订单编号',
      taskType: '任务类型', groupId: '装配小组', leaderUserId: '装配组长', compilerUserId: '编制人' })
      .map(([key, label]) => ({ key, value: draft[key], label, required: true })),
    { key: 'purposes', value: (draft.purposeText || '').split(/[、,，]/).map(value => value.trim()).filter(Boolean),
      required: true, message: '请至少选择一种生产用途' },
    { key: 'lines', value: draft.lines, required: true, message: '请至少选择一条装配产品明细' },
  ];
  (draft.lines || []).forEach((line, index) => {
    for (const [key, label] of [['quantity', '本次任务数量'], ['dueDate', '纳期']]) {
      rules.push({ key: `lines.${index}.${key}`, value: line[key], required: true, label });
    }
  });
  return rules;
}
