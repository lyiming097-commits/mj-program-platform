import { formatDecimal } from './stock-quantity.js';
import { moneyText, sumMoney } from './money.js';
import { contractAmount, uppercaseMoney } from './contracts.js';
import { scaled } from '../data/server/decimals.js';
import { contractLines } from './contract-document-lines.js';
import { CONTRACT_TEMPLATE, standardContractClauses } from './standard-contract-content.js';

// A4 points measured from the supplied template; all pages use the same metrics.
export const CONTRACT_PAGE = Object.freeze({ width: 595.276, height: 841.89, left: 16, right: 579, bottom: 786 });
export const CONTRACT_STYLE = Object.freeze({ red: '#ff0000', ink: '#111111', bodySize: 9, leading: 12, border: 2, innerBorder: 1, scale: 3 });
const widths = [26.5, 55, 118, 83.5, 28.5, 48, 51, 52, 48, 52.5];
const headings = ['序号', '物料编码', '物料名称', '规格型号', '单位', '数量', '单价\n含13%增值税', '金额', '交货日期', '备注'];
const quantityText = value => `${value / 1000000n}.${String(value % 1000000n).padStart(6, '0')}`.replace(/\.?0+$/, '');

/** Measured commands shared by preview and PDF, with no historical sample data. */
export function layoutStandardContract(data, measure) {
  const { width, left, right, bottom } = CONTRACT_PAGE;
  const { red, ink, bodySize, leading } = CONTRACT_STYLE;
  const usable = right - left, pages = [];
  let commands, y;
  const text = (value, x, top, size = bodySize, options = {}) => commands.push({ type: 'text', text: String(value ?? ''), x, y: top, size, color: ink, ...options });
  const rect = (x, top, w, h, options = {}) => commands.push({ type: 'rect', x, y: top, width: w, height: h, color: red, lineWidth: CONTRACT_STYLE.innerBorder, ...options });
  const rule = (x, top, end, options = {}) => commands.push({ type: 'line', x, y: top, endX: end, endY: top, color: red, lineWidth: CONTRACT_STYLE.border, ...options });
  function wrap(value, available, size = bodySize, bold = false, letterSpacing = 0) {
    return String(value ?? '').split(/\r\n|\r|\n/).flatMap(paragraph => {
      const lines = []; let line = '';
      for (const char of paragraph) {
        if (line && measure(line + char, size, bold) + [...line].length * letterSpacing > available) { lines.push(line); line = ''; }
        line += char;
      }
      lines.push(line); return lines;
    });
  }
  function page(first = false) {
    commands = []; pages.push(commands); y = first ? 52 : 35;
    const title = data.buyerCompany || '';
    block(title, { size: 15, leading: 18, align: 'center', color: red, letterSpacing: 4, gap: 4 });
    const titleWidth = Math.min(usable, Math.max(264, measure(title, 15) + Math.max(0, [...title].length - 1) * 4 + 16));
    rule((width - titleWidth) / 2, y - 2, (width + titleWidth) / 2, { lineWidth: 1 });
    if (first) {
      y += 6;
      block(data.companyAddress || data.buyerAddress || '', { align: 'center', size: 9, gap: 5 });
      block(`Tel：${data.companyPhone || ''}        Fax：${data.companyFax || ''}`, { align: 'center', size: 9, gap: 7 });
    }
    block(CONTRACT_TEMPLATE.title, { align: 'center', size: 15, leading: 18, bold: true, gap: 5 });
    if (!first) block('合同编号：' + (data.number || ''), { size: 8, gap: 8 });
  }
  function ensure(h) { if (y + h > bottom) page(); }
  function block(value, { x = left + 4, w = usable - 8, size = bodySize, leading: step = leading, gap = 2, align = 'left', bold = false, color = ink, letterSpacing = 0 } = {}) {
    const lines = wrap(value, w, size, bold, letterSpacing), h = lines.length * step;
    if (h <= bottom - 150) ensure(h);
    for (const line of lines) {
      ensure(step); text(line, align === 'center' ? width / 2 : x, y, size, { align, bold, color, letterSpacing }); y += step;
    }
    y += gap;
  }
  function pairedRows(rows, columnWidths, { minHeight = 16, padding = 4, size = bodySize, bordered = false } = {}) {
    for (const row of rows) {
      const cells = row.map((cell, i) => {
        const labelWidth = cell.label ? cell.labelWidth ?? measure(cell.label, size) + 2 : 0;
        const inset = cell.inset ?? 4;
        return { ...cell, labelWidth, inset, lines: wrap(cell.value ?? cell.text, columnWidths[i] - inset * 2 - labelWidth, size) };
      });
      const count = Math.max(...cells.map(cell => cell.lines.length));
      const fullHeight = Math.max(minHeight, count * leading + padding);
      if (fullHeight <= bottom - 150) ensure(fullHeight);
      let offset = 0;
      while (offset < count) {
        ensure(Math.max(minHeight, leading + padding));
        const take = Math.min(count - offset, Math.floor((bottom - y - padding) / leading));
        const h = Math.max(minHeight, take * leading + padding); let x = left;
        cells.forEach((cell, i) => {
          if (bordered) rect(x, y, columnWidths[i], h);
          const align = cell.align || 'left';
          if (cell.label && offset === 0) text(cell.label, x + cell.inset, y + (h - take * leading) / 2, size, { color: red });
          cell.lines.slice(offset, offset + take).forEach((line, j) => text(line,
            x + (align === 'center' ? columnWidths[i] / 2 : cell.inset + cell.labelWidth), y + (h - take * leading) / 2 + j * leading,
            size, { align, color: cell.color || ink, field: cell.field })); x += columnWidths[i];
        });
        if (bordered) rect(left, y, usable, h, { lineWidth: CONTRACT_STYLE.border });
        offset += take; y += h;
      }
    }
  }
  page(true);
  pairedRows([
    [{ text: '需方：' + (data.buyerCompany || ''), inset: 8 }, { label: '合 同 编 号：', value: data.number || '', labelWidth: 64, inset: 6, field: 'number' }],
    [{ text: '供方：' + (data.supplier || ''), inset: 8 }, { label: '交 货 地 址：', value: data.address || '', labelWidth: 64, inset: 6, field: 'address' }],
    [{ text: '日期：' + (data.date || ''), inset: 8 }, { label: '联 系 人 ：', value: data.contact || '', labelWidth: 64, inset: 6, field: 'contact' }],
  ], [330, usable - 330], { minHeight: 18 });
  y += 3; block(CONTRACT_TEMPLATE.introduction, { gap: 5 });
  block('一. 产品名称、型号、数量、供货时间：', { gap: 2 });

  function tableRow(cells, offset, count, { minHeight = 28, size = 9, header = false } = {}) {
    const h = Math.max(minHeight, count * 11 + 6); let x = left;
    cells.forEach((lines, i) => {
      rect(x, y, widths[i], h);
      const align = !header && [1, 3, 8].includes(i) ? 'left' : 'center';
      lines.slice(offset, offset + count).forEach((line, j) => text(line, x + (align === 'center' ? widths[i] / 2 : 2),
        y + (h - count * 11) / 2 + j * 11, header && i === 6 ? 7.5 : size, { align, color: header && ![0, 1, 8].includes(i) ? red : ink }));
      x += widths[i];
    });
    for (const boundary of [3, 9]) {
      const x = left + widths.slice(0, boundary).reduce((sum, value) => sum + value, 0);
      commands.push({ type: 'line', x, y, endX: x, endY: y + h, color: ink, lineWidth: CONTRACT_STYLE.innerBorder });
    }
    rect(left, y, usable, h, { lineWidth: CONTRACT_STYLE.border }); y += h;
  }
  function tableHeader() {
    const cells = headings.map((value, i) => wrap(value, widths[i] - 4, i === 6 ? 7.5 : 9));
    tableRow(cells, 0, Math.max(...cells.map(cell => cell.length)), { minHeight: 40, size: 9, header: true });
  }
  ensure(68); tableHeader();
  const lines = contractLines(data);
  lines.forEach((line, index) => {
    const values = [index + 1, line.code, line.name, line.model, line.unit, formatDecimal(line.quantity),
      moneyText(line.price || '0'), moneyText(line.amount ?? contractAmount(line.quantity, line.price)), line.due, line.itemRemark];
    const cells = values.map((value, i) => wrap(value, widths[i] - 2, 9));
    const count = Math.max(...cells.map(cell => cell.length)), h = Math.max(28, count * 11 + 6);
    if (h <= bottom - 190 && y + h > bottom) { page(); tableHeader(); }
    let offset = 0;
    while (offset < count) {
      if (y + 28 > bottom) { page(); tableHeader(); }
      const take = Math.min(count - offset, Math.floor((bottom - y - 6) / 11));
      tableRow(cells, offset, take); offset += take;
    }
  });
  const total = sumMoney(lines.map(line => line.amount ?? contractAmount(line.quantity, line.price)));
  const units = new Map();
  for (const line of lines) units.set(line.unit || '', (units.get(line.unit || '') || 0n) + scaled(line.quantity));
  pairedRows([[{ label: '总金额（大写）：', value: uppercaseMoney(total), labelWidth: 82, inset: 12 },
    { text: units.size === 1 ? quantityText([...units.values()][0]) : '', align: 'center' },
    { text: '人民币（￥）：', align: 'center' }, { text: moneyText(total), align: 'center' }]],
  [311.5, 48, 90, 113.5], { bordered: true, minHeight: 28, size: 9 });

  function notesBox(values) {
    const labelWidth = 52, contentWidth = usable - labelWidth;
    const rows = values.map(value => wrap(value, contentWidth - 8));
    const minHeights = [36, 28, 39];
    const fullHeight = rows.reduce((sum, row, index) => sum + Math.max(minHeights[index], row.length * leading + 8), 0);
    if (fullHeight <= bottom - 150) ensure(fullHeight);
    let row = 0, offset = 0;
    while (row < rows.length) {
      ensure(28); const top = y;
      while (row < rows.length && bottom - y >= 28) {
        const take = Math.min(rows[row].length - offset, Math.floor((bottom - y - 8) / leading));
        const h = Math.min(bottom - y, Math.max(minHeights[row], take * leading + 8));
        rows[row].slice(offset, offset + take).forEach((line, j) => text(line, left + labelWidth + 4, y + (h - take * leading) / 2 + j * leading));
        rule(left + labelWidth, y + h, right, { lineWidth: CONTRACT_STYLE.innerBorder });
        y += h; offset += take;
        if (offset === rows[row].length) { row++; offset = 0; }
      }
      rect(left, top, usable, y - top, { lineWidth: CONTRACT_STYLE.border });
      commands.push({ type: 'line', x: left + labelWidth, y: top, endX: left + labelWidth, endY: y, color: red, lineWidth: CONTRACT_STYLE.innerBorder });
      text('备', left + labelWidth / 2, top + (y - top) / 3 - 4, 12, { align: 'center', bold: true });
      text('注', left + labelWidth / 2, top + (y - top) * 2 / 3 - 4, 12, { align: 'center', bold: true });
      if (row < rows.length) page();
    }
  }
  notesBox([data.remark1 || '', data.remark2 || '', data.remark3 || '']); y += 5;
  standardContractClauses(data).forEach(clause => block(clause, { leading: 11, gap: 0 }));
  y += 10;

  const signatureWidth = usable / 2;
  const fields = [
    ['单位名称(章)：', data.buyerCompany, data.supplier],
    ['开户银行：', data.buyerBank, data.supplierBank], ['账号：', data.buyerAccount, data.supplierAccount],
  ];
  const signatureRows = fields.map(([label, buyer, supplier]) => [
    { text: label + (buyer || ''), x: left + 12, w: signatureWidth - 20 },
    { text: label + (supplier || ''), x: left + signatureWidth, w: signatureWidth - 8 },
  ]);
  signatureRows.push([
    { text: '税号：' + (data.buyerTax || ''), x: left + 12, w: signatureWidth - 20 },
    { text: '税号：' + (data.supplierTax || ''), x: left + signatureWidth, w: 156 },
    { text: '传真：' + (data.supplierFax || ''), x: left + signatureWidth + 160, w: signatureWidth - 168 },
  ], [
    { text: '经办人：' + (data.buyerAgent || ''), x: left + 12, w: 100 },
    { text: '批准：' + (data.buyerApproval || ''), x: left + 120, w: signatureWidth - 128 },
    { text: '联系电话：' + (data.supplierPhone || ''), x: left + signatureWidth, w: 148 },
    { text: '经办人：' + (data.supplierAgent || ''), x: left + signatureWidth + 154, w: signatureWidth - 162 },
  ]);
  signatureRows.forEach(row => row.forEach(cell => { cell.lines = wrap(cell.text, cell.w); }));
  const signatureHeight = 16 + signatureRows.reduce((h, row) => h + Math.max(...row.map(cell => cell.lines.length)) * leading + 4, 0);
  if (signatureHeight <= bottom - 150) ensure(signatureHeight);
  function signatureHeading() {
    ensure(32);
    text('需          方', left + 12, y);
    text('供          方', left + signatureWidth, y); y += 16;
  }
  signatureHeading();
  for (const row of signatureRows) {
    const count = Math.max(...row.map(cell => cell.lines.length));
    if (count * leading <= bottom - 150 && y + count * leading > bottom) { page(); signatureHeading(); }
    for (let i = 0; i < count; i++) {
      if (y + leading > bottom) { page(); signatureHeading(); }
      row.forEach(cell => { if (cell.lines[i] !== undefined) text(cell.lines[i], cell.x, y); }); y += leading;
    }
    y += 4;
  }
  return pages;
}
