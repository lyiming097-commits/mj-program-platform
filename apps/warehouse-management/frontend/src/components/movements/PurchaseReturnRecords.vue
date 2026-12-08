<script setup>
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import ProcurementSyncStatus from '@/components/common/ProcurementSyncStatus.vue';
import WarehouseLoadingState from "@/components/common/WarehouseLoadingState.vue";
import { provideSearchSelectScope } from '@/composables/useSearchSelectScope.js';
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import {
  computed,
  reactive,
  ref,
  watch,
  useId,
} from "vue";
import WarehouseTableScroll from "@/components/common/WarehouseTableScroll.vue";
import WarehouseTableFilter from "@/components/common/WarehouseTableFilter.vue";
import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import { useWarehouseStore } from "@/data/warehouseStore.js";
import {
  selectPurchaseReturns,
  purchaseReturnExport,
  returnStockStatus,
} from "@/data/purchaseReturnSelectors.js";
import { movementSources } from "@/data/movementSources.js";
import { describeQuantities, formatQuantity } from "@/utils/quantities.js";
import { downloadCsv } from "@/utils/warehouseFiles.js";
import { previewWarehouseDocument } from "@/utils/warehouseDocuments.js";
import { usePagedWarehouseList } from '@/composables/usePagedWarehouseList.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseDatePicker from "@/components/common/WarehouseDatePicker.vue";
import { PlatformSelect } from "@platform-ui";
import {purchaseReturnTypes,purchaseReturnStatuses} from '@/data/listFilterOptions.js';
import { useWarehouseToast } from '@/composables/useWarehouseToast.js';
import { useWarehouseConfirm } from '@/composables/useWarehouseConfirm.js';
const props = defineProps({
  purchaseOrderId: { type: String, default: "" },
  filters: { type: Object, default: null },
  initialId: { type: String, default: "" },
  detailOnly: Boolean,
  suspended: Boolean,
  embedded: Boolean,
});
const emit = defineEmits([
  "saved",
  "busy-change",
  "dirty-change",
  "open-change",
  "open-record",
  "open-source",
  "close",
]);
const { state, actions, queries } = useWarehouseStore();
const feedback = useWarehouseToast();
const confirmation = useWarehouseConfirm();
const empty = () => ({
  id: "",
  party: "",
  material: "",
  returnType: "",
  status: "",
  dateStart: "",
  dateEnd: "",
});
const localFilters = reactive(empty());
const filters = computed(() => props.filters || localFilters);
provideSearchSelectScope(()=>[state.meta.companyId,props.purchaseOrderId,filters.value]);
const suggest = (field, params) => queries.suggestions('operations/purchase-returns', { ...params, purchaseOrderId:props.purchaseOrderId, candidateField: field, filters: JSON.stringify(filters.value) });
const error = ref(""),
  sort = ref("date-desc");
const selected = ref(props.initialId),
  busy = ref(false);
const invalidDateRange = computed(() =>
  Boolean(
    filters.value.dateStart &&
    filters.value.dateEnd &&
    filters.value.dateStart > filters.value.dateEnd,
  ),
);
const list=usePagedWarehouseList(()=>`purchase-returns:${props.purchaseOrderId || 'list'}`,'operations/purchase-returns',
  ()=>({purchaseOrderId:props.purchaseOrderId,filters:JSON.stringify(filters.value),sort:sort.value}),{enabled:()=>!props.detailOnly && !invalidDateRange.value});
const rows = computed(()=>invalidDateRange.value?[]:list.rows.value);
watch(selected,async id=>{if(id)try{await queries.ensureRecord('purchaseReturn',id);}catch(reason){error.value=reason.message;}},{immediate:true});
const record = computed(() =>
  state.purchaseReturns.find((row) => row.id === selected.value),
);
const readOnly = computed(() => state.meta.companyId === "all");
watch(
  () => Boolean(selected.value),
  (value) => emit("open-change", value),
  { immediate: true },
);
watch(busy, (value) => emit("busy-change", value), { flush: "sync" });
function closeDetail() {
  if (busy.value) { feedback.info("正在处理采购退货，请稍后再关闭"); return; }
  emit("close");
}
function reset() {
  for (const key of Object.keys(filters.value)) delete filters.value[key];
  Object.assign(filters.value, empty());
  error.value = "";
}
async function advance() {
  if (busy.value) { feedback.info("正在处理采购退货，请稍后再试"); return; }
  if (readOnly.value) { feedback.warning("全部公司仅供查看，请先选择具体公司再办理退货"); return; }
  if (!record.value) { feedback.warning("采购退货记录已不存在或已刷新，请重新打开"); return; }
  if (!(await confirmation.request({ title: "确认推进采购退货吗？", message: "确认后将推进当前采购退货处理阶段，并按服务端规则处理库存和来源额度。", tone: "danger", confirmText: "确认推进", summary: [{ label: "退货单", value: record.value.number || record.value.id }, { label: "状态", value: record.value.status || "未提供" }] }))) return;
  busy.value = true;
  try {
    const result = await actions.advancePurchaseReturn(record.value.id);
    error.value = result.ok && !result.refreshRequired ? "" : result.message;
    emit("saved", result);
  } finally {
    busy.value = false;
    confirmation.release();
  }
}
async function exportRows() {
  if (list.exporting.value) { feedback.info("正在导出采购退货记录，请稍后再试"); return; }
  if (invalidDateRange.value) return;
  try {
  const data = purchaseReturnExport(await list.exportRows());
  downloadCsv(
    `采购退货_${state.meta.businessDate}.csv`,
    data.headers,
    data.rows,
  );
  feedback.success("采购退货记录已导出");
  } catch(reason){error.value=reason.message;feedback.error(reason.message || "采购退货记录导出失败");}
}
function print() {
  if (busy.value) { feedback.info("正在处理采购退货，请稍后再打印"); return; }
  if (readOnly.value) { feedback.warning("全部公司仅供查看，请先选择具体公司再打印"); return; }
  const row = record.value;
  if (!row) { feedback.warning("采购退货记录已不存在或已刷新，请重新打开"); return; }
  if (
    !previewWarehouseDocument(
      row,
      "purchaseReturn",
      (key) =>
        actions.recordDocumentPrint("purchaseReturn", row.id, key, row.version),
      {
        beforeRegister: () => confirmation.request({ title: "确认发起退货单打印吗？", message: "确认后将登记一次退货单打印发起，并打开系统打印。", confirmText: "确认打印", summary: [{ label: "退货单", value: row.number || row.id }] }),
        onConfirmationDone: () => confirmation.release(),
        onBusy: (value) => (busy.value = value),
        onResult: (result) => emit("saved", result),
      },
    )
  )
    error.value = "浏览器阻止了打印窗口，请允许弹出窗口";
    feedback.error(error.value);
}
async function openLinked(kind, id) {
  if (busy.value || props.suspended) { feedback.info("正在处理当前退货记录，请稍后再打开关联记录"); return; }
  emit("open-record", { kind, record: { id } }, document.activeElement);
}
async function openPurchase(id) {
  if (busy.value || props.suspended) { feedback.info("正在处理当前退货记录，请稍后再打开采购单"); return; }
  const target = document.activeElement;
  try{await queries.ensureRecord('purchase',id);}catch(reason){error.value=reason.message;feedback.error(reason.message || "采购单加载失败");return;}
  const source = movementSources(state, "inbound", "purchase").find(
    (row) => row.id === id,
  );
  if (!source) { error.value = "采购来源不存在或不在当前范围"; feedback.warning(error.value); }
  else emit("open-source", { kind: "inbound", source }, target);
}
function openReturn(row) {
  emit("open-record", { kind: "purchaseReturn", record: row });
}
defineExpose({
  exportRows,
  discardPendingChanges: () => {
    if (props.embedded) selected.value = "";
    emit("dirty-change", false);
  },
});
</script>
<template>
  <template v-if="!detailOnly">
    <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
    <p v-if="invalidDateRange" class="wm-form-error" role="alert">
      开始日期不能晚于结束日期
    </p>
    <div class="wm-source-toolbar">
      <span
        >采购退货记录（{{ list.result.value.pagination.total }}）·
        {{ (list.result.value.summary.byUnit || []).map(row => `${row.quantity} ${row.unit || '单位缺失'}`).join(' / ') || '0' }}</span>
      <div class="wm-source-toolbar-group">
        <label
          >排序
          <PlatformSelect
            v-model="sort"
            size="filter"
            aria-label="退货排序"
            :options="[
              { value: 'date-desc', label: '日期降序' },
              { value: 'date-asc', label: '日期升序' },
              { value: 'number-asc', label: '单号升序' },
              { value: 'number-desc', label: '单号降序' },
            ]"
          /></label>
        <button type="button" class="wm-secondary-button" @click="reset">
          清空筛选
        </button>
        <WarehouseDisabledHint  :disabled="list.exporting.value || invalidDateRange" :reason="(list.exporting.value ? ('正在导出，请等待本次下载完成') : ('开始日期不能晚于结束日期，请调整查询条件'))"><button type="button" class="wm-secondary-button" :aria-busy="list.exporting.value" :disabled="list.exporting.value || invalidDateRange" @click="exportRows">
          <WarehouseLoadingState v-if="list.exporting.value" variant="button" label="正在导出…" /><template v-else>导出退货记录</template>
        </button></WarehouseDisabledHint>
      </div>
    </div>
    <WarehouseTableScroll label="采购退货记录" min-width="2100px"
      ><table v-disabled-region="{ disabled: list.result.value.loading, reason: '正在加载列表，请稍候' }" class="wm-data-table wm-product-style-table">
        <thead>
          <tr>
            <th>退货单号 / 公司 / 日期</th>
            <th>采购 / 收货 / 出库</th>
            <th>供应商</th>
            <th>退货类型 / 状态</th>
            <th>库存处理</th>
            <th>操作</th>
            <th>物料代码</th>
            <th>物料名称</th>
            <th>规格</th>
            <th>单位</th>
            <th>数量</th>
            <th>仓库</th>
            <th>库位</th>
            <th>批次</th>
            <th>原因</th>
          </tr>
          <tr class="wm-table-filter-row">
            <th>
              <WarehouseTableFilter
                v-model="filters.id"
                free-value
                aria-label="筛选退货单号"
                placeholder="关键词"
                :fetch-options="params => suggest('id', params)"
              /><div class="wm-table-date-range"><WarehouseDatePicker
                v-model="filters.dateStart"
                control-height="28px"
                placeholder="开始日期"
                aria-label="退货日期起"
              /><WarehouseDatePicker
                v-model="filters.dateEnd"
                control-height="28px"
                placeholder="结束日期"
                aria-label="退货日期止"
              /></div>
            </th>
            <th></th>
            <th><WarehouseTableFilter
                v-model="filters.party"
                free-value
                aria-label="筛选供应商"
                placeholder="关键词"
                :fetch-options="params => suggest('party', params)"
              /></th>
            <th><div class="wm-table-filter-stack"><WarehouseTableFilter
                v-model="filters.returnType"
                aria-label="筛选退货类型"
                placeholder="全部类型"
                :options="[
                  ...new Set([...purchaseReturnTypes,...state.purchaseReturns.map(row=>row.returnType).filter(Boolean)]),
                ]"
              /><WarehouseTableFilter
                v-model="filters.status"
                aria-label="筛选退货状态"
                placeholder="全部状态"
                :options="[
                  ...new Set([...purchaseReturnStatuses,...state.purchaseReturns.map(row=>row.status).filter(Boolean)]),
                ]"
              /></div></th>
            <th></th>
            <th></th>
            <th></th>
            <th><WarehouseTableFilter
                v-model="filters.material"
                free-value
                aria-label="筛选物料、规格或批次"
                placeholder="物料 / 规格 / 批次"
                :fetch-options="params => suggest('material', params)"
              /></th>
            <th></th>
            <th></th>
            <th></th>
            <th></th>
            <th></th>
            <th></th>
            <th></th>
            <th></th>
          </tr>
        </thead>
        <tbody v-for="row in rows" :key="row.id" :inert="list.result.value.loading ? true : undefined" :aria-busy="list.result.value.loading">
          <tr v-for="(line, index) in row.items" :key="line.id"
            v-record-row="{ open: () => openReturn(row), disabled: busy, keyboard: index === 0 , reason: '正在处理当前操作，请稍候' }">
            <template v-if="index === 0"
              ><td :rowspan="row.items.length">
                <strong>{{ row.number }}</strong
                ><small>{{ row.companyName }} · <WarehouseTime :value="row.date" precision="date" /></small>
              </td>
              <td :rowspan="row.items.length">
                <div class="wm-movement-field-stack">
                  <button
                    type="button"
                    class="wm-link-button"
                    @click="openPurchase(row.purchaseOrderId)"
                  >
                    {{ row.purchaseOrderNo }}</button
                  ><button
                    type="button"
                    class="wm-link-button"
                    @click="openLinked('inbound', row.inboundId)"
                  >
                    {{ row.inboundNo }}</button
                  ><button
                    v-if="row.outboundId"
                    type="button"
                    class="wm-link-button"
                    @click="openLinked('outbound', row.outboundId)"
                  >
                    {{ row.outboundNo }}
                  </button>
                </div>
              </td>
              <td :rowspan="row.items.length">{{ row.supplierName }}</td>
              <td :rowspan="row.items.length">
                {{ row.returnType
                }}<WarehouseStatusBadge :status="row.status" />
              </td>
              <td :rowspan="row.items.length">{{ returnStockStatus(row) }}</td>
              <td :rowspan="row.items.length">
                <button
                  type="button"
                  class="wm-link-button"
                  @click="openReturn(row)"
                >
                  查看
                </button>
              </td></template
            >
            <td>{{ line.code }}</td>
            <td>{{ line.name }}</td>
            <td>{{ line.spec }}</td>
            <td>{{ line.unit || "未标注单位" }}</td>
            <td>{{ formatQuantity(line.quantity) }}</td>
            <td>{{ line.warehouseName }}</td>
            <td>{{ line.location }}</td>
            <td>{{ line.batch }}</td>
            <td>{{ row.note }}</td>
          </tr>
        </tbody>
        <tbody v-if="!list.result.value.loading && !list.result.value.error && !rows.length">
          <tr>
            <td colspan="15" class="wm-table-empty">没有匹配的采购退货记录</td>
          </tr>
        </tbody>
      </table></WarehouseTableScroll
    >
    <WarehousePagination :request-key="list.result.value.ticket" :loaded="list.result.value.hasResult" v-model:page="list.page.value" v-model:page-size="list.pageSize.value" :total="list.result.value.pagination.total" :loading="list.result.value.loading" :error="list.result.value.error" :disabled="Boolean(selected)" :disabled-reason="'请先关闭退货详情再翻页'" @retry="list.reload()" />
  </template>
  <div
    v-if="embedded && record"
    class="wm-embedded-detail-shell"
    @close="closeDetail"
  >
    <div v-if="record" class="wm-drawer-body">
      <ProcurementSyncStatus :value="record.procurementIntegration" />
      <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
      <dl class="wm-detail-grid">
        <div>
          <dt>退货类型</dt>
          <dd>{{ record.returnType }}</dd>
        </div>
        <div>
          <dt>状态 / 库存处理</dt>
          <dd>{{ record.status }} / {{ returnStockStatus(record) }}</dd>
        </div>
        <div>
          <dt>实际已退回</dt>
          <dd>{{ record.status === "已退回" ? "是" : "否" }}</dd>
        </div>
        <div>
          <dt>仓库已下推采购</dt>
          <dd>{{ record.status === "待下推" ? "否" : "是" }}</dd>
        </div>
        <div>
          <dt>数量</dt>
          <dd>{{ describeQuantities(record.items) }}</dd>
        </div>
        <div>
          <dt>打印发起</dt>
          <dd>
            {{ record.printCount || 0 }} 次 ·
            <WarehouseTime :value="record.lastPrintedAt" precision="second" empty="暂无记录" />
          </dd>
        </div>
      </dl>
      <div class="wm-inline-filters">
        <button
          type="button"
          class="wm-link-button"
          @click="openPurchase(record.purchaseOrderId)"
        >
          {{ record.purchaseOrderNo }}</button
        ><button
          type="button"
          class="wm-link-button"
          @click="openLinked('inbound', record.inboundId)"
        >
          {{ record.inboundNo }}</button
        ><button
          v-if="record.outboundId"
          type="button"
          class="wm-link-button"
          @click="openLinked('outbound', record.outboundId)"
        >
          {{ record.outboundNo }}
        </button>
      </div>
      <p class="wm-detail-note">
        下推采购表示仓库已交付退货依据，不代表供应商已经收到货物，也不释放补货额度。
      </p>
      <div class="wm-detail-lines">
        <div v-for="line in record.items" :key="line.id">
          <strong>{{ line.code }} · {{ line.name }}</strong
          ><span
            >{{ line.spec }} · {{ formatQuantity(line.quantity) }}
            {{ line.unit || "未标注单位" }} · {{ line.warehouseName }} /
            {{ line.location }} · {{ line.batch }}</span
          >
        </div>
      </div>
      <section class="wm-drawer-section">
        <h3>处理记录</h3>
        <ol class="wm-history-list">
          <li v-for="event in record.records" :key="event.id">
            <strong>{{ event.text }}</strong
            ><span><WarehouseTime :value="event.time" precision="second" /> · {{ event.by }}</span>
          </li>
        </ol>
      </section>
    </div>
    <footer v-if="record" class="wm-drawer-footer">
      <WarehouseDisabledHint  :disabled="busy || readOnly" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button
        type="button"
        class="wm-secondary-button"
        :disabled="busy || readOnly"
        @click="print"
      >
        打印退货单</button
      ></WarehouseDisabledHint><WarehouseDisabledHint v-if="record.status !== '已退回'" :disabled="busy || readOnly" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button

        type="button"
        class="wm-primary-button"
        :disabled="busy || readOnly"
        @click="advance"
      >
        {{ record.status === "待下推" ? "下推采购" : "确认实际退回" }}</button
      ></WarehouseDisabledHint><WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button
        type="button"
        class="wm-secondary-button"
        :disabled="busy"
        @click="closeDetail"
      >
        关闭
      </button></WarehouseDisabledHint>
    </footer>
  </div>
</template>
