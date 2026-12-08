import {formatCurrency,formatNumber,formatQuantityGroups} from '../utils/formatters.js';
export const DASHBOARD_METRICS=[{id:'stockValue',label:'库存金额'},{id:'todayInbound',label:'今日入库'},{id:'todayOutbound',label:'今日出库'},{id:'agingRisk',label:'库龄异常'}];
export function selectDashboardWidgets(state,overview){
  const values={stockValue:formatCurrency(overview.metrics.stockValue),todayInbound:formatQuantityGroups(overview.metrics.todayInboundByUnit),todayOutbound:formatQuantityGroups(overview.metrics.todayOutboundByUnit),agingRisk:formatNumber(overview.metrics.agingRisk)};
  return (state.settings.dashboardMetrics||[]).filter(row=>(!row.roleKey||row.roleKey==='manager')&&row.enabled).sort((a,b)=>a.order-b.order).map(row=>({...row,value:row.widgetType==='custom'?row.displayValue:values[row.widgetKey||row.id]??'—',action:row.widgetType==='custom'?null:row.widgetKey||row.id}));
}
