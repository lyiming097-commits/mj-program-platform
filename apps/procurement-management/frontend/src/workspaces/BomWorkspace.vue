<script setup>
import { taskResponsibilityReason } from "../domain/task-responsibility.js";
import { formatStockQuantity } from '../domain/stock-quantity.js';
import { createValidationGate } from '../validation/validation-gate.js';
import { serverFieldErrors } from '../domain/form-validation.js';
const validation = createValidationGate();
import { isDirectPurchase } from '../domain/direct-purchase.js';
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';
import { readOnlyReason } from '../domain/disabled-reasons.js';

import { useTableFilterDefinitions, useTableFilters } from "../composables/useTableFilterDefinitions.js";
import { rangeDefinitions } from "../domain/table-filter-definitions.js";
import { computed, ref, watch } from "vue";
import DataTable from "../components/procurement/DataTable.vue";
import ProcurementFilterControl from "../components/procurement/ProcurementFilterControl.vue";

import BomSourcePanel from "../components/procurement/BomSourcePanel.vue";
import BomGeneratedDocuments from "../components/procurement/BomGeneratedDocuments.vue";
import BusinessDialog from "../components/procurement/BusinessDialog.vue";
import "../styles/bom-workspace.css";
import {
  HANDLING,
  quantity,
} from "../domain/constants.js";
import { canPurchase } from "../domain/access.js";
import { downloadCsv } from "../domain/progress-table.js";
import { scopedTasks, materialRows, kitSummary } from "../domain/selectors.js";
import { activeFilterKeys, clearTableFilters, filterRows, uniqueFilterOptions } from "../domain/table-filters.js";
const props = defineProps({
  state: Object,
  taskId: String,
  query: String,
  writable: Boolean,
  suspended: Boolean,
  command: Function,
  loadBomPreviews: Function,
  requestLeave: Function,
});
const emit = defineEmits([
  "task-change",
  "query-change",
  "dirty-change",
  "preview-change",
  "open",
  "action",
]);

const task = computed(() =>
  scopedTasks(props.state).find((t) => t.id === props.taskId && !t.cancelled && !isDirectPurchase(t)),
);
const taskOptions = computed(() =>
  scopedTasks(props.state)
    .filter((t) => !t.cancelled && !isDirectPurchase(t))
    .map((t) => ({ value: t.id, label: `${t.id} · ${t.name}` })),
);
const fieldErrors=ref({});
const validationRules=()=>Object.entries(actions.value).map(([id,value])=>({key:`actions.${id}`,value,validate:v=>HANDLING.includes(v)?'':'请选择有效处理方式'}));
const actions = ref({}),
  product = ref(""),
  filters = useTableFilters({ source:"", productName:"", code:"", name:"", attribute:"", handling:"", kit:"" }),
  shortagesOnly = ref(false),
  previewOpen = ref(false),
  error = ref("");
const dirty = computed(() => Object.keys(actions.value).length > 0);
watch(dirty, (v) => emit("dirty-change", v));
watch(previewOpen, (v) => emit("preview-change", v), { flush: "sync" });
function discard() {
  validation.reset(); fieldErrors.value = {};
  actions.value = {};
  previewOpen.value = false;
  error.value = "";
  emit("dirty-change", false);
}
watch(
  () => props.taskId,
  () => {
    discard();
    product.value = "";
  },
);
watch(
  [() => props.taskId, () => props.state.context.account, () => props.state.server?.dataRevision, () => task.value?.server?.version],
  () => {
    if (props.state.server) void props.loadBomPreviews?.(props.taskId);
  },
  { immediate: true },
);
const all = computed(() => materialRows(props.state,task.value?.id||"").map(r=>({
  ...r, handling:actions.value[r.id]||r.handling,productName:r.sourceProductName||r.bomVersion||(r.bomPending?'BOM待确认':r.product.name),
  accountStock: props.state.context.account === 'all'
    ? quantity(Number(r.stockA || 0) + Number(r.stockB || 0))
    : quantity(props.state.server ? r.localAvailable : props.state.context.account === 'bn' ? r.stockB : r.stockA),
  taskNo:r.task.id,source:r.task.sourceType, suggestedQty:['内产','委外'].includes(r.attribute)?0:r.shortage,kit:r.kitStatus||kitSummary(props.state,r.task).label,
})));
const productOptions = computed(() => {
  const source = (task.value?.products || scopedTasks(props.state).filter(t=>!isDirectPurchase(t)).flatMap(t => t.products)).filter(p=>!isDirectPurchase(p));
  return [...new Map(source.map(product => [product.id, product])).values()];
});
const filterDefinitions = useTableFilterDefinitions(() => Object.fromEntries([
  ['source','select'],['productName','text'],['code','text'],['name','text'],['attribute','select'],['handling','select'],['kit','select'],
].map(([key,type]) => [key,{type,options:uniqueFilterOptions(all.value,key)}])), () => rangeDefinitions({numbers:["demand","available","shortage","suggestedQty"]}));
const rows = computed(() => filterRows(all.value.filter(
    (r) =>
      (!product.value || r.product.id === product.value) &&
      (!shortagesOnly.value || r.shortage > 0) &&
      (!props.query ||
        `${r.code}${r.name}${r.model}${r.productName}`.includes(props.query)),
  ),filters.value,filterDefinitions.value),
);
const metrics = computed(() => [
  { label: "BOM 物料行", value: all.value.length },
  { label: "缺料项", value: all.value.filter(r => r.shortage > 0).length, tone: "danger" },
  { label: "需采购合同", value: all.value.filter(r => r.suggestedQty > 0).length },
  { label: "内产 / 委外", value: `${all.value.filter(r => r.attribute === '内产').length} / ${all.value.filter(r => r.attribute === '委外').length}` },
]);
const groups = computed(() =>
  HANDLING.map((label) => ({
    label,
    rows: rows.value.filter((r) => r.handling === label),
  })).filter((g) => g.rows.length),
);
const editable = computed(
  () =>
    props.writable &&
    canPurchase(props.state) &&
    !taskResponsibilityReason(props.state) &&
    Boolean(task.value?.receivedAt) &&
    !bomBlocked.value,
);
const editDisabledReason = computed(() => !props.writable ? readOnlyReason(props.state)
  : taskResponsibilityReason(props.state) || (!canPurchase(props.state) ? '当前账号没有 BOM 拆料办理权限。'
  : !task.value?.receivedAt ? '请先接收待办理的产品，再进行 BOM 拆料。'
  : 'BOM 来源存在阻断问题，请先核对来源状态和数据质量提示。'));
const bomBlocked = computed(() => Boolean(
  props.state.server && task.value?.products.some((product) =>
    props.state.server.previewStates?.[product.id] !== "ready" ||
    props.state.server.previews?.[product.id]?.canConfirm !== true,
  ),
));
const bomSources = computed(() => (task.value?.products || []).map((product) => {
  const previewState = props.state.server?.previewStates?.[product.id] || "idle";
  const preview = previewState === "ready" ? props.state.server?.previews?.[product.id] || {} : {};
  const source = preview.source || {};
  return {
    id: product.id,
    productCode: source.kingdeeCode || product.code,
    productName: product.name,
    revision: previewState === "ready" ? source.revision || "无有效 BOM" : "当前 BOM 未读取",
    cacheStatus: source.cacheStatus || "unknown",
    previewState,
    statusLabel: previewState === "loading" ? "正在读取" : previewState === "error" ? "读取失败" : previewState === "blocked" ? "任务尚未接收" : previewState === "denied" ? "无拆料权限" : previewState === "ready" && source.cacheStatus === "stale" ? "过期缓存，仅供预览" : previewState === "ready" ? "实时读取" : "等待读取",
    error: props.state.server?.previewErrors?.[product.id] || "",
    blockingIssues: preview.blockingIssues || [],
  };
}));
function retryBomPreviews() {
  if (props.taskId) void props.loadBomPreviews?.(props.taskId);
}
function setHandling(row, value) {
  const original = materialRows(props.state, props.taskId).find(
    (r) => r.id === row.id,
  );
  const next = { ...actions.value };
  if (original.handling === value) delete next[row.id];
  else next[row.id] = value;
  actions.value = next;
}
function updateFilter({key,value}){filters.value={...filters.value,[key]:value};}
function clearFilters(){filters.value=clearTableFilters(filters.value);product.value='';shortagesOnly.value=false;}
function closePreview() {
  previewOpen.value = false;
}
const busy=ref(false);
async function generate() {
  if(busy.value||!validation.validate())return;fieldErrors.value={};busy.value=true;
  try {
    await props.command("splitBom", {
      taskId: task.value.id,expectedVersion:task.value.server?.version,
      actions: actions.value,
    });
    discard();
  } catch (e) {
    fieldErrors.value=serverFieldErrors(e);error.value = e.message;
  }finally{busy.value=false;}
}
const columns = [
  {key:"taskNo",label:"来源订单",width:200},{key:"source",label:"需求来源",width:150},
  {key:"productName",label:"产品/BOM来源",width:260},
  {key:"code",label:"物料编码",width:155},{key:"name",label:"物料名称",width:210},
  {key:"attribute",label:"属性",width:85},{key:"demand",label:"需求数量",width:110},
  {key:"available",label:"可用库存",width:120},
  {key:"shortage",label:"缺料",width:100},
  {key:"suggestedQty",label:"建议采购",width:110},{key:"handling",label:"处理方式",width:190},
  {key:"kit",label:"齐套状态",width:160},
];
const displayColumns = computed(() => (["code", "name", "productName", "attribute", "demand", "available", "shortage", "suggestedQty", "handling", "kit", "taskNo", "source"].map(key => columns.find(column => column.key === key))));
function exportRows(){downloadCsv(columns,rows.value,'BOM拆料');}
defineExpose({ discard,exportRows });
</script>
<template>
  <section v-form-validation="{gate:validation,errors:fieldErrors,rules:validationRules,reveal:()=>{previewOpen=false}}" class="pm-pane pm-bom-workspace" aria-label="BOM拆料工作台">
    <div class="pm-bom-overview">
      <div class="pm-toolbar pm-bom-task-picker">
        <ProcurementFilterControl type="search-select" v-validation-field="{ key: [].join('.'), value: taskId || '' }"
          :model-value="taskId || ''"
          :options="taskOptions"
          aria-label="选择拆料任务"
          placeholder="请选择采购任务"
          :menu-z-index="180"
          @update:model-value="emit('task-change', $event)"
        />
        <ProcurementDisabledHint :disabled="!task" reason="请先选择来源采购任务。"><button type="button" class="pm-button" :disabled="!task" @click="emit('open', task.id)">来源任务</button></ProcurementDisabledHint>
        <span v-if="(task && !task.receivedAt)" class="pm-muted">{{
          task && !task.receivedAt
            ? "请完成接单审批并接收任务后生成单据"
            : "需求数量 = 产品数量 × BOM 单位用量"
        }}</span>
      </div>
      <dl  class="pm-bom-metrics" aria-label="BOM 拆料统计">
        <div v-for="metric in metrics" :key="metric.label">
          <dt>{{ metric.label }}</dt>
          <dd :class="metric.tone && `pm-text-${metric.tone}`">{{ metric.value }}</dd>
        </div>
      </dl>
    </div>
    <p v-if="state.server && false" class="pm-inline-info">分流按末级物料执行，父级仅作汇总；采购、生产及委外先占用本账套可用库存，再安排缺口。多仓库存拆分需后续完善。</p>
    <BomSourcePanel
      v-if="state.server && task"
      :key="`${state.context.account}:${task.id}`"
      :sources="bomSources"
      
      @retry="retryBomPreviews"
    >
      <p>需求数量 = 产品数量 × BOM 单位用量。分流按末级物料执行，父级仅作汇总；采购、生产及委外先占用本账套可用库存，再安排缺口。多仓库存拆分需后续完善。</p>
    </BomSourcePanel>
    
    <div class="pm-toolbar pm-bom-filters">
      <ProcurementFilterControl
        inline
        type="search"
        :model-value="query"
        placeholder="搜索物料名称、编码、规格…"
        aria-label="搜索BOM物料"
        @update:model-value="emit('query-change', $event)"
      /><ProcurementFilterControl
        type="search-select"
        :model-value="product"
        :options="productOptions.map((p) => ({ value: p.id, label: p.name }))"
        placeholder="全部产品"
        aria-label="产品筛选"
        @update:model-value="product = $event"
      /><ProcurementFilterControl
        type="checkbox"
        :model-value="shortagesOnly"
        placeholder="只看缺料"
        aria-label="只看缺料"
        @update:model-value="shortagesOnly = $event"
      ><template #default>只看缺料</template></ProcurementFilterControl
      ><button v-if="activeFilterKeys(filters).length||shortagesOnly||product" type="button" class="pm-button" @click="clearFilters">清空表头筛选</button><button type="button" class="pm-button" @click="downloadCsv(columns,rows,'BOM清单')">导出BOM清单</button>
    </div>
    <div
      v-if="task && (state.server ? task.products.some(p=>state.server.previews[p.id]?.blockingIssues?.length) : task.products.some((p) => !state.boms[p.code]?.length))"
      class="pm-inline-warning"
    >
      产品档案 BOM 或采购物料映射存在阻断问题，请先维护产品档案 BOM 和本地物料主数据。
    </div>
    <div class="pm-table-panel">
      <DataTable
        :columns="displayColumns"
        :rows="rows"
        label="BOM拆料明细"
        :freeze="2"
        :empty-text="'当前无匹配 BOM 物料'"
        action-label="查看"
        filterable
        :filters="filters"
        :filter-definitions="filterDefinitions"
        :filtered-fields="activeFilterKeys(filters)"
        @filter="updateFilter"
        @open="requestLeave(()=>emit('task-change',$event.task.id))"
        ><template #cell="{ row, column, value }"
          ><div v-if="column.key==='taskNo'" class="pm-cell-stack"><button type="button" class="pm-cell-link" @click="requestLeave(()=>emit('task-change',row.task.id))">{{value}}</button><span>{{row.task.name}}</span></div>
          <div v-else-if="column.key==='source'" class="pm-cell-stack"><strong>{{value}}</strong><span>{{row.task.source?.number||row.task.id}}</span></div>
          <div v-else-if="column.key==='productName'" class="pm-cell-stack"><strong>{{row.sourceProductCode||'-'}}</strong><span>{{value}}</span></div>
          <ProcurementDisabledHint v-else-if="column.key==='handling'&&task" :disabled="!editable||busy||state.server&&row.isParent" :reason="(!editable) ? (editDisabledReason) : (busy) ? ('正在办理操作，请稍候再试。') : (state.server&&row.isParent) ? ('父级物料的处理方式由下级明细汇总，请修改叶子物料。') : ''"><select v-validation-field="{ key: ['actions',row.id].join('.'), value: row.handling, identity: row.id }"  :value="value" :aria-label="`${row.name}处理方式`" :disabled="!editable||busy||state.server&&row.isParent" @change="setHandling(row,$event.target.value)"><option v-for="option in HANDLING" :key="option">{{option}}</option></select></ProcurementDisabledHint>
          <span v-else-if="column.key==='handling'">{{({'制作委外合同':'生成委外任务'})[value]||value}}</span>
          <span v-else-if="column.key==='available'">{{formatStockQuantity(value)}}</span>
          <strong v-else-if="['demand','shortage','suggestedQty'].includes(column.key)" :class="{'pm-text-danger':column.key==='shortage'&&value>0}">{{column.key==='demand'||value?value+' '+row.unit:'-'}}</strong>
          <span v-else>{{value}}</span></template
        ></DataTable
      >
      
    </div>
    <BomGeneratedDocuments
      v-if="task?.documents.length"
      :key="`${state.context.account}:${task.id}`"
      :documents="task.documents"
      :task-id="task.id"
      
      :editable="editable"
      :disabled-reason="editDisabledReason"
      :busy="busy"
      @action="(kind, payload) => emit('action', kind, payload)"
    />
    <footer  class="pm-bom-footer">
      <div class="pm-bom-footer-summary">
        <span>共 {{ rows.length }} 项 · <span v-if="dirty" class="pm-text-danger">分流方式尚未保存</span><span v-else>处理方式已同步</span></span>
        <span class="pm-muted">本账套库存 {{ state.context.account === 'all' ? '按两账套汇总' : '按当前账套' }}，缺料按合并可用库存计算</span>
      </div>
      <ProcurementDisabledHint v-if="dirty" :disabled="busy" reason="正在办理操作，请稍候再试。"><button type="button" class="pm-link" :disabled="busy" @click="requestLeave(discard)">还原处理方式</button></ProcurementDisabledHint>
      <ProcurementDisabledHint :disabled="!editable || !all.length || busy" :reason="(!editable) ? (editDisabledReason) : (!all.length) ? ('暂无可分流的 BOM 物料，请先读取并核对有效 BOM。') : (busy) ? ('正在办理操作，请稍候再试。') : ''"><button type="button" class="pm-button pm-primary" :disabled="!editable || !all.length || busy" @click="previewOpen = true">分流预览与生成单据</button></ProcurementDisabledHint>
    </footer>
    <BusinessDialog
      :open="previewOpen"
      title="BOM 分流预览"
      :subtitle="task?.id"
      :suspended="suspended"
      wide
      :busy="busy"
      @close="!busy&&closePreview()"
      ><div class="pm-dialog-body">
        <p class="pm-local-note">
          确认生成采购、生产及委外草稿。已完成的产品分流会独立保存；后续失败时保留已完成结果。
        </p>
        <section v-for="g in groups" :key="g.label" class="pm-info-section">
          <div class="pm-section-heading">
            <h3>{{ g.label }}</h3>
            <span>{{ g.rows.length }} 项</span>
          </div>
          <p class="pm-muted">
            {{
              g.rows
                .map(
                  (r) =>
                    `${r.name} × ${quantity(r.shortage || r.demand)}${r.unit}`,
                )
                .join("；")
            }}
          </p>
        </section>
        <p v-if="error" class="pm-form-error" role="alert">{{ error }}</p>
      </div>
      <footer class="pm-dialog-footer">
        <button type="button" class="pm-button" @click="closePreview">
          返回调整</button
        ><ProcurementDisabledHint :disabled="!editable||busy" :reason="(!editable) ? (editDisabledReason) : (busy) ? ('正在办理操作，请稍候再试。') : ''"><button
          type="button"
          class="pm-button pm-primary"
          :disabled="!editable||busy"
          @click="generate"
        >
          确认生成草稿
        </button></ProcurementDisabledHint>
      </footer></BusinessDialog
    >
  </section>
</template>
