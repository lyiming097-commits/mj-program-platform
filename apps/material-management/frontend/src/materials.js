import { reactive } from 'vue';
import { apiFetchRaw } from '@/api';

export const categories = reactive(['组件', '零件', '原材料']);
export const supplyTypes = reactive(['自制', '外购', '委外']);
export const processes = reactive(['钣金下料', '钣金折弯', '钣金五金', '钣金焊接', '钣金喷塑', '木工', '装配']);
export function applyDictionaries(data) { for (const [key,target] of [['materialCategory',categories],['supplyType',supplyTypes],['workshopProcess',processes]]) { if(Array.isArray(data?.[key])) target.splice(0,target.length,...data[key]); } }
export const fieldGroups = [
  { title: '基本信息', fields: [
    { key: 'materialCode', label: '物料代码', required: true, max: 128 },
    { key: 'drawingNumber', label: '图号', max: 128 },
    { key: 'materialName', label: '物料名称', required: true, max: 255 },
    { key: 'materialSpec', label: '物料规格', max: 500 },
    { key: 'unit', label: '单位', required: true, max: 32 },
    { key: 'materialStatus', label: '状态', options: ['启用','停用'], required: true },
    { key: 'materialCategory', label: '物料分类', options: categories, required: true },
    { key: 'supplyType', label: '来源类型', options: supplyTypes, required: true },
    { key: 'workshopProcess', label: '车间工艺', options: processes, multiple: true },
  ] },
  { title: '扩展资料', fields: [
    { key: 'newMaterialCode', label: '物料新代码', max: 128 },
    { key: 'materialMaterial', label: '材料', max: 255 },
    { key: 'materialFullName', label: '物料全称', max: 255 },
    { key: 'materialShortName', label: '物料简称', max: 255 },
    { key: 'netWeight', label: '净重', number: true },
    { key: 'grossWeight', label: '毛重', number: true },
    { key: 'partCycleDays', label: '零件周期（天）', number: true },
    { key: 'processingTimeHours', label: '加工时间（小时）', number: true },
  ] },
  { title: '工时与科目', fields: [
    { key: 'timedWorkHours', label: '计时工时（时）', number: true },
    { key: 'timedWorkPrice', label: '计时工价（元）', number: true },
    { key: 'pieceWorkHours', label: '计件工时（时）', number: true },
    { key: 'pieceWorkPrice', label: '计件工价（元）', number: true },
    { key: 'subjectLevelOne', label: '一级科目', max: 128 },
    { key: 'subjectLevelTwo', label: '二级科目', max: 128 },
    { key: 'subjectLevelThree', label: '三级科目', max: 128 },
  ] },
];
export function blankMaterial(source = {}) {
  return Object.fromEntries(fieldGroups.flatMap(group => group.fields).map(field => [field.key,
    field.multiple ? [...(Array.isArray(source[field.key]) ? source[field.key] : [])] : String(source[field.key] ?? (field.key === 'materialStatus' ? '启用' : ''))
  ]).concat([['remark', String(source.remark ?? '')]]));
}
export function display(value) {
  if (Array.isArray(value)) return value.join('、') || '—';
  return value === undefined || value === null || value === '' ? '—' : String(value);
}
export function confirmation(row, prefix) {
  if (row?.[`${prefix}ConfirmationExpired`] || (row?.[`${prefix}Confirmed`] && row?.[`${prefix}ConfirmationExpiresAt`] && Date.parse(row[`${prefix}ConfirmationExpiresAt`]) <= Date.now())) return '已过期';
  return row?.[`${prefix}Confirmed`] ? '已确认' : '未确认';
}
export function dateText(value) {
  if (!value || Number.isNaN(Date.parse(value))) return '—';
  return new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(value));
}
export function tableKeys(event) {
  if (event.target !== event.currentTarget || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
  event.preventDefault();
  event.currentTarget.scrollBy({ left: event.key === 'ArrowRight' ? 160 : -160 });
}


// Same interaction contract as the scaffold wide table: drag only blank cells.
export const tablePan = {
  mounted(element) {
    let start = null, dragged = false;
    const down = event => {
      dragged = false;
      if (event.pointerType !== 'mouse' || event.button !== 0 || event.target.closest('button,a,input,textarea,select,[contenteditable="true"],[role="option"]')) return;
      start = { id: event.pointerId, x: event.clientX, scroll: element.scrollLeft };
    };
    const move = event => {
      if (!start || event.pointerId !== start.id) return;
      if (event.buttons !== 1) { start = null; return; }
      const distance = event.clientX - start.x;
      if (Math.abs(distance) > 5) { dragged = true; element.setPointerCapture(event.pointerId); }
      if (dragged) { event.preventDefault(); element.scrollLeft = start.scroll - distance; }
    };
    const up = event => { if (element.hasPointerCapture(event.pointerId)) element.releasePointerCapture(event.pointerId); start = null; };
    const click = event => { if (dragged) { dragged = false; event.preventDefault(); event.stopPropagation(); } };
    const handlers = [['pointerdown',down], ['pointermove',move], ['pointerup',up], ['pointercancel',up], ['lostpointercapture',() => { start = null; }], ['click',click,true]];
    for (const args of handlers) element.addEventListener(...args);
    element._disposeMaterialTablePan = () => { for (const args of handlers) element.removeEventListener(...args); };
  },
  unmounted(element) { element._disposeMaterialTablePan?.(); },
};

export async function downloadFile(url, filename) {
  const response = await apiFetchRaw(url, { method:'GET' }, null, { timeoutMs:120000 });
  const href = URL.createObjectURL(await response.blob());
  const a=document.createElement('a'); a.href=href; a.download=filename; a.click();
  setTimeout(()=>URL.revokeObjectURL(href),1000);
}
