<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import FinanceSnapshotDetails from './FinanceSnapshotDetails.vue';
import { formatDate, formatDateTimeSeconds } from "@/utils/dateTime.js";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { computed, useId } from "vue";
import { Barcode, FileText, History, MapPin, PackageCheck, ScanLine, Workflow, X } from "@lucide/vue";
import WarehouseDetailDrawer from "@/components/common/WarehouseDetailDrawer.vue";

import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import {
  feedingLineProgress,
  movementNextAction,
  movementRequiresPutaway,
  productionLineProgress,
  purchaseLineProgress,
  salesLineProgress,
} from "@/data/movementSelectors.js";
import { useWarehouseStore } from "@/data/warehouseStore.js";
import { batchBarcode, documentBarcode, findRecord } from "@/data/warehouseSelectors.js";
import {describeQuantities,sumQuantities,formatQuantity as formatNumber} from '@/utils/quantities.js';
import PurchaseHandlingProgress from './PurchaseHandlingProgress.vue';
import ProcurementSyncStatus from '@/components/common/ProcurementSyncStatus.vue';

const props = defineProps({
  kind: { type: String, default: "" },
  id: { type: String, default: "" },
  busy: { type: Boolean, default: false },
  suspended: { type: Boolean, default: false },
  embedded: { type: Boolean, default: false },
  titleId: { type: String, default: "" },
});
const emit = defineEmits(["close", "advance", "verify-arrival", "putaway", "scan", "quality", "consumption", "purchase-return", "open-record", "print"]);
const { state } = useWarehouseStore();
const record = computed(() => findRecord(state, props.kind, props.id));
const ownTitleId = `movement-detail-title-${useId()}`;
const resolvedTitleId = computed(() => props.titleId || ownTitleId);
const detailContainerProps = computed(() => props.embedded ? {} : {
  open: Boolean(record.value),
  suspended: props.busy || props.suspended,
  labelledBy: resolvedTitleId.value,
});

const inbound = computed(() => props.kind === "inbound");
const title = computed(() => inbound.value ? "入库单详情" : "出库单详情");
const purchaseOrder = computed(() => state.purchaseOrders.find((row) => row.id === record.value?.purchaseOrderId));
const productionTask = computed(() => state.productionTasks.find((row) => row.id === record.value?.productionTaskId));
const salesRequest = computed(() => state.salesRequests.find((row) => row.id === record.value?.salesRequestId));

const nextAction = computed(() => movementNextAction(props.kind, record.value));
const nextLabel = computed(() => nextAction.value?.label || "");
const actionAllowed = action => !Array.isArray(record.value?.availableActions) || record.value.availableActions.includes(action);
const canVerifyArrival = computed(() => inbound.value
  && !(record.value?.workflowVersion >= 2 && record.value?.purchaseOrderId)
  && ["草稿", "待上架"].includes(record.value?.status)
  && !record.value?.stockPosted);
const canAssignPutaway = computed(() => inbound.value
  && movementRequiresPutaway(record.value)
  && record.value?.status === "待上架"
  && !record.value?.stockPosted
  && Boolean(record.value?.putawayAssignment));

function handleNext() {
  if (nextAction.value?.action === "quality") emit("quality", record.value);
  else if (nextAction.value?.action === "putaway") emit("putaway", record.value);
  else if (nextAction.value) emit("advance", { kind: props.kind, id: record.value.id });
}

const summaryFields = computed(() => {
  const row = record.value;
  if (!row) return [];
  const fields = [
    ["公司", row.companyName],
    [inbound.value ? "入库单号" : "出库单号", row.number],
    ["单据条码", documentBarcode(row)],
    ["业务类型", row.type],
    [inbound.value ? "往来方" : "去向", inbound.value ? row.party : row.target],
    ["来源单据", row.source],
  ];
  if (row.workflowVersion===1) fields.push(["办理流程","历史流程（保留原记账与处理记录）"]);
  if (inbound.value) {
    fields.push(['实收数量', describeQuantities((row.items||[]).map(line=>({...line,quantity:line.actualQuantity??line.quantity})))]);
    if (row.workflowVersion >= 2 && row.purchaseOrderId) {
      for (const [label,key] of [['合格数量','acceptedQuantity'],['不合格数量','rejectedQuantity']]) {
        fields.push([label, row.qualityChecked ? describeQuantities((row.items||[]).map(line=>({...line,quantity:line[key]??'0'}))) : '待质检']);
      }
    }
  }
  if (row.outsourcedReceiptId) fields.push(["原委外入库单",state.inbound.find(item=>item.id===row.outsourcedReceiptId)?.number||row.outsourcedReceiptId]);
  if (row.taskNo) fields.push(["任务单号", row.taskNo]);
  if (row.requisitionId) fields.push(["生产领料单号", state.productionRequisitions.find(item => item.id === row.requisitionId)?.number || "—"]);
  if (row.salesOrderNo) fields.push(["销售订单号", row.salesOrderNo]);
  if (row.salesApproval) {
    fields.push(["销售审批依据", row.salesApproval.status]);
    fields.push(["审批人 / 日期", `${row.salesApproval.by || "-"} · ${formatDateTimeSeconds(row.salesApproval.date)}`]);
  }
  fields.push(
    ["仓库", row.warehouse],
    ["作业位置", row.location],
    ["登记数量", describeQuantities((row.items||[]).map(line=>({...line,quantity:line.registeredQuantity??line.quantity})))],
    ["实际记账数量", describeQuantities((row.items||[]).map(line=>({...line,quantity:row.stockPosted?(inbound.value&&row.purchaseOrderId&&row.workflowVersion>=2?line.acceptedQuantity:line.quantity):0})))],
    ["打印发起", `${row.printCount||0} 次 · ${row.lastPrintedAt ? formatDateTimeSeconds(row.lastPrintedAt) : '暂无记录'}`],
    ["物料种类", `${row.itemCount || row.items?.length || 0} 个`],
    ["负责人", row.owner],
    ["优先级", ({ critical: "紧急", high: "高", normal: "普通" }[row.priority] || row.priority || "普通")],
    ["业务日期", formatDate(row.date)],
  );
  return fields;
});

function currentQuantity(lineKey, keyName) {
  return sumQuantities((record.value?.items || []).filter(item=>item[keyName]===lineKey).map(item=>item.quantity||'0'));
}

const progressTitle = computed(() => {
  if (purchaseOrder.value) return "采购物料进度";
  if (inbound.value && productionTask.value) return "生产任务入库进度";
  if (!inbound.value && record.value?.requisitionId && productionTask.value) return "任务投料与领料进度";
  if (salesRequest.value) return "销售申请物料进度";
  return "";
});

const progressHeaders = computed(() => {
  if (purchaseOrder.value) return ["物料", "单位", "采购数量", "本次登记", "累计入库", "剩余数量"];
  if (inbound.value && productionTask.value) return ["物料", "单位", "任务数量", "本次登记", "累计已入库", "待上架数量", "剩余可登记"];
  if (!inbound.value && record.value?.requisitionId && productionTask.value) return ["投料物料", "单位", "计划投料", "本次已领", "累计已领", "剩余可领"];
  if (salesRequest.value) return ["出库物料", "单位", "申请数量", "本次已出", "累计已出", "剩余可出"];
  return [];
});

const progressRows = computed(() => {
  if (purchaseOrder.value) return purchaseOrder.value.lines.map((line) => {
    const progress = purchaseLineProgress(state, purchaseOrder.value, line);
    return [line, line.unit, line.quantity, currentQuantity(line.id, "purchaseLineId"), progress.received, progress.remaining];
  });
  if (inbound.value && productionTask.value) return productionTask.value.lines.map((line) => {
    const progress = productionLineProgress(state, productionTask.value, line);
    return [line, line.unit, line.quantity, currentQuantity(line.id, "productionLineId"), progress.received, progress.pending, progress.remaining];
  });
  if (!inbound.value && record.value?.requisitionId && productionTask.value) return (productionTask.value.feedingLines || []).map((line) => {
    const progress = feedingLineProgress(state, productionTask.value, line);
    return [line, line.unit, line.quantity, currentQuantity(line.id, "feedingLineId"), progress.issued, progress.remaining];
  });
  if (salesRequest.value) return salesRequest.value.lines.map((line) => {
    const progress = salesLineProgress(state, salesRequest.value, line);
    return [line, line.unit, line.quantity, currentQuantity(line.id, "salesLineId"), progress.issued, progress.remaining];
  });
  return [];
});

const processSteps = computed(() => {
  const row = record.value;
  if (!row) return [];
  if (inbound.value && row.workflowVersion>=2 && row.purchaseOrderId) {
    const labels=["登记收货","逐项质检","合格品处理","不合格品处理","仓库已处理"];
    const goodsDone=row.qualityChecked&&row.items.every(line=>Number(line.acceptedQuantity||0)===0||row.stockPosted);
    const current=row.purchaseHandling?.warehouseHandled?5:goodsDone?3:row.qualityChecked?2:1;
    return labels.map((label,index)=>({label,state:index<current?'done':index===current?'current':'pending'}));
  }
  if (inbound.value && movementRequiresPutaway(row)) {
    const active = row.status === "草稿" ? 0 : row.status === "已完成" ? 3 : row.putawayAssignment ? 2 : 1;
    return ["确认收货", "作业分配", "完成入库"].map((label, index) => ({ label, state: index < active ? "done" : index === active ? "current" : "pending" }));
  }
  if (!inbound.value && row.salesDeliveryPushId) {
    const labels=["销售下推","仓库审核","备货完成","确认出库"];
    const done=row.stockPosted?4:row.prepared?3:row.status==="待出库"?2:1;
    return labels.map((label,index)=>({label,state:index<done?"done":index===done?"current":"pending"}));
  }
  if (!inbound.value && row.requisitionId) return ["生产任务单", "生产投料", "编辑领料单", "登记出库"].map((label) => ({ label, state: "done" }));
  const labels = inbound.value ? ["草稿", "待上架", "已完成"] : ["待审核", "待拣货", "已出库", "已完成"];
  const current = labels.indexOf(row.status);
  return labels.map((label, index) => ({ label, state: index < current ? "done" : index === current ? "current" : "pending" }));
});
</script>

<template>
  <component
    :is="embedded ? 'div' : WarehouseDetailDrawer"
    :class="{ 'wm-embedded-detail-shell': embedded }"
    v-bind="detailContainerProps"
    @close="emit('close')"
  >
    <header v-if="!embedded" class="wm-drawer-header">
      <span class="wm-drawer-icon"><FileText class="h-5 w-5" /></span>
      <div><h2 :id="resolvedTitleId">{{ title }}</h2><p>{{ record?.number }} · {{ record?.type }}</p></div>
      <WarehouseStatusBadge v-if="record?.status" :status="record.status" />
      <button type="button" class="wm-icon-button" aria-label="关闭详情" @click="emit('close')"><X class="h-4 w-4" /></button>
    </header>

    <div v-if="record" class="wm-drawer-body wm-movement-detail-body">
      <ProcurementSyncStatus :value="record.procurementIntegration" />
      <section class="wm-drawer-section">
        <h3><MapPin class="h-4 w-4" />单据信息</h3>
        <dl class="wm-detail-grid"><div v-for="field in summaryFields" :key="field[0]"><dt>{{ field[0] }}</dt><dd :class="{ 'wm-mono-value': field[0].includes('号') || field[0].includes('条码') }">{{ field[1] || "-" }}</dd></div></dl>
        <p v-if="record.note" class="wm-detail-note">{{ record.note }}</p>
        <p v-if="record.arrivalNote" class="wm-detail-note"><strong>到货说明：</strong>{{ record.arrivalNote }}</p>
        <p v-if="record.salesApproval?.opinion" class="wm-detail-note"><strong>审批意见：</strong>{{ record.salesApproval.opinion }}</p>
      </section>

      <p v-if="record.disabledReason" class="wm-scope-readonly" role="status">{{ record.disabledReason }}<template v-if="inbound && record.purchaseOrderId && !record.stockPosted">。历史收货可查；真实退货按原单及可退数量办理。</template></p>
      <p v-if="inbound && movementRequiresPutaway(record) && record.status !== '已完成' && !record.disabledReason" class="wm-detail-note">
        {{ record.putawayAssignment ? `已分配上架人员：${record.putawayAssignment.owner}。实际上架后点击“完成入库”。` : "确认收货后，请先完成作业分配，为每项到货物料选择上架库位。" }}
      </p>

      <PurchaseHandlingProgress v-if="inbound&&record.purchaseOrderId" :record="record" @open-return="emit('open-record',{kind:'purchaseReturn',record:{id:$event}})" />
      <section v-if="record.consumptionOrderIds?.length" class="wm-drawer-section"><h3>委外实际耗用记录</h3><button v-for="id in record.consumptionOrderIds" :key="id" type="button" class="wm-link-button" @click="emit('open-record',{kind:'outbound',record:{id}})">{{ state.outbound.find(row=>row.id===String(id))?.number||id }}</button></section>
      <section v-if="progressRows.length" class="wm-drawer-section">
        <h3><Workflow class="h-4 w-4" />{{ progressTitle }}</h3>
        <div class="wm-movement-detail-table-wrap">
          <table class="wm-movement-detail-table">
            <thead><tr><th v-for="header in progressHeaders" :key="header">{{ header }}</th></tr></thead>
            <tbody><tr v-for="row in progressRows" :key="row[0].id"><td><strong>{{ row[0].code }}</strong><span>{{ row[0].name }}</span></td><td>{{ row[1] }}</td><td v-for="(value,index) in row.slice(2)" :key="index">{{ formatNumber(value) }}</td></tr></tbody>
          </table>
        </div>
      </section>

      <section class="wm-drawer-section">
        <h3><PackageCheck class="h-4 w-4" />物料明细</h3>
        <div class="wm-movement-detail-table-wrap">
          <table class="wm-movement-detail-table wm-movement-item-table">
            <thead><tr><th>物料</th><th>规格型号</th><th>数量</th><th>库存单位成本</th><th>仓库 / 库位</th><th>批次</th><th>条码</th></tr></thead>
            <tbody><tr v-for="(line, index) in record.items || []" :key="line.id || `${line.code}-${index}`"><td><strong>{{ line.code }}</strong><span>{{ line.name }}</span></td><td>{{ line.spec || "-" }}</td><td>{{ formatNumber(line.quantity) }} {{ line.unit }}</td><td>{{ line.unitCost ?? '未提供' }}</td><td>{{ line.warehouseName || record.warehouse || "-" }} / {{ line.location || line.toLocation || record.location || "-" }}</td><td>{{ line.batch || "未分批" }}</td><td class="wm-mono-value"><Barcode class="h-3.5 w-3.5" />{{ line.barcode || batchBarcode(line) }}</td></tr></tbody>
          </table>
        </div>
      </section>

      <section class="wm-drawer-section">
        <h3><Workflow class="h-4 w-4" />处理进度</h3>
        <ol class="wm-movement-process-track"><li v-for="(step, index) in processSteps" :key="step.label" class="wm-movement-process-step" :class="`is-${step.state}`"><span>{{ step.state === "done" ? "✓" : index + 1 }}</span><div><strong>{{ step.label }}</strong><small>{{ step.state === "done" ? "已完成" : step.state === "current" ? "当前节点" : "待处理" }}</small></div></li></ol>
      </section>

      <FinanceSnapshotDetails :record="record" :kind="kind" :displayed-header-keys="['printCount']" :displayed-line-keys="['unitCost']" />
      <section v-if="record.records?.length" class="wm-drawer-section">
        <h3><History class="h-4 w-4" />处理记录</h3>
        <ol class="wm-history-list"><li v-for="entry in record.records" :key="`${entry.time}-${entry.text}`"><strong>{{ entry.text }}</strong><span><WarehouseTime :value="entry.time" precision="second" /> · {{ entry.by }}</span></li></ol>
      </section>
    </div>

    <footer v-if="record" class="wm-drawer-footer">
      <WarehouseDisabledHint  :disabled="busy||state.meta.companyId==='all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button type="button" class="wm-secondary-button" :disabled="busy||state.meta.companyId==='all'" @click="emit('print',record)">打印{{ inbound?'入库':'出库' }}单</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="inbound && record.outsourcedOrderId && record.stockPosted && !record.consumptionOrderIds?.length" :disabled="busy || state.meta.companyId==='all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button  type="button" class="wm-secondary-button" :disabled="busy || state.meta.companyId==='all'" @click="emit('consumption',record)">确认实际耗用并倒冲</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="inbound && record.workflowVersion >= 2 && record.purchaseOrderId && !record.stockPosted && record.qualityChecked" :disabled="busy || state.meta.companyId==='all' || !record.availableActions?.includes('quality')" :reason="(busy || state.meta.companyId==='all' ? ((busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))) : (record.actionDisabledReasons?.quality || record.disabledReason || '质检结果已用于入库或退货，不能直接修改'))"><button  type="button" class="wm-secondary-button" :disabled="busy || state.meta.companyId==='all' || !record.availableActions?.includes('quality')" :title="record.availableActions?.includes('quality') ? '' : record.actionDisabledReasons?.quality || record.disabledReason || '当前单据不允许修改质检结果'" @click="emit('quality',record)">修改质检</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="inbound && record.purchaseOrderId && (record.qualityChecked || record.stockPosted)" :disabled="busy || state.meta.companyId==='all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button  type="button" class="wm-secondary-button" :disabled="busy || state.meta.companyId==='all'" @click="emit('purchase-return',record)">采购退货</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="canVerifyArrival" :disabled="busy || state.meta.companyId==='all' || !actionAllowed('verify-arrival')" :reason="(busy || state.meta.companyId==='all' ? ((busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))) : (record.actionDisabledReasons?.['verify-arrival'] || record.disabledReason || '当前单据阶段不允许此操作'))"><button  type="button" class="wm-secondary-button" :disabled="busy || state.meta.companyId==='all' || !actionAllowed('verify-arrival')" :title="record.actionDisabledReasons?.['verify-arrival'] || ''" @click="emit('verify-arrival', record)">核对实际到货</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="canAssignPutaway" :disabled="busy || state.meta.companyId==='all' || !actionAllowed('putaway')" :reason="(busy || state.meta.companyId==='all' ? ((busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))) : (record.actionDisabledReasons?.['putaway'] || record.disabledReason || '当前单据阶段不允许此操作'))"><button  type="button" class="wm-secondary-button" :disabled="busy || state.meta.companyId==='all' || !actionAllowed('putaway')" :title="record.actionDisabledReasons?.putaway || ''" @click="emit('putaway', record)">{{ record.putawayAssignment ? "修改作业分配" : "作业分配" }}</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="nextLabel" :disabled="busy || state.meta.companyId==='all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button  type="button" class="wm-primary-button" :disabled="busy || state.meta.companyId==='all'" @click="handleNext">{{ nextLabel }}</button></WarehouseDisabledHint>
      <WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button type="button" class="wm-secondary-button" :disabled="busy" @click="emit('scan', record)"><ScanLine class="h-4 w-4" />扫码复核</button></WarehouseDisabledHint>
      <WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button type="button" class="wm-secondary-button" :disabled="busy" @click="emit('close')">关闭</button></WarehouseDisabledHint>
    </footer>
  </component>
</template>
