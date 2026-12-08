import { quantity } from '../data/workshop-presentation.js';

// Column proportions and wording come from 生产任务单.xlsx / 任务单装配组.
const columns = [3.5583, 8.6667, 16.5, 30.1083, 24, 9, 9, 12.225, 26.6667, 16, 18.1083];
const headings = ['序', '层次', '货品编码', '品名', '型号', '单位', '订单数量', '到料日期', '生产任务单号', '纳期', '备注'];
const logo = new URL('../assets/assembly-task-sheet-logo.png', import.meta.url).href;
const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[char]);
const date = value => value ? String(value).replace(/^(\d{4})-0?(\d{1,2})-0?(\d{1,2})$/, '$1/$2/$3') : '';
const choice = (label, checked) => `<span class="assembly-task-sheet-choice">${checked ? '☑' : '☐'} ${label}</span>`;

/** Both desktop preview and printing render the saved snapshot through this template. */
export function assemblyTaskSheetMarkup(sheet, logoSource = logo) {
  const total = columns.reduce((sum, width) => sum + width, 0);
  const colgroup = `<colgroup>${columns.map(width => `<col style="width:${width / total * 100}%">`).join('')}</colgroup>`;
  const purposes = sheet.purposes || [];
  const rows = Array.from({ length: Math.max(4, sheet.lines.length) }, (_, index) => {
    const line = sheet.lines[index], product = line?.specificationSnapshot || {};
    const values = line ? [index + 1, line.levelPath, product.code, product.name, product.model,
      product.unit, quantity(line.quantity), line.arrivalState==='ready'?'已齐备':date(line.arrivalDate), line.productionNumber,
      date(line.dueDate), line.remark] : [index + 1, ...Array(10).fill('')];
    return `<tr${line ? '' : ' class="assembly-task-sheet-empty-row"'}>${values.map(value => `<td>${escape(value)}</td>`).join('')}</tr>`;
  }).join('');
  return `<article class="assembly-task-sheet" aria-label="装配生产任务单">
    <table class="assembly-task-sheet-table assembly-task-sheet-header" role="presentation">
      ${colgroup}<tbody>
        <tr><td colspan="11" class="assembly-task-sheet-masthead"><div>
          <img src="${escape(logoSource)}" width="164" height="32" alt="迈杰 Logo">
          <h3>生  产  任  务  单</h3><span>任务单编号：${escape(sheet.number)}</span>
        </div></td></tr>
        <tr class="assembly-task-sheet-meta"><td colspan="5"></td>
          <td colspan="2">${choice('标准', sheet.taskType === 'standard')}</td>
          <td colspan="3">${choice('定制', sheet.taskType === 'custom')}</td>
          <td>${choice('样品', sheet.taskType === 'sample')}</td></tr>
        <tr class="assembly-task-sheet-meta"><td colspan="2">制单日期：</td><td colspan="3">${escape(date(sheet.documentDate))}</td>
          <td colspan="4">装配车间组长：${escape(sheet.leaderName)}</td><td colspan="2">任务单编制：${escape(sheet.compilerName)}</td></tr>
        <tr class="assembly-task-sheet-meta"><td colspan="5">合同名称：${escape(sheet.contractName)}</td><td colspan="6">订单编号：${escape(sheet.orderNumber)}</td></tr>
        <tr class="assembly-task-sheet-meta"><td colspan="5">${choice('发货生产', purposes.includes('发货生产') || purposes.includes('订单生产'))}</td>
          <td colspan="4">${choice('常规备库', purposes.includes('常规备库'))}</td><td colspan="2">${choice('销售预订单', purposes.includes('销售预订单'))}</td></tr>
      </tbody>
    </table>
    <table class="assembly-task-sheet-table" aria-label="装配任务单预览产品表">
      ${colgroup}<thead>
        <tr><td colspan="11" class="assembly-task-sheet-content-title">生    产     内     容</td></tr>
        <tr>${headings.map(label => `<th scope="col">${label}</th>`).join('')}</tr>
      </thead>
      <tbody>${rows}</tbody>
      <tbody class="assembly-task-sheet-notes"><tr><th colspan="3" scope="row">其他说明</th><td colspan="8">${escape(sheet.notes)}</td></tr></tbody>
    </table>
  </article>`;
}
