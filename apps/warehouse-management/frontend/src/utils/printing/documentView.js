import { formatDate, formatDateTimeSeconds } from '../dateTime.js';

export function renderDocument(session, record, kind, data) {
  const {append, sheet} = session;
  append('h1', data.title, sheet);
  const meta = append('section', '', sheet); meta.className = 'document-meta';
  append('p', `${record.companyName || ''}　${record.number || record.documentNo || ''}　${formatDate(record.date || record.documentDate || record.planDate)}`, meta);
  append('p', `来源：${record.source || record.purchaseOrderNo || ''}　往来方：${record.party || record.target || record.supplierName || ''}　负责人：${record.owner || record.ownerName || ''}`, meta);
  append('p', `状态：${record.status || ''}　仓库：${record.warehouse || ''}　库位：${record.location || ''}`, meta);
  if (kind === 'transfer') append('p', `调出：${record.fromCompanyName||record.companyName||''} / ${record.from || ''}　调入：${record.toCompanyName||record.companyName||''} / ${record.to || ''}`, meta);
  if (record.salesOrderNo || record.salesDeliveryPushId) append('p', `销售订单：${record.salesOrderNo || ''}　下推依据：${record.salesDeliveryPushNo || record.source || ''}　审批：${record.salesApproval?.status || ''} ${record.salesApproval?.by || ''} ${formatDateTimeSeconds(record.salesApproval?.date)}`, meta);
  if (kind === 'outbound') append('p', `仓库审核：${record.warehouseReview?.by || ''}　${formatDateTimeSeconds(record.warehouseReview?.date)}`, meta);
  const table = append('table', '', sheet), columns = append('colgroup', '', table);
  data.widths.forEach(width => {append('col', '', columns).style.width = `${width}%`;});
  const head = append('tr', '', append('thead', '', table));
  data.headers.forEach(value => {append('th', value, head).scope = 'col';});
  const body = append('tbody', '', table);
  data.rows.forEach(values => {const row = append('tr', '', body); values.forEach(value => append('td', value, row));});
  const totals = append('p', `登记／需求合计：${data.registered}　实际记账合计：${data.posted}`, sheet); totals.className = 'totals';
  if (data.snapshots) {
    const {fields,items,values} = data.snapshots;
    const value=(line,field)=>{
      const raw=values(line,field.key);
      return field.type==='date' && raw!=='未提供' ? (field.key.endsWith('At') ? formatDateTimeSeconds(raw) : formatDate(raw)) : raw;
    };
    append('h2', '来源与业务字段快照', sheet);
    const metadata = append('section', '', sheet);
    metadata.className = 'document-snapshot-meta';
    fields.filter(field=>field.scope === 'document').forEach(field=>append('p', `${field.label}：${value(null,field)}`, metadata));
    const extra = fields.filter(field=>field.scope === 'line');
    // Separate compact tables keep long snapshots legible on physical page widths.
    for (let index=0;index<extra.length;index+=4) {
      const group=extra.slice(index,index+4), target=append('table','',sheet), head=append('tr','',append('thead','',target));
      ['物料代码',...group.map(field=>field.label)].forEach(label=>append('th',label,head));
      const body=append('tbody','',target);
      items.forEach(line=>{const row=append('tr','',body);[line.code || line.materialCode || '未提供',...group.map(field=>value(line,field))].forEach(value=>append('td',value,row));});
    }
    append('p', '辅助计量、换算率和计划价格仅为快照；来源打印次数与本系统打印发起次数分别统计。', sheet);
  }
  if (record.note) append('p', record.note, sheet);
  const signatures = append('section', '', sheet); signatures.className = 'signatures';
  data.signatures.forEach(value => append('span', `${value}：____________`, signatures));
}
