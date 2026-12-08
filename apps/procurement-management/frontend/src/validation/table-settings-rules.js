/** Keep view validation independent of the currently displayed settings section. */
export function tableSettingsRules(draft, definitions, fieldDraft) {
  if (!draft) return [];
  const known = new Set(definitions.map(field => field.key));
  const rules = [{ key: 'label', value: draft.label, label: '视图名称', required: true }];
  if (fieldDraft) rules.push({ key: 'fieldDraft.label', value: fieldDraft.label, label: '字段名称', required: true });
  for (const [index, rule] of (draft.rules || []).entries()) {
    rules.push({ key: `rules.${index}.field`, value: rule.field, label: `筛选字段${index + 1}`, required: true,
      validate: value => known.has(value) ? '' : '请选择有效的筛选字段' });
    rules.push({ key: `rules.${index}.value`, value: rule.value, label: `筛选值${index + 1}`, required: true,
      applicable: !['empty', 'notEmpty'].includes(rule.op) });
  }
  for (const [index, field] of (draft.groups || []).entries()) {
    rules.push({ key: `groups.${index}`, value: field, label: `分组字段${index + 1}`, required: true,
      validate: value => !known.has(value) ? '请选择有效的分组字段'
        : draft.groups.indexOf(value) !== index ? '分组字段不能重复' : '' });
  }
  for (const [index, sort] of (draft.sorts || []).entries()) {
    rules.push({ key: `sorts.${index}.field`, value: sort.field, label: `排序字段${index + 1}`, required: true,
      validate: value => known.has(value) ? '' : '请选择有效的排序字段' });
  }
  return rules;
}

export function tableSettingsSection(key) {
  if (key.startsWith('rules.')) return 'filters';
  if (key.startsWith('groups.')) return 'groups';
  if (key.startsWith('sorts.')) return 'sorts';
  if (key === 'label') return 'manage';
  return undefined;
}
