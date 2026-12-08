import { warehouseDifference } from '../data/server/warehouse-decimals.js';

const dispatchLabels = {
  queued: '等待下推', running: '正在下推', retry_wait: '等待重试核对',
  failed: '下推失败', succeeded: '已下推',
};

// Join by registration and execution target; product-level receipts also include
// other sources and cannot describe an individual finished-inbound registration.
export function taskFinishedInbounds(task, detail, productId) {
  const products = new Map((task.products || []).map(product => [product.id, product]));
  const flowProducts = new Map((detail.taskFlow?.products || []).map(product => [product.id, product]));
  return (detail.taskFlow?.preparations || [])
    .filter(record => record.action === 'stock' && !record.warehouseReservationKey
      && (!productId || record.taskProductId === productId))
    .map(registration => {
      const parent = products.get(registration.taskProductId) || flowProducts.get(registration.taskProductId);
      const target = registration.splitKey
        ? flowProducts.get(registration.taskProductId)?.executionTargets?.find(row => row.key === registration.splitKey)
        : parent;
      const dispatch = registration.warehouseDispatch;
      const warehouse = dispatch?.warehouse;
      const postedQuantity = warehouse?.postedQuantity ?? null;
      return {
        id: registration.id, registration,
        product: {
          name: target?.name || warehouse?.name || '产品信息待核对',
          code: target?.code || warehouse?.code || '',
          unit: target?.unit || warehouse?.unit || '',
        },
        parentName: registration.splitKey ? parent?.name || '' : '',
        postedQuantity,
        remainingQuantity: postedQuantity == null ? null : warehouseDifference(registration.quantity, postedQuantity),
        companyName: warehouse?.companyName || dispatch?.payload?.companyName || '',
        warehouseName: warehouse?.warehouseName || dispatch?.payload?.warehouseName || '',
        documentNumber: warehouse?.documentNumber || '',
        dispatchLabel: dispatch ? dispatchLabels[dispatch.status] || '下推状态待核对' : '未下推',
        warehouseStatus: warehouse?.status || '',
      };
    });
}
