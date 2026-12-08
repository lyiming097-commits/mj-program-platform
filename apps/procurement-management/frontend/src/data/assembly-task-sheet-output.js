import { apiFetchRaw } from '../api.js';
import { assemblyTaskSheetMarkup } from '../domain/assembly-task-sheet-document.js';
import printStyles from '../styles/assembly-task-sheet-print.css?inline';
import printLogo from '../assets/assembly-task-sheet-logo.png?inline';

export async function printAssembly(sheet) {
  const popup = window.open('', '_blank', 'width=1180,height=800');
  if (!popup) throw new Error('浏览器阻止了打印窗口，请允许此站点打开弹窗。');
  popup.opener = null;
  popup.document.write(`<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title></title><style>@page{size:A4 landscape;margin:12mm}body{margin:0;padding:0;background:#fff}${printStyles}</style></head><body>${assemblyTaskSheetMarkup(sheet, printLogo)}</body></html>`);
  popup.document.title = sheet.number;
  popup.document.close();
  try {
    await Promise.all([popup.document.fonts.ready, ...Array.from(popup.document.images, image => image.decode())]);
    if (!popup.closed) { popup.focus(); popup.print(); }
  } catch {
    if (!popup.closed) popup.close();
    throw new Error('打印单据加载失败，请重新打开后重试。');
  }
}

export async function exportAssembly(sheet) {
  const response = await apiFetchRaw(`/api/procurement-management/assembly/sheets/${encodeURIComponent(sheet.id)}/export`);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = `生产任务单-装配车间-${sheet.number}.xlsx`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
