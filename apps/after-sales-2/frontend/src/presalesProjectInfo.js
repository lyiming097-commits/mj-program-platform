export const PROJECT_IMPORTANCE_LEVELS = Object.freeze([
  { value: '常规', label: '常规', description: '智慧教室、阶梯教室、报告厅、机房' },
  { value: '特殊', label: '特殊', description: '展厅、未来学习中心、实训室／中心、文化建设、公共空间、高教／普教人工智能相关' },
  { value: '重要', label: '重要', description: '项目可靠、成功率高、有影响示范作用' },
]);
export const PROJECT_AMOUNT_LEVELS = Object.freeze([
  { value: '小', label: '小', description: '不足50万元' },
  { value: '中', label: '中', description: '50万元至不足150万元' },
  { value: '大', label: '大', description: '150万元及以上' },
]);
export const PROJECT_LEVEL_FIELDS = Object.freeze(['projectImportanceLevel', 'projectAmountLevel']);
export const PRESALES_PROJECT_LEVELS = Object.freeze(PROJECT_IMPORTANCE_LEVELS.flatMap(
  ({value: importance}) => PROJECT_AMOUNT_LEVELS.map(({value: amount}) => `${importance}，金额${amount}`),
));

export function projectLevelParts(info = {}) {
  if (PROJECT_LEVEL_FIELDS.some(key => Object.hasOwn(info, key))) return Object.fromEntries(
    PROJECT_LEVEL_FIELDS.map(key => [key, info[key] || '']),
  );
  const [importance = '', amount = ''] = PRESALES_PROJECT_LEVELS.includes(info.projectLevel)
    ? info.projectLevel.split('，金额') : [];
  return {projectImportanceLevel: importance, projectAmountLevel: amount};
}

export function projectLevelLabel(info = {}) {
  const {projectImportanceLevel: importance, projectAmountLevel: amount} = projectLevelParts(info);
  return importance || amount ? `${importance || '重要等级待完善'}，金额${amount || '待完善'}` : '未填写';
}

export function projectLevelPayload(values, supported = true) {
  if (!supported) return {projectLevel: values.projectLevel || ''};
  const parts = projectLevelParts(values);
  return {...parts, projectLevel: parts.projectImportanceLevel && parts.projectAmountLevel
    ? `${parts.projectImportanceLevel}，金额${parts.projectAmountLevel}` : ''};
}
export const PRESALES_PROJECT_URGENCIES = Object.freeze(["一般", "紧急", "非常紧急"]);

export function presalesAreaErrors(values) {
  return Object.fromEntries(Object.entries({totalArea:'项目总面积',designArea:'设计面积'}).map(([key,label]) => {
    const raw=String(values[key] ?? '').trim();
    const valid=!raw || (/^(?:[0-9]+(?:\.[0-9]{0,2})?|\.[0-9]{1,2})$/.test(raw)
      && raw.length<=32 && Number(raw)<=9999999999.99);
    return [key,valid ? '' : `${label}须为非负数字，最多两位小数，且不超过 9999999999.99`];
  }));
}

export function presalesCountError(value, label) {
  const raw=String(value ?? '').trim();
  return !raw || (/^\d+$/.test(raw) && Number.isSafeInteger(Number(raw))) ? '' : `${label}须为非负整数`;
}
