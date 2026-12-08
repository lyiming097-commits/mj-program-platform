import defaults from '../data/settings-defaults.json' with { type: 'json' };

export function businessSettings(state) {
  if(state.server)return fromServerSnapshot(state.server.businessSettings?.data || {});
  const saved=state.server?.businessSettings?.data
    ? fromServerSnapshot(state.server.businessSettings.data)
    : state.modules?.procurement?.data?.appSettings||{};
  return {...structuredClone(defaults.settings),...structuredClone(saved),...fixedBusinessDefinitions(),targetDateRules:{...defaults.settings.targetDateRules,...saved.targetDateRules}};
}

function labels(rows) {
  return (Array.isArray(rows) ? rows : []).filter(row => row?.enabled !== false).sort((a,b) => Number(a?.sortOrder || 0) - Number(b?.sortOrder || 0)).map(row => typeof row === 'string' ? row : row.label).filter(Boolean);
}

function fixedBusinessDefinitions() {
  const fixed = defaults.settings;
  return structuredClone(Object.fromEntries(['purchaseExpenseCategories', 'paymentMethods', 'paymentTerms',
    'invoiceTypes', 'arrivalStatuses', 'inspectionResults', 'warehouseLocations',
    'defaultDetailMode', 'templates'].map(key => [key, fixed[key]])));
}

/** Convert the versioned server document to the legacy read shape used by forms. */
export function fromServerSnapshot(data = {}) {
  const options=data.options||{}, workflow=data.workflow||{}, supplier=data.supplier||{};
  return {
    ...fixedBusinessDefinitions(),
    demandTypes: labels(options.demandTypes),
    departments: [],
    orderTypes: labels(options.materialTypes),
    supplierStatuses: labels(supplier.statuses),
    workflowDays: workflow.nodeDays || {},
    reminderRules: workflow.reminderRules || {},
    targetDateRules: workflow.targetDateRules || {},
    productLibrary: { series: [], products: [], items: [] },
  };
}
export function demandTemplateColumns(template) {
  const aliases={productCode:'code',productName:'name',unitPrice:'price',arrivalDate:'due',note:'requirement'};
  return (template?.columns||[]).flatMap(key=>{
    const source=defaults.lineColumns.find(column=>column.key===key);
    return source?[[aliases[key]||key,source.label,['unitPrice','quantity'].includes(key)?'number':key==='arrivalDate'?'date':undefined]]:[];
  });
}
/** V2.3 purchaseTargetDateInfo, with its saved settings supplied explicitly. */
export function demandTargetDate(order,settings) {
  if(order.server){
    const snapshot=order.server.targetDateSnapshot || {};
    return {sourceType:order.sourceType, sourceNo:order.sourceNo||order.number, sourceName:order.name,
      baseDate:snapshot.baseDate||'', baseLabel:'交付／使用日期',
      targetDate:order.server.procurementTargetDate||snapshot.targetDate||'',
      formula:snapshot.targetDate?`交付／使用日期 ${snapshot.baseDate} - 生产 ${snapshot.productionDays} 天 - 预留 ${snapshot.reserveDays} 天`:'历史单据未保存倒排计划'};
  }
  const rules={...defaults.settings.targetDateRules,...settings.targetDateRules};
  const sourceType=order.sourceType||'部门需求',sourceNo=order.sourceNo||order.id||'',sourceName=order.sourceName||order.name||'采购需求';
  const explicit=Number(order.reserveDays),sales=sourceType==='销售任务单';
  const reserveDays=Number.isFinite(explicit)&&explicit>0?explicit:Number(rules[sourceType==='备库需求'?'stockReserveDays':sourceType==='研发项目'?'rdReserveDays':sales?'salesReserveDays':'departmentReserveDays']||0);
  const productionDays=sales?(Number.isFinite(Number(order.productionLeadDays))?Number(order.productionLeadDays):Number(rules.salesProductionDays||0)):0;
  const baseDate=(sales?order.shipmentDate:order.sourceDueDate)||order.sourceDueDate||order.due||'';
  const baseLabel=sales?'任务交付日期':sourceType==='备库需求'?'备库要求日期':sourceType==='研发项目'?'研发需求日期':'需求使用日期';
  const targetDate=baseDate&&Number.isFinite(Date.parse(baseDate))?new Date(Date.parse(baseDate)-(productionDays+reserveDays)*86400000).toISOString().slice(0,10):order.due||'';
  return {sourceType,sourceNo,sourceName,baseDate,baseLabel,targetDate,formula:`${baseLabel} ${baseDate||'未设置'} - ${sales?`生产时间 ${productionDays} 天 - `:''}预留时间 ${reserveDays} 天`};
}
