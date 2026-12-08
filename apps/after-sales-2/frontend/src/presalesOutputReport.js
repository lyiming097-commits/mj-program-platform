import { wan } from '@/presalesAccountingApi';
import { presentNumber } from '@/presalesProjectDetail';

export const outputRoles = ['空间设计', '建模', '渲染', '视频', '施工图', '强弱电', '视觉设计'];
export const monthHeaders = ['月份', '项目数', '项目金额（万元）', '任务数', '已完成', '完成率', '工时（h）'];
export const areaHeaders = ['项目名称', '项目总面积（㎡）', '设计面积（㎡）', '难度', '难度系数', '最终设计阶段', '设计阶段系数', '项目结果', '项目结果系数', '绩效面积（计分㎡）', ...outputRoles.flatMap(role => [role, `岗位计分面积 · ${role}（计分㎡）`])];
export const personHeaders = ['人员', '部门', '设计确认产值（万元）', '售前计提产值（万元）', '绩效产值合计（万元）', '产值占比', '主要贡献节点'];
export const amountCell = value => wan(value).replaceAll(',', '');
export const areaNumber = value => presentNumber(value) || '未填写';
export const contributionText = person => person.contributions.map(item => `${item.projectName} · ${item.label}`).join('；') || '—';
export function departmentText(person, error = '') {
  if (error) return '读取失败';
  if (!Array.isArray(person.departmentNames)) return '未接入';
  return person.departmentNames.join('、') || '未匹配部门';
}
export function shareText(person) {
  if (!Object.hasOwn(person, 'sharePercent')) return '未接入';
  return person.sharePercent === null ? '—' : `${person.sharePercent}%`;
}
export const monthCells = row => [row.month === '合计' ? '合计' : `${row.month}月`, row.projectCount, amountCell(row.projectAmount), row.taskCount, row.completedCount, `${row.completionRate}%`, row.actualHours];
export const areaCells = project => [project.name, areaNumber(project.totalArea), areaNumber(project.designArea), ...Array(7 + outputRoles.length * 2).fill('未接入')];
export const personCells = (person, error) => [person.name, departmentText(person, error), amountCell(person.designValue), amountCell(person.presalesValue), amountCell(person.totalValue), shareText(person), contributionText(person)];
export const personTotal = summary => ['合计', '', amountCell(summary.designValue), amountCell(summary.presalesValue), amountCell(summary.totalValue), /[1-9]/.test(String(summary.totalValue)) ? '100.0%' : '—', ''];

// Export the complete authorized result, and refuse a changing/duplicate result set.
export async function allAreaRows(fetchPage, current) {
  const items = [], ids = new Set();
  let total;
  for (let page = 1; ; page++) {
    const result = await fetchPage(page);
    if (!current()) return null;
    if (!Array.isArray(result.items) || !Number.isInteger(result.total) || result.total < 0 || result.page !== page || !Number.isInteger(result.totalPages) || result.totalPages < 1 || (total !== undefined && result.total !== total)) {
      throw new Error('导出期间项目清单发生变化或返回不完整，请刷新后重试。');
    }
    total = result.total;
    for (const item of result.items) {
      if (!item.id || ids.has(item.id)) throw new Error('导出期间项目清单发生变化，请刷新后重试。');
      ids.add(item.id); items.push(item);
    }
    if (page >= result.totalPages) {
      if (items.length !== total) throw new Error('导出项目数量不完整，请刷新后重试。');
      return items;
    }
    if (!result.items.length) throw new Error('导出项目数量不完整，请刷新后重试。');
  }
}
