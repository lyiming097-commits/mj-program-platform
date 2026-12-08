import {movementFieldValue} from "./movementSelectors.js";
import { SCREENSHOT_FIELD_MAP, screenshotFields, screenshotValue } from './finance/screenshotFields.js';
import { orderScreenshotColumns } from './finance/columnOrder.js';
import { columnKey, visibleColumns } from './tableColumnVisibility.js';

export function movementFieldWidth(field) {
  return ({party:200,warehouse:220,quantity:180,status:130,owner:130,source:200}[field.sourceKey||field.key])||150;
}

export function movementColumnValue(kind,record,line,key){
  if (SCREENSHOT_FIELD_MAP.has(key)) return screenshotValue(record, line, key);
  if(key==='quantity')return line.quantity||"0";
  if(key==='warehouse')return line.warehouseName||record.warehouse||'—';
  if(key==='location')return line.location||record.location||'—';
  if(['code','name','spec','unit'].includes(key))return line[key]||'—';
  if(key==='type')return record.type||'—';
  if(key==='date')return record.date||record.planDate||'—';
  const value = movementFieldValue(kind,record,key);
  return value === null || value === undefined || value === '' ? '未提供' : value;
}

// Expand legacy combined fields without rewriting company configuration.
export function movementFieldLabel(field, kind) {
  const key = field.sourceKey || field.key;
  if (key === 'party') return kind === 'outbound' ? '去向' : '往来方';
  return field.label;
}

export function movementColumns(fields, kind, context = null) {
  const status=fields.find(field=>(field.sourceKey||field.key)==='status');
  const columns = [
    {key:'number',label:'单据号 / 公司',scope:'document',width:210,sort:'number',sticky:'document'},
    {key:'type',label:'业务类型',scope:'document',width:125},
    {key:'date',label:'日期',scope:'document',width:110,sort:'date'},
    ...(status?[{...status,key:'status',scope:'document',width:130,sort:'status'}]:[]),
    {key:'actions',label:'操作',scope:'document',width:115,sticky:'actions'},
    ...[['code','物料代码',150],['name','物料名称',180],['spec','规格',160],['unit','单位',75]].map(([key,label,width])=>({key,label,width,scope:'line'})),
    ...fields.filter(field=>(field.sourceKey||field.key)!=='status' && (!SCREENSHOT_FIELD_MAP.has(field.sourceKey || field.key) || field.key !== (field.sourceKey || field.key))).flatMap(field=>{
      const key=field.sourceKey||field.key;
      const snapshot=SCREENSHOT_FIELD_MAP.get(key);
      if(snapshot)return [{...snapshot,...field,key:field.key,valueKey:key,screenshot:true,sort:snapshot.filter?key:undefined}];
      if(key==='warehouse')return [{...field,key:`${field.key}:warehouse`,valueKey:'warehouse',label:'仓库',scope:'line',width:160},{key:`${field.key}:location`,valueKey:'location',label:'库位',scope:'line',width:130}];
      return [{...field,key:field.key,valueKey:key,label:movementFieldLabel(field,kind),scope:key==='quantity'?'line':'document',width:movementFieldWidth(field),sort:['source','party','owner'].includes(key)?key:undefined}];
    }),
  ];
  if (!context) return columns;
  const profile = context.sourceType === 'production' && kind === 'outbound' ? 'feeding' : context.sourceType;
  const visible = new Set(fields.map(row=>row.key));
  const configuration = (context.configuration || []).map(row=>({...row,enabled:row.enabled !== false && visible.has(row.key)}));
  const snapshots = screenshotFields(profile, {actual:context.actual,configuration});
  const existing = new Set(columns.map(row => row.key));
  const combined = orderScreenshotColumns([
    ...columns,
    ...snapshots
      .filter(row => !existing.has(row.key))
      .map(row => ({ ...row, valueKey: row.key, screenshot: true, sort: row.filter ? row.key : undefined })),
  ], profile, context.configuration || []);
  const configured = new Map();
  for (const row of context.configuration || []) {
    const key = row.key || row.fieldKey || row.sourceKey;
    if (key) configured.set(String(key), row);
    if (row.sourceKey) configured.set(String(row.sourceKey), row);
  }
  const allowed = (column) => {
    const exact = configured.get(String(column.key));
    const source = configured.get(String(columnKey(column)));
    const setting = exact || source;
    return setting ? setting.enabled !== false : true;
  };
  return visibleColumns(combined, { expanded: context.expanded === true, include: allowed });
}

export function sourceProgressStatus(row){
  if(row.sourceValid===false)return '来源失效';
  if(row.closedDate||row.sourceClosedFlag)return '已结案';
  const lines=row.lines||[];
  if(lines.length&&lines.every(line=>Number(line.progress?.received||0)>=Number(line.quantity)))return '已完成';
  if(lines.some(line=>Number(line.progress?.pending||0)>0))return lines.some(line=>Number(line.progress?.remaining||0)>0)?'部分收货':'待完成入库';
  return lines.some(line=>Number(line.progress?.received||0)>0)?'部分收货':'待收货';
}
