// Both pickers use the maintained relationship, never a same-name guess.
export function expenseClassificationTree(categories, subjects, defaults) {
  const groups = new Map(), options = [];
  const eligible = categories.map(row => typeof row === 'string' ? { value: row, label: row } : row)
    .filter(row => row.value && !row.disabled);
  const available = new Set(subjects.filter(row => !row.disabled).map(row => row.value));
  function append(groupLabel, subject, children) {
    if (!children.length) return;
    if (!groups.has(groupLabel)) groups.set(groupLabel, { label: groupLabel, values: [], subgroups: [] });
    const group = groups.get(groupLabel);
    const subgroup = { label: subject?.label || '未关联科目', values: [] };
    children.forEach(({ value, label }) => {
      const key = JSON.stringify(['category', value]);
      options.push({ value: key, label, kind: 'category', category: value,
        subject: subject?.value || '', searchText: [groupLabel, subgroup.label, label].join(' ') });
      group.values.push(key); subgroup.values.push(key);
    });
    group.subgroups.push(subgroup);
  }
  subjects.filter(row => !row.disabled).forEach(subject => append(subject.category || '其他科目', subject,
    eligible.filter(row => defaults[row.value] === subject.value)));
  // An administrator can deliberately leave a category unlinked. Keep it usable.
  append('未关联科目', null, eligible.filter(row => !available.has(defaults[row.value])));
  return { groups: [...groups.values()], options };
}

// Explicitly choosing a leaf also chooses its parent, including reselecting a
// category whose subject had previously been overridden by hand.
export function classificationSaveField(field, item, original) {
  if (field === 'accountingSubject' && item.category !== original?.category) return 'category';
  if (field === 'category' && item.category === original?.category
      && item.accountingSubject !== original?.accountingSubject) return 'accountingSubject';
  return field;
}
