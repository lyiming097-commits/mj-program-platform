import { taskFlowProducts } from './task-execution-flow.js';

const amount = (value, unit = '') => `${Number(value || 0)} ${unit}`.trim();
const text = value => value || '待回传';

// Current product-level receipts are authoritative, including for imported historical tasks.
export function taskFlowObservations(state, task, productId) {
  const summary = [], materials = [], inspections = [], inbound = [], shipments = [];
  for (const product of taskFlowProducts(task, productId)) {
    const auxiliary = product.executionMode === 'direct_purchase';
    const purchases = (state.purchases || []).filter(row => row.allocations?.some(a => a.taskId === task.id && a.taskProductId === product.id));
    for (const row of purchases) {
      const allocated = row.allocations.filter(a=>a.taskId===task.id&&a.taskProductId===product.id).reduce((sum,a)=>sum+Number(a.quantity||0),0);
      const share = auxiliary ? Number(row.quantity)>0?allocated/Number(row.quantity):0 : 1;
      const stored = (auxiliary ? row.stored : row.actualPosted ?? row.stored) * share;
      materials.push({
        id: `${product.id}:${row.id}`, product: product.name, name: row.name, supplier: row.supplier,
        purchaseOrderNumber: row.number, arrival: `${amount(Number(row.received)*share, row.unit)} / ${amount(Number(row.quantity)*share, row.unit)}`,
        qualityLabel: row.inspectionApplicable === false ? '无需检验' : row.abnormalQty > 0 ? '检验异常' : row.pendingInspection > 0 ? '待检验' : row.received > 0 ? '已有检验回传' : '待回传',
        inspection: row.inspectionApplicable === false ? '无需检验' : row.abnormalQty > 0 ? '检验异常' : row.pendingInspection > 0 ? '待检验' : row.received > 0 ? '已有检验回传' : '待回传',
        affected: Number(row.abnormalQty)*share, affectedText: amount(Number(row.abnormalQty)*share, row.unit), stored, storedText: amount(stored, row.unit),
        warehouseNo: (row.warehouseFacts?.documents || []).filter(doc => doc.active !== false).map(doc => doc.documentNumber || doc.number).filter(Boolean).join('、') || '待回传',
        note: row.warehouseFacts?.note || '',
      });
    }
    const facts = task.server?.products?.find(row => row.id === product.id)?.warehouseFacts || [];
    const receipts = facts.filter(row => row.kind === 'finished_receipt');
    const issues = facts.filter(row => row.kind === 'finished_issue');
    const localInspections=task.server?.products?.find(row=>row.id===product.id)?.assemblyInspections||[];
    for(const row of localInspections)inspections.push({
      id:row.id,product:product.name,quantity:amount(row.quantity,product.unit),
      conclusion:row.decision==='pass'?'检验合格':'检验不合格，返工处理',
      note:row.note||'',byTime:[row.byName,row.at].filter(Boolean).join(' / '),
    });
    for (const receipt of receipts) {
      const snapshot = receipt.sourceSnapshot || {};
      if (Number(receipt.inspectedQuantity) > 0) inspections.push({
        id: `inspection:${receipt.id}`, product: product.name, quantity: amount(receipt.inspectedQuantity, product.unit),
        conclusion: Number(receipt.abnormalQuantity) > 0 ? '检验异常' : '检验合格', note: snapshot.note || '',
        byTime: `${text(snapshot.inspectorName)} / ${text(receipt.asOf)}`,
      });
      // finished_receipt.qualifiedQuantity is the imported posted quantity.
      inbound.push({ id: receipt.id, product: product.name, warehouse: text(snapshot.documentNumber || snapshot.warehouseNo), quantityValue: receipt.qualifiedQuantity, quantity: amount(receipt.qualifiedQuantity, product.unit), quality: receipt.inspectionRequired === false ? '无需检验' : Number(receipt.abnormalQuantity) > 0 ? '检验异常' : Number(receipt.inspectedQuantity) > 0 ? '已有检验回传' : '待回传', date: receipt.asOf });
    }
    for (const issue of issues) {
      const snapshot = issue.sourceSnapshot || {};
      shipments.push({ id: issue.id, product: product.name, quantityValue: issue.qualifiedQuantity, quantity: amount(issue.qualifiedQuantity, product.unit), tracking: [snapshot.carrier, snapshot.trackingNumber || snapshot.trackingNo].filter(Boolean).join(' / ') || '待回传', date: issue.asOf, status: snapshot.customerStatus || '仓储已回传出库' });
    }
    const rows = materials.filter(row => row.product === product.name && row.id.startsWith(`${product.id}:`));
    if(auxiliary)for(const row of rows){
      inspections.push({id:`inspection:${row.id}`,product:product.name,quantity:row.arrival,conclusion:row.qualityLabel,note:row.note,byTime:'仓储回执'});
      inbound.push({id:`inbound:${row.id}`,product:product.name,warehouse:row.warehouseNo,quantityValue:row.stored,quantity:row.storedText,quality:row.qualityLabel,date:''});
    }
    summary.push({ id: product.id, name: product.name,
      arrival: purchases.some(row => row.received > 0) ? purchases.every(row => Number(row.received) >= Number(row.quantity)) ? '全部到货' : '部分到货' : '待回传',
      materialQuality: rows.some(row => row.qualityLabel === '检验异常') ? '检验异常' : rows.some(row => row.qualityLabel === '待检验') ? '待检验' : rows.some(row => row.qualityLabel === '已有检验回传') ? '已有检验回传' : '待回传',
      materialStorage: rows.some(row => Number(row.stored) > 0) ? '已有物料入库' : '待回传',
      finishedQuality: auxiliary ? rows.map(row=>row.qualityLabel).filter((value,index,all)=>all.indexOf(value)===index).join('、')||'待回传' : receipts.some(row=>Number(row.inspectedQuantity)>0) ? receipts.some(row=>Number(row.abnormalQuantity)>0) ? '检验异常' : '已有检验回传' : localInspections.length?(localInspections.some(row=>row.decision==='fail')?'有返工记录':'已有检验记录'):'待回传',
      finishedInbound: auxiliary ? rows.length?`已入库 ${amount(rows.reduce((sum,row)=>sum+Number(row.stored||0),0),product.unit)}`:'待回传' : receipts.length ? `已入库 ${amount(receipts.reduce((sum,row)=>sum+Number(row.sourceSnapshot?.postedQuantity??row.qualifiedQuantity??0),0), product.unit)}` : '待回传',
      shipping: issues.length ? `已出库 ${amount(issues.reduce((sum,row)=>sum+Number(row.qualifiedQuantity||0),0), product.unit)}` : '待回传',
    });
  }
  return { summary, materials, inspections, inbound, shipments };
}
