const sourceEndStatuses = ['已结案', '来源失效'];
const receiptSourceStatuses = ['待收货', '部分收货', '待完成入库', '已完成', ...sourceEndStatuses];
const putawayStatuses = ['待上架', '已完成'];
const manualInboundStatuses = ['草稿', ...putawayStatuses];
const manualOutboundStatuses = ['待审核', '待拣货', '已出库', '已完成'];

// Source progress and document workflow states are different filter domains.
// Keep complete workflow choices even when a page is empty or filtered.
const movementStatusGroups = {
  inbound: {
    sources: {
      purchase: receiptSourceStatuses,
      outsourced: receiptSourceStatuses,
      production: ['待入库', '待完成入库', '部分入库', '已完成', ...sourceEndStatuses],
      other: manualInboundStatuses,
    },
    records: {
      purchase: ['待质检', '待上架', '待退货', '已完成'],
      outsourced: putawayStatuses,
      production: putawayStatuses,
      other: manualInboundStatuses,
      transfer: ['已完成'],
    },
  },
  outbound: {
    sources: {
      sales: ['待销售下推', '待办理', '部分出库', '全部出库', ...sourceEndStatuses],
      production: ['待领料', '草稿', '待实领', '待补领', '已出库', ...sourceEndStatuses],
      transfer: ['待审核', '待备货', '待发出', '运输中', '待接收确认', '已完成'],
      other: manualOutboundStatuses,
    },
    records: {
      sales: ['待审核', '待出库', '已出库', '已完成'],
      production: ['已出库', '已完成'],
      transfer: ['已出库'],
      other: manualOutboundStatuses,
    },
  },
};

export function movementStatusOptions({ kind, sourceType = 'all', actual = false, rows = [], value = '' }) {
  const groups = movementStatusGroups[kind]?.[actual ? 'records' : 'sources'];
  if (!groups) return [];
  // The source-list API excludes manual documents from "all sources".
  const statuses = sourceType === 'all'
    ? Object.entries(groups).filter(([type]) => actual || type !== 'other').flatMap(([, values]) => values)
    : groups[sourceType] || [];
  // Preserve historical statuses returned in this scope and the selected value
  // when pagination or other filters no longer return its original row.
  return [...new Set([...statuses, ...rows.map(row => row.status), value].filter(Boolean))];
}
export const movementTypes = {
  inbound:['采购入库','委外入库','生产完工入库','退料入库','生产退料','其他入库'],
  outbound:['销售出库','生产领料','仓间调拨出库','委外出库','其他出库','采购退货'],
};
export const purchaseReturnTypes=['未入库不合格','入库后退货'];
export const purchaseReturnStatuses=['待下推','已下推采购','待退回','已退回','已完成'];
