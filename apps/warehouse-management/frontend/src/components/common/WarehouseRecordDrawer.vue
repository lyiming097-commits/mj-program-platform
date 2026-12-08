<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { formatDate, formatDateTimeSeconds } from "@/utils/dateTime.js";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { computed } from "vue";
import { Box, FileText, History, MapPin, PackageCheck, X } from "@lucide/vue";
import WarehouseDetailDrawer from "./WarehouseDetailDrawer.vue";

import WarehouseStatusBadge from "./WarehouseStatusBadge.vue";
import { findRecord, availableQuantity } from "@/data/warehouseSelectors.js";
import { useWarehouseStore } from "@/data/warehouseStore.js";
import { formatCurrency } from "@/utils/formatters.js";
import {describeQuantities,formatQuantity as formatNumber} from '@/utils/quantities.js';

import { transferNextAction } from "@/data/operationFlow.js";
import FinanceSnapshotDetails from '@/components/movements/FinanceSnapshotDetails.vue';

const props = defineProps({ kind: { type: String, default: "" }, id: { type: String, default: "" }, busy: { type: Boolean, default: false }, suspended: Boolean, embedded: Boolean });
const emit = defineEmits(["close", "advance", "verify-arrival", "putaway", "adjust", "lock", "print"]);
const { state } = useWarehouseStore();
const record = computed(() => findRecord(state, props.kind, props.id));
const title = computed(() => ({ inbound: "入库单详情", outbound: "出库单详情", stock: "库存详情", transfer: "调拨单详情", count: "盘点任务详情" }[props.kind] || "记录详情"));
const nextLabel = computed(() => props.kind === "transfer" ? transferNextAction(record.value,{ignoreScope:true})?.label : ({ inbound: { 草稿: "确认收货", 待上架: "完成上架" }, outbound: { 待审核: "审核通过", 待拣货: "确认出库", 已出库: "完成归档" }, count: { 待开始: "开始盘点", 盘点中: "完成盘点" } }[props.kind]?.[record.value?.status] || ""));
const advanceReason=computed(()=>props.busy?'正在处理当前操作，请稍候':state.meta.companyId==='all'?'全部公司仅供查看，请先选择具体公司':props.kind==='transfer'&&!transferNextAction(record.value)?record.value?.disabledReason||'当前公司不能办理此步骤':'');
const detailContainerProps = computed(() => props.embedded ? {} : { open: Boolean(record.value), suspended: props.busy || props.suspended, labelledBy: "warehouse-record-title" });
const summaryFields = computed(() => {
  const row = record.value;
  if (!row) return [];
  if (props.kind === "stock") return [
    ["物料编码", row.code], ["物料名称", row.name], ["仓库", row.warehouse], ["库位", row.location], ["批次", row.batch || "未分批"], ["现有库存", `${formatNumber(row.onHand)} ${row.unit}`], ["锁定库存", formatNumber(row.locked)], ["可用库存", formatNumber(availableQuantity(row))], ["库存金额", formatCurrency(row.onHand * row.unitCost)], ["最近变动", formatDateTimeSeconds(row.last)],
  ];
  if (props.kind === "transfer") return [["调出公司", row.fromCompanyName||row.companyName], ["调入公司", row.toCompanyName||row.companyName], ["调拨单号", row.number || row.id], ["调出仓库", row.from], ["调入仓库", row.to], ["计划日期", formatDate(row.date)], ["负责人", row.owner], ["登记数量", describeQuantities(row.items||[])], ["实际发出", row.transferDispatched?describeQuantities(row.items||[]):'尚未发出'], ["实际接收", row.transferReceived?describeQuantities(row.items||[]):'尚未接收'], ["打印发起", `${row.printCount||0} 次 · ${row.lastPrintedAt ? formatDateTimeSeconds(row.lastPrintedAt) : '暂无记录'}`]];
  if (props.kind === "count") return [["公司", row.companyName], ["盘点任务号", row.number || row.id], ["盘点仓库", row.warehouse], ["盘点范围", row.scope], ["计划日期", formatDate(row.planDate)], ["负责人", row.owner], ["盘点差异", formatNumber(row.difference)]];
  return [["公司", row.companyName], ["单据号", row.number || row.id], ["业务类型", row.type], ["来源单据", row.source], [props.kind === "outbound" ? "去向" : "往来方", props.kind === "outbound" ? row.target : row.party], ["仓库", row.warehouse], ["库位", row.location], ["业务日期", formatDate(row.date)], ["负责人", row.owner]];
});
</script>

<template>
  <component :is="embedded ? 'div' : WarehouseDetailDrawer" :class="{ 'wm-embedded-detail-shell': embedded }" v-bind="detailContainerProps" @close="emit('close')">
    <header v-if="!embedded" class="wm-drawer-header">
      <span class="wm-drawer-icon"><Box v-if="kind === 'stock'" class="h-5 w-5" /><FileText v-else class="h-5 w-5" /></span>
      <div><h2 id="warehouse-record-title">{{ title }}</h2><p>{{ record?.number || record?.code }} · {{ record?.name || record?.type || record?.warehouse }}</p></div>
      <WarehouseStatusBadge v-if="record?.status" :status="record.status" />
      <WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'" label="关闭详情"><button type="button" class="wm-icon-button" aria-label="关闭详情" :disabled="busy" @click="emit('close')"><X class="h-4 w-4" /></button></WarehouseDisabledHint>
    </header>
    <div v-if="record" class="wm-drawer-body">
      <section class="wm-drawer-section">
        <h3><MapPin class="h-4 w-4" />基本信息</h3>
        <dl class="wm-detail-grid"><div v-for="field in summaryFields" :key="field[0]"><dt>{{ field[0] }}</dt><dd>{{ field[1] || '-' }}</dd></div></dl>
        <p v-if="record.note" class="wm-detail-note">{{ record.note }}</p>
      </section>
      <section v-if="record.items?.length" class="wm-drawer-section">
        <h3><PackageCheck class="h-4 w-4" />物料明细</h3>
        <div class="wm-detail-lines"><div v-for="line in record.items" :key="line.id||`${line.code}-${line.batch}-${line.location}`"><strong>{{ line.code }} · {{ line.name }}</strong><span>{{ formatNumber(line.quantity) }} {{ line.unit }} · {{ line.batch || '未分批' }} · {{ line.location || line.fromLocationCode || record.location }}</span><span v-if="kind==='transfer'">库存单位成本：{{ line.sourceUnitCost ?? line.unitCost ?? '未提供' }}（继承调出批次）</span><span v-if="kind==='transfer'">调入：{{ line.toMaterialCode||line.code }} · {{ line.toMaterialName||line.name }} / {{ line.toLocationCode||line.toLocation||'—' }} / {{ line.toBatchNo||'接收时生成批次' }}</span></div></div>
      </section>
      <section v-if="kind==='transfer'&&record.workflowVersion>=2" class="wm-drawer-section"><h3>处理进度</h3><ol class="wm-movement-process-track"><li v-for="(step,index) in ['待审核','待备货','待发出','运输中','待接收确认','已完成']" :key="step" class="wm-movement-process-step" :class="index < ['待审核','待备货','待发出','运输中','待接收确认','已完成'].indexOf(record.status)?'is-done':step===record.status?'is-current':'is-pending'"><span>{{ index+1 }}</span><strong>{{ step }}</strong></li></ol></section>
      <FinanceSnapshotDetails v-if="kind==='transfer'" :record="record" kind="outbound" :displayed-header-keys="['printCount']" :displayed-line-keys="['unitCost']" />
      <section v-if="record.records?.length" class="wm-drawer-section">
        <h3><History class="h-4 w-4" />处理记录</h3>
        <ol class="wm-history-list"><li v-for="entry in record.records" :key="`${entry.time}-${entry.text}`"><strong>{{ entry.text }}</strong><span><WarehouseTime :value="entry.time" precision="second" /> · {{ entry.by }}</span></li></ol>
      </section>
    </div>
    <footer v-if="record" class="wm-drawer-footer">
      <WarehouseDisabledHint v-if="kind==='transfer'" :disabled="busy" reason="正在处理当前操作，请稍候"><button type="button" class="wm-secondary-button" :disabled="busy" @click="emit('print',record)">{{ state.meta.companyId==='all'?'预览调拨单':'打印调拨单' }}</button></WarehouseDisabledHint>
      <button v-if="kind === 'inbound' && ['草稿', '待上架'].includes(record.status)" type="button" class="wm-secondary-button" @click="emit('verify-arrival', record)">到货核验</button>
      <button v-if="kind === 'inbound' && record.status === '待上架'" type="button" class="wm-secondary-button" @click="emit('putaway', record)">作业分配</button>
      <WarehouseDisabledHint v-if="kind === 'stock'" :disabled="busy || state.meta.companyId==='all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button  :disabled="busy || state.meta.companyId==='all'" type="button" class="wm-secondary-button" @click="emit('print', record)">打印条码</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="kind === 'stock'" :disabled="busy || state.meta.companyId==='all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button  :disabled="busy || state.meta.companyId==='all'" type="button" class="wm-secondary-button" @click="emit('adjust', record)">库存调整</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="kind === 'stock'" :disabled="busy || state.meta.companyId==='all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button  :disabled="busy || state.meta.companyId==='all'" type="button" class="wm-secondary-button" @click="emit('lock', record)">{{ record.status === '已锁定' ? '解除锁定' : '锁定库存' }}</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-if="nextLabel" :disabled="Boolean(advanceReason)" :reason="advanceReason"><button type="button" class="wm-primary-button" :disabled="Boolean(advanceReason)" @click="emit('advance', { kind, id: record.id })">{{ nextLabel }}</button></WarehouseDisabledHint>
    </footer>
  </component>
</template>
