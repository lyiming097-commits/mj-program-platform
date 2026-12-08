import { isSupportedParameter } from './warehouseSettingsCatalog.js';
import { productionReceiptStatus } from "./receivingProgress.js";
import { quantityUnits } from '../utils/quantities.js';

const MOVEMENT_BUILTINS = new Set(["party", "warehouse", "quantity", "status", "source", "owner", "itemCount"]);

const index = (rows = []) => new Map(rows.map((row) => [String(row.id), row]));
const displayStatus = status => status === '低于安全线' ? '正常' : status;
const localDate = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
const recordId = (row) => row.documentNo || row.requisitionNo || row.taskNo || row.requestNo || String(row.id);

export function adaptWarehouseBundle(bundle = {}) {
  const aging = index(bundle.aging);
  bundle = { ...bundle, balances: (bundle.balances || []).map(row => ({ ...row, ...aging.get(String(row.id)) })) };
  const warehouses = (bundle.warehouses || []).map((row) => ({ ...row, backendId: String(row.id), type: row.warehouseType, location: row.locationDescription || "", manager: row.managerName || "", capacity: Number(row.capacity || 0) }));
  const wh = index(warehouses);
  const locations = (bundle.locations || []).map((row) => ({ ...row, backendId: String(row.id), warehouse: wh.get(String(row.warehouseId))?.name || "", strategy: row.allocationStrategy || "", smart: row.smartFeatures || "", route: row.pickingRoute || "", capacity: Number(row.capacity || 0), occupied: Number(row.occupied || 0) }));
  const loc = index(locations);
  const materialCompanyProfiles = (bundle.materialCompanyProfiles || []).filter(row => String(row.companyId) === String(bundle.companyId));
  const profiles = new Map(materialCompanyProfiles.map(row => [String(row.materialId), row]));
  const materials = (bundle.materials || []).map((row) => {
    const defaultWarehouseId = profiles.get(String(row.id))?.defaultWarehouseId || '';
    return { ...row, backendId: String(row.id), spec: row.specification || "", defaultWarehouseId,
      defaultWarehouse: wh.get(String(defaultWarehouseId))?.name || "" };
  });
  const mat = index(materials);
  const stock = (bundle.balances || []).map((row) => ({ ...row, status:displayStatus(row.status), id: String(row.id), backendId: String(row.id), code: row.materialCode || mat.get(String(row.materialId))?.code || "", name: row.materialName || mat.get(String(row.materialId))?.name || "", spec: row.specification || "", category: row.category || "", warehouse: row.warehouseName || wh.get(String(row.warehouseId))?.name || "", location: row.locationCode || loc.get(String(row.locationId))?.code || "", batch: row.batchNo || "", onHand: row.onHandQuantity || "0", locked: row.lockedQuantity || "0", last: row.lastMovementAt || "", trend: row.recentTrend || "0", unitCost: row.unitCost ?? "", receivedDate: row.receivedDate, movement30d: row.movementCount30d || 0 }));
  stock.forEach((row, position) => { row.movement30d = bundle.balances[position].movement30d ?? row.movement30d; });
  const stockById = index(stock);
  const lineWarehouse = (row) => row.warehouseId || row.defaultWarehouseId || stockById.get(String(row.balanceId))?.warehouseId || loc.get(String(row.locationId))?.warehouseId || "";
  const line = (row) => ({ ...row, status:displayStatus(row.status), id: String(row.id), backendId: String(row.id), code: row.materialCode || mat.get(String(row.materialId))?.code || "", name: row.materialName || mat.get(String(row.materialId))?.name || "", spec: row.specification || "", unit: row.unit ?? mat.get(String(row.materialId))?.unit ?? "", quantity: row.actualQuantity ?? row.quantity ?? row.requestedQuantity ?? row.orderedQuantity ?? row.plannedQuantity ?? "0", registeredQuantity: row.registeredQuantity, batch: row.batchNo || "", stockId: row.balanceId || "", warehouseId: lineWarehouse(row), warehouseName: row.warehouseName || wh.get(String(lineWarehouse(row)))?.name || "", location: row.locationCode || loc.get(String(row.locationId))?.code || "", purchaseLineId: row.purchaseOrderLineId, productionLineId: row.productionOutputLineId, feedingLineId: row.productionFeedingLineId, salesLineId: row.salesRequestLineId });
  const events = (rows = []) => rows.map((event) => ({ ...event, time: event.occurredAt || "", by: event.effectiveUserName || event.actorName || "", actorBy: event.actorName || "", text: event.text || "" }));
  const movements = (rows = [], kind) => rows.map((row) => ({ ...row, id: String(row.id), number: recordId(row), backendId: String(row.id), type: row.inboundType || row.outboundType, source: row.sourceDisplay || "", party: row.partyName || "", target: row.targetName || "", warehouse: row.warehouseName || wh.get(String(row.warehouseId))?.name || "", location: row.locationSummary || loc.get(String(row.defaultLocationId))?.code || (row.lines || []).map((item) => item.locationCode || loc.get(String(item.locationId))?.code).filter(Boolean).join("、") || "待分配", quantity: row.totalQuantity || "0", date: row.documentDate, owner: row.ownerName || "", items: (row.lines || []).map(line), records: events(row.events), purchaseOrderId: row.purchaseOrderId, productionTaskId: row.productionTaskId, salesRequestId: row.salesRequestId, requisitionId: row.productionRequisitionId, putawayAssignment: row.putawayAssignment ? { owner: row.putawayAssignment.assigneeName, signature: row.putawayAssignment.sourceSignature } : null, kind }));
  const inbound = movements(bundle.inbound, "inbound");
  const outbound = movements(bundle.outbound, "outbound");
  const overviewPending = kind => (bundle.overview?.[kind==='inbound'?'pendingInbound':'pendingOutbound']||[]).map(row=>
    row.resource==='transfers' ? adaptWarehouseBundle({...bundle,overview:null,transfers:[row]}).transfers[0] : movements([row],kind)[0]);
  const overviewPendingInbound = overviewPending('inbound');
  const overviewPendingOutbound = overviewPending('outbound');
  const purchaseOrders = (bundle.purchaseOrders || []).map((row) => ({ ...row, id: String(row.id), number: recordId(row), backendId: String(row.id), supplier: row.supplierName, date: row.orderDate, buyer: row.buyerName, warehouseIds: row.warehouseIds || [], lines: (row.lines || []).map((entry) => ({ ...line(entry), quantity: entry.orderedQuantity, historicalReceived: entry.historicalReceivedQuantity || "0" })) }));
  const productionTasks = (bundle.productionTasks || []).map((row) => {
    const lines = (row.lines || []).map((entry) => ({ ...line(entry), quantity: entry.plannedQuantity, historicalReceived: entry.historicalQualifiedReceivedQuantity || "0" }));
    const status = productionReceiptStatus({inbound}, {...row, id: String(row.id), lines});
    return { ...row, id: String(row.id), number: recordId(row), backendId: String(row.id), date: row.taskDate, workshop: row.workshopName, owner: row.ownerName, status, lines, feedingLines: (row.feedingLines || []).map((entry) => ({ ...line(entry), quantity: entry.plannedQuantity })) };
  });
  const salesRequests = (bundle.salesRequests || []).map((row) => {
    const lines = (row.lines || []).map((entry) => ({ ...line(entry), quantity: entry.requestedQuantity }));
    const warehouseStatus = lines.length && lines.every((entry) => entry.progress && quantityUnits(entry.progress.issued) >= quantityUnits(entry.quantity)) ? "全部出库"
      : lines.some((entry) => quantityUnits(entry.progress?.issued || '0') > 0n) ? "部分出库" : (row.deliveryPushes||[]).some(push=>push.sourceValid&&!["已出库","已完成"].includes(push.status)) ? "待办理" : "待销售下推";
    return { ...row, id: String(row.id), number: recordId(row), backendId: String(row.id), date: row.requestDate, customer: row.customerName, applicant: row.applicantName, approvalStatus: row.currentApprovalStatus, approvalId: row.currentApproval?.id || "", approver: row.currentApproval?.approverName || "", approvalDate: row.currentApproval?.decidedAt || "", approvalOpinion: row.currentApproval?.opinion || "", warehouseStatus, lines };
  });
  const productionRequisitions = (bundle.requisitions || []).map((row) => ({ ...row, id: String(row.id), number: recordId(row), backendId: String(row.id), taskId: row.productionTaskId, warehouse: wh.get(String(row.warehouseId))?.name || "", date: row.requisitionDate, receiver: row.receiverName, owner: row.ownerName, records: events(row.events), outboundId: row.outboundOrderId || "", lines: (row.lines || []).map((entry) => ({ ...entry, id: String(entry.id), feedingLineId: entry.feedingLineId, stockId: entry.balanceId || "", quantity: entry.requestedQuantity })) }));
  const transfers = (bundle.transfers || []).map((row) => ({ ...row, kind: "transfer", id: String(row.id), number: recordId(row), backendId: String(row.id), type: row.transferType, source: row.sourceDisplay || "", from: row.fromWarehouseName || wh.get(String(row.fromWarehouseId))?.name || "", to: row.toWarehouseName || wh.get(String(row.toWarehouseId))?.name || "", date: row.plannedDate, owner: row.ownerName, quantity: row.totalQuantity || "0", items: (row.lines || []).map((entry) => ({ ...line(entry), stockId: entry.sourceBalanceId, fromLocation: entry.fromLocationCode || loc.get(String(entry.fromLocationId))?.code || "", toLocation: entry.toLocationCode || loc.get(String(entry.toLocationId))?.code || "" })), records: events(row.events), transferDispatched: row.dispatched, transferReceived: row.received }));
  const counts = (bundle.counts || []).map((row) => ({ ...row, id: String(row.id), number: recordId(row), backendId: String(row.id), warehouse: wh.get(String(row.warehouseId))?.name || "", scope: row.scopeDescription, planDate: row.plannedDate, owner: row.ownerName, difference: Number(row.differenceQuantity || 0), items: (row.lines || []).map((entry) => ({ ...entry, ...stockById.get(String(entry.balanceId)), code:entry.materialCode || stockById.get(String(entry.balanceId))?.code, name:entry.materialName || stockById.get(String(entry.balanceId))?.name, location:entry.locationCode || stockById.get(String(entry.balanceId))?.location,batch:entry.batchNo || stockById.get(String(entry.balanceId))?.batch,lineId: String(entry.id), book: entry.bookQuantity, counted: entry.countedQuantity })), records: events(row.events) }));
  const configuration = bundle.configuration || {};
  const productTree = new Map();
  for (const row of bundle.materialTree || []) {
    const id = String(row.parentMaterialId);
    const product = productTree.get(id) || { ...mat.get(id), id, children: [] };
    const child = String(row.componentMaterialId);
    if (!product.children.includes(child)) product.children.push(child);
    productTree.set(id, product);
  }
  const parameters = { agingRules: [] };
  (configuration.parameters || []).filter(isSupportedParameter).forEach((row) => { parameters.agingRules.push({ ...row, backendId: String(row.id), builtIn: row.isBuiltin, order: row.sortOrder }); });
  const configField = (row, builtins) => ({ ...row, backendId: String(row.id), key: row.fieldKey, order: row.sortOrder, builtIn: builtins.has(row.fieldKey) });
  return {
    materialCategoryNodes: (bundle.materialCategoryNodes || []).map(row => ({...row, id:String(row.id), backendId:String(row.id)})),
    meta: { companyId: String(bundle.companyId || "all"), businessDate: bundle.overview?.businessDate || bundle.businessDate || localDate(), businessDateReady: Boolean(bundle.overview?.businessDate || bundle.businessDate), clockMinute: new Date().getHours() * 60 + new Date().getMinutes(), sequence: {}, loaded: true },
    companies: (bundle.companies || []).map((row)=>({...row,id:String(row.id),backendId:String(row.id)})), people: [], materialCategories: [...new Set(materials.map((row) => row.category))], warehouses, locations, materials, materialCompanyProfiles, stock,
    purchaseOrders, productionTasks, salesRequests, productionRequisitions, inbound, outbound, transfers, counts, overviewPendingInbound, overviewPendingOutbound,
    overviewAlerts: bundle.overview?.alerts ? adaptWarehouseBundle({balances:bundle.overview.alerts}).stock : [],
    purchaseReturns: (bundle.purchaseReturns || []).map(row=>({...row,id:String(row.id),backendId:String(row.id),number:row.documentNo,date:row.documentDate,owner:row.ownerName,quantity:row.totalQuantity,items:(row.lines||[]).map(entry=>({...line(entry),warehouseName:entry.warehouseName||wh.get(String(entry.warehouseId))?.name||'',location:entry.locationCode||loc.get(String(entry.locationId))?.code||''})),records:events(row.events)})),
    outsourcedOrders: (bundle.outsourcedOrders || []).map(row=>({...row,id:String(row.id),backendId:String(row.id),number:row.documentNo,date:row.orderDate,supplier:row.supplierName,owner:row.ownerName,lines:(row.lines||[]).map(entry=>({...line(entry),quantity:entry.orderedQuantity})),feedingLines:(row.feedingLines||[]).map(entry=>({...line(entry),quantity:entry.plannedQuantity}))})),
    productTree: [...productTree.values()],
    outsourcedReceipts: inbound.filter((row) => row.type === "委外入库" && !row.stockPosted).map((row) => ({ ...row, supplier: row.party, lines: row.items, status: "待入库" })),
    returnReceipts: inbound.filter((row) => row.type === "退料入库" && !row.stockPosted).map((row) => ({ ...row, lines: row.items, status: "待入库" })),
    stockCostProfiles: Object.fromEntries(stock.map((row) => [row.id, { unitCost: row.unitCost, receivedDate: row.receivedDate, movement30d: row.movement30d }])),
    barcodeRules: (bundle.barcodeRules || []).map((row) => ({ ...row, backendId: String(row.id), type: row.barcodeType, format: row.formatPattern, binding: row.bindingRule })),
    barcodeLabels: (bundle.barcodeLabels || []).map((row) => ({ ...row, backendId: String(row.id), type: row.barcodeType, target: row.targetSnapshot, printed: row.printedAt || "" })),
    settings: {
      movementTypes: { inbound: ["采购入库", "生产完工入库", "委外入库", "退料入库", "其他入库"], outbound: ["销售出库", "生产领料", "仓间调拨出库", "其他出库"] },
      statuses: { inbound: ["草稿", "待质检", "待上架", "待退货", "已完成"], outbound: ["待审核", "待出库", "待拣货", "已出库", "已完成"], transfer: ["待审核", "待备货", "待发出", "运输中", "待接收确认", "已完成"], count: ["待开始", "盘点中", "已完成"] },
      movementListFields: (configuration.movementListFields || []).map((row) => configField(row, MOVEMENT_BUILTINS)),
      dashboardMetrics: (configuration.dashboardWidgets || []).map((row) => ({ ...row, backendId: String(row.id), id: row.widgetKey, builtIn: row.widgetType === "builtin", order: row.sortOrder })), parameters,
    },
  };
}
