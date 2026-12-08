/** Intake uses real IDs and server-validated catalog metadata exclusively. */
export function intakeStatusLabel(task) {
  return ({ pending_review: '待接单审批', pending_receive: '待接收', partially_received: '部分接收', returned: '已退回修改', running: '已全部接收', completed: '已完成' })[task?.server?.status] || '审批记录';
}

export function intakeGroups(task, state) {
  const metadata = task?.server?.intakeSeries || [];
  const groups = metadata.map(group => ({ ...group, products: (task.products || []).filter(p => group.productIds.includes(p.id)) }));
  // A missing metadata response must never silently enable approval.
  if (!groups.length && task?.products?.length) return [{ seriesId: '', seriesName: '系列资料未加载', products: task.products, issues: ['请重新加载任务，确认产品系列资料'], defaultPurchaserUserId: '' }];
  return groups;
}

export function intakeIssues(task, state, draft, { includeMissing = true } = {}) {
  if (!task?.products?.length) return ['请先补齐结构化产品明细'];
  const issues = intakeGroups(task, state).flatMap(group => group.issues || []);
  for (const product of task.server?.products || []) {
    if (product.supply === "pending" && includeMissing && !draft.assignments.find(a=>a.productId===product.id)?.supply) issues.push(`${product.itemName}：请选择办理方式`);
  }
  for (const group of intakeGroups(task, state)) {
    const owners = group.products.map(p => draft.assignments.find(a => a.productId === p.id)?.purchaser || '');
    if (includeMissing && owners.some(owner => !owner)) issues.push(`${group.seriesName}：请选择${group.executionMode==='direct_purchase'?'辅料':'系列'}采购负责人`);
    if (new Set(owners).size > 1) issues.push(`${group.seriesName}：同一系列采购负责人不一致`);
    for (const owner of new Set(owners.filter(Boolean))) {
      if (!state.server?.people.employees.some(p => p.userId === owner && p.roles.some(role => ['admin', 'supervisor', 'purchaser'].includes(role)))) issues.push(`${group.seriesName}：指定采购负责人已失效或缺少采购应用权限`);
    }
  }
  return [...new Set(issues)];
}

export function initialIntakeAssignments(task) {
  return (task?.products || []).map(product => {
    const group = task.server.intakeSeries?.find(row => row.productIds.includes(product.id));
    return { productId: product.id, supply: task.server.products?.find(p=>p.id===product.id)?.supply === "pending" ? "" : undefined, purchaser: task.server.assignments.find(a => a.taskProductId === product.id)?.purchaserUserId || (!group?.issues?.length ? group?.defaultPurchaserUserId : '') || '' };
  });
}

export function initialReceiptAssignments(task) {
  return (task?.products || []).map(product => ({ productId: product.id,
    purchaser: task.server?.assignments?.find(row => row.taskProductId === product.id)?.purchaserUserId || '' }));
}

export function receiptSelection(task, draft) {
  const original = new Map((task?.server?.assignments || []).map(row => [row.taskProductId, row.purchaserUserId]));
  const proposed = new Map((draft?.assignments || []).map(row => [row.productId, row.purchaser]));
  const productIds = [], reassignments = [];
  for (const productId of draft?.productIds || []) {
    if (proposed.has(productId) && proposed.get(productId) !== original.get(productId)) {
      reassignments.push({ productId, purchaserUserId: proposed.get(productId) });
    } else {
      productIds.push(productId);
    }
  }
  return { productIds, reassignments };
}

export function reviewHistory(raw, people) {
  const name = id => people.find(p => p.userId === id)?.name || id || '';
  return (raw.reviews || []).map(review => ({
    id: review.id, round: review.roundNo, status: review.status, by: name(review.reviewerUserId), at: review.reviewedAt,
    note: review.reason, invalidationReason: review.invalidationReason,
    assignments: (review.assignmentSnapshot || []).map(row => {
      const id = row.taskProductId || row.task_product_id;
      const product = raw.products.find(p => p.id === id);
      const owner = row.purchaserUserId || row.purchaser_user_id;
      return { productId: id, product: row.productName || row.product_name || product?.itemName || '原产品明细',
        series: row.seriesName || row.series_name || '历史记录未保存系列',
        purchaser: row.purchaserName || row.purchaser_name || name(owner) || '未记录' };
    }),
  }));
}


export function receiptStatusLabel(task) {
  const status = task?.server?.receiptSummary?.status;
  return status === 'received' ? '已全部接收' : status === 'partial' ? '部分接收' : '待接收';
}

export function pendingReceiptIds(task, userId) {
  if (!userId || !['pending_receive', 'partially_received'].includes(task?.server?.status)) return [];
  return (task.server.assignments || []).filter(row => !row.receivedAt && row.purchaserUserId === userId).map(row => row.taskProductId);
}

export function productReceived(task, product) {
  if (!task?.server?.receiptSummary) return Boolean(task?.receivedAt);
  const assignment = task.server.assignments?.find(row => row.taskProductId === product.id);
  return assignment ? Boolean(assignment.receivedAt) : Boolean(task.receivedAt && task.server.status !== 'partially_received');
}

export function receiptProducts(task, state, onlyPending = false) {
  const people = state.server?.people?.employees || [];
  const person = id => people.find(row => row.userId === id)?.name || id || '';
  const pending = new Set(pendingReceiptIds(task, state.context.userId));
  return task.products.filter(product => !onlyPending || pending.has(product.id)).map(product => {
    const received = productReceived(task, product);
    const row = task.server?.assignments?.find(row => row.taskProductId === product.id) || (received ? task.server : {}) || {};
    const raw = task.server?.products?.find(row => row.id === product.id);
    const requiredDate = raw ? raw.requiredDate || task.server.requiredDeliveryDate : product.due || task.due;
    return { ...product, purchaser: row.purchaserName || person(row.purchaserUserId) || product.purchaser || '待指定',
      receiptStatus: received ? '已接收' : '待接收', confirmedDate: (received ? row.confirmedDeliveryDate : requiredDate) || '',
      receivedBy: person(row.receivedByUserId), receivedAt: row.receivedAt ? new Date(row.receivedAt).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' }) : '', receiveNote: row.receivedNote || '' };
  });
}
