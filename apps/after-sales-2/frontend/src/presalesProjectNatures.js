export const projectNatureOptions = ['设备', '家具', '工程', '图文', '集成', '其他'];
const crmWorkTypeOrder = ['工程', '布线', '设备', '家具'];
const tags = value => [...new Set((Array.isArray(value) ? value : typeof value === 'string' ? [value] : [])
  .filter(value => typeof value === 'string').map(value => value.trim()).filter(Boolean))];

export function projectNatures(value) {
  return [...new Set(tags(value).map(value => ({'设备类项目':'设备','装修':'工程'}[value] || value)))];
}

export function crmWorkTypes(value) {
  const values = tags(value);
  return [...crmWorkTypeOrder.filter(value => values.includes(value)), ...values.filter(value => !crmWorkTypeOrder.includes(value))];
}

export function crmSalesContent(value) {
  return crmWorkTypes(value).join('+');
}
