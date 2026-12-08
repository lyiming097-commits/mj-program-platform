<script setup>
import { formatDecimal } from '../domain/stock-quantity.js';
import { useWorkbenchList } from '../composables/useWorkbenchList.js';
import WorkbenchPagination from '../components/procurement/WorkbenchPagination.vue';
import WorkbenchReadState from '../components/procurement/WorkbenchReadState.vue';
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';

import TaskListLayout from "../components/procurement/TaskListLayout.vue";
import { useTableFilterDefinitions } from "../composables/useTableFilterDefinitions.js";
import { progressFilterDefinitions } from "../domain/table-filter-definitions.js";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Columns3, Filter, Group, ArrowDownUp, Plus, Settings2 } from "@lucide/vue";
import DataTable from "../components/procurement/DataTable.vue";

import ProgressColumnMenu from "../components/procurement/ProgressColumnMenu.vue";
import StatusBadge from "../components/procurement/StatusBadge.vue";

import {
  groupedRows,
  validTableConfig, tableFields,
} from "../domain/progress-table.js";
import { activeFilterKeys } from "../domain/table-filters.js";
const props = defineProps({ state: Object, query: String, enabled: Boolean, detailOpen: Boolean, detailWidth: Number, urlSearch:String });
const emit = defineEmits(["configure", "table-change", "open", "query-change", "detail-width-change","list-change"]);

const selected = ref([]);
const columnMenu = ref("");
const columnAnchor = ref(null);
const fieldDefinitions = computed(() => tableFields(config.value));
const viewMenuOpen = ref(false);
const config = computed(() => {
 const value=validTableConfig(props.state.table),id=new URLSearchParams(props.urlSearch).get('viewId');
 return id&&value.views.some(view=>view.id===id)?{...value,active:id}:value;
});
const active = computed(() =>
  config.value.views.find((v) => v.id === config.value.active),
);
const list=useWorkbenchList({state:computed(()=>props.state), mode:'progress', search:()=>props.urlSearch, query:()=>props.query, table:config, viewId:()=>active.value.id, onPage:(patch,replace)=>emit('list-change',patch,replace)});
const {rows,result,loading,error}=list;
const groups=computed(()=>groupedRows(rows.value,active.value.groups,fieldDefinitions.value).map(group=>{
 const meta=result.value?.groupMeta?.[group.key];
 return meta?{...group,count:meta.count,completion:Math.round(meta.completed/meta.count*100)}:group;
}));
const viewSections = computed(() => {
  const sectionOf = (view) => {
    if (view.section) return view.section;
    if (view.id.startsWith("person-")) return "人员视图";
    if (["schedule", "sheet", "wood", "electronic", "assembly", "feeding"].includes(view.id)) return "车间视图";
    return "订单视图";
  };
  return ["订单视图", "人员视图", "车间视图"].map((section) => ({
    section,
    views: config.value.views.filter((view) => sectionOf(view) === section),
  }));
});
const metrics=computed(()=>[['total','产品记录'],['pending','待完成'],['completed','生产完成'],['overdue','已逾期']].map(([id,label])=>({id,label,value:result.value?.summary?.[id]??'—'})));
const columns = computed(() =>
  active.value.columns.map((key) => {
    const field = fieldDefinitions.value.find((f) => f.key === key);
    return { ...field, width: active.value.widths[key] || field.width };
  }),
);
const filterDefinitions=useTableFilterDefinitions(()=>Object.fromEntries(columns.value.map(column=>[column.key,{type:'multi',multiple:true,options:[],fetchOptions:list.options(column.key),fetchKey:list.fetchKey.value}])),()=>Object.fromEntries(Object.entries(progressFilterDefinitions(fieldDefinitions.value,[])).map(([key,value])=>[key,{...value,fetchOptions:list.options(key),fetchKey:list.fetchKey.value}])));
const inlineFilters = computed(() => (active.value.columnFilters || {}));
const columnConditions = computed(() => (activeFilterKeys(inlineFilters.value).map(key => {
  const value = inlineFilters.value[key];
  const summary = Array.isArray(value) ? value.join("、") : value && typeof value === "object"
    ? `${value.from ?? value.min ?? ""} 至 ${value.to ?? value.max ?? ""}` : String(value);
  return { key, label: fieldDefinitions.value.find(field => field.key === key)?.label || key, summary };
})));
watch(() => [active.value.id, active.value.rules, (active.value.columnFilters)], () => { selected.value = []; }, { deep: true });
watch([rows,loading],()=>{selected.value=[];});
function change(id) {
  emit("list-change", {page:1,viewId:id});
  emit("table-change", { ...config.value, active: id });
  selected.value = [];
  viewMenuOpen.value = false;
}
function clearConditions() {
  selected.value = [];
  if (props.query) emit("query-change", "");
  updateActive({ ...active.value, rules: [], ...(({ columnFilters: {} })) });
}
function resize(key, width) {
  const view = {
    ...active.value,
    widths: { ...active.value.widths, [key]: width },
  };
  emit("table-change", {
    ...config.value,
    views: config.value.views.map((v) => (v.id === view.id ? view : v)),
  });
}
function updateActive(view) {
  emit("table-change", {
    ...config.value,
    views: config.value.views.map((item) => (item.id === view.id ? view : item)),
  });
}
function openColumnMenu(column, anchor) { columnMenu.value=column.key; columnAnchor.value=anchor; }
function columnFilter(values) {
 const rules=active.value.rules.filter(r=>r.field!==columnMenu.value);
 if(values!==null)rules.push({field:columnMenu.value,op:'in',value:values});
 updateActive({...active.value,rules});
}
function inlineFilter({ key, value }) {
  {
    updateActive({ ...active.value, columnFilters: { ...active.value.columnFilters, [key]: value } });
    selected.value = [];
    return;
  }
  const rules = active.value.rules.filter((rule) => rule.field !== key);
  if (Array.isArray(value) && value.length) rules.push({ field: key, op: "in", value });
  updateActive({ ...active.value, rules });
  selected.value = [];
}
function columnAction(action) {
 const key=columnMenu.value,view=active.value;
 if(!key)return;
 if(action==='edit')emit('configure','editField',{...view,editingField:key});
 else if(action==='asc'||action==='desc')updateActive({...view,sorts:[{field:key,direction:action},...view.sorts.filter(s=>s.field!==key)]});
 else if(action==='group')updateActive({...view,groups:[...new Set([...view.groups,key])]});
 else if(action==='hide'&&view.columns.length>1)updateActive({...view,columns:view.columns.filter(k=>k!==key),freeze:Math.min(view.freeze,view.columns.length-1)});
 else if(action==='freeze')updateActive({...view,freeze:view.columns.indexOf(key)+1});
 else if(action==='unfreeze')updateActive({...view,freeze:0});
}
function closeMenus(event) {
  if (!event.target.closest(".pm-view-picker") && !event.target.closest(".pm-column-menu-panel")) {
    viewMenuOpen.value = false;

  }
}
onMounted(() => document.addEventListener("pointerdown", closeMenus));
onBeforeUnmount(() => document.removeEventListener("pointerdown", closeMenus));
defineExpose({exportRows});
function exportRows() {return list.exportRows(columns.value,active.value.label);}
</script>
<template>
  <TaskListLayout
    
    :detail-open="detailOpen"
    :detail-width="detailWidth"
    class="pm-progress-workspace"
    aria-label="采购进度视图"
    @detail-width-change="emit('detail-width-change', $event)"
  >
    <template #header>
    <div class="pm-collab-summary"><strong>订单协同表</strong><StatusBadge value="只读进度"/><small>状态随流程同步 · 视图设置自动保存</small><span v-for="metric in metrics" :key="metric.id">{{ metric.label }} <strong>{{ metric.value }}</strong></span></div>
    <ProgressColumnMenu v-if="columnMenu" :field="fieldDefinitions.find(f=>f.key===columnMenu)" :anchor="columnAnchor" :rows="rows" :fetch-options="list.options(columnMenu)" :fetch-key="list.fetchKey.value" :view="active" @close="columnMenu=''" @action="columnAction" @filter="columnFilter"/>
    </template>
    <template #table-header>
      <div class="pm-view-strip" aria-label="预设进度视图">
        <div class="pm-view-picker">
          <button type="button" class="pm-button pm-small" :aria-expanded="viewMenuOpen" @click.stop="viewMenuOpen = !viewMenuOpen">
            全部视图 <small>{{ config.views.length }}</small><span aria-hidden="true">⌄</span>
          </button>
          <div v-if="viewMenuOpen" class="pm-view-menu-panel" role="menu" aria-label="全部视图">
            <div v-for="section in viewSections" :key="section.section" class="pm-view-menu-section">
              <strong>{{ section.section }}</strong>
              <button v-for="view in section.views" :key="view.id" type="button" role="menuitem" :class="{ active: view.id === config.active }" @click="change(view.id)">
                <span>{{ view.label }}</span><small>{{ result?.viewCounts?.[view.id] ?? '—' }}</small>
              </button>
            </div>
          </div>
        </div>
        <div class="pm-view-tabs-scroll">
          <button
            v-for="view in config.views"
            :key="view.id"
            type="button"
            :class="{ active: view.id === config.active }"
            :aria-pressed="view.id === config.active"
            @click="change(view.id)"
          >
            {{ view.label }}<small>{{ result?.viewCounts?.[view.id] ?? '—' }}</small>
          </button>
        </div><ProcurementDisabledHint :disabled="!enabled" reason="进度视图配置尚未加载或正在保存，请稍候再操作。"><button
          type="button"
          class="pm-icon-button"
          aria-label="新增视图"
          :disabled="!enabled"
          @click="emit('configure', 'new', active)"
        >
          <Plus :size="16" /></button
        ></ProcurementDisabledHint><ProcurementDisabledHint :disabled="!enabled" reason="进度视图配置尚未加载或正在保存，请稍候再操作。"><button
          type="button"
          class="pm-icon-button"
          aria-label="管理当前视图"
          :disabled="!enabled"
          @click="emit('configure', 'manage', active)"
        >
          <Settings2 :size="16" />
        </button></ProcurementDisabledHint>
      </div>
      <div class="pm-toolbar pm-grid-toolbar">
        <div class="pm-toolbar-group pm-table-config">
        <ProcurementDisabledHint :disabled="!enabled" reason="进度视图配置尚未加载或正在保存，请稍候再操作。"><button
          type="button"
          class="pm-button pm-small"
          :disabled="!enabled"
          @click="emit('configure', 'fields', active)"
        >
          <Columns3 :size="15" />字段管理
          <small
            >{{ fieldDefinitions.length - columns.length }} 隐藏</small
          ></button
        ></ProcurementDisabledHint><ProcurementDisabledHint :disabled="!enabled" reason="进度视图配置尚未加载或正在保存，请稍候再操作。"><button
          type="button"
          class="pm-button pm-small"
          :class="{ 'pm-filter-active': active.rules.length }"
          :disabled="!enabled"
          @click="emit('configure', 'filters', active)"
        >
          <Filter :size="15" />筛选<small v-if="active.rules.length">{{
            active.rules.length
          }}</small></button
        ></ProcurementDisabledHint><ProcurementDisabledHint :disabled="!enabled" reason="进度视图配置尚未加载或正在保存，请稍候再操作。"><button
          type="button"
          class="pm-button pm-small"
          :disabled="!enabled"
          @click="emit('configure', 'groups', active)"
        >
          <Group :size="15" />{{
            active.groups.length ? `${active.groups.length} 项分组` : "分组"
          }}</button
        ></ProcurementDisabledHint><ProcurementDisabledHint :disabled="!enabled" reason="进度视图配置尚未加载或正在保存，请稍候再操作。"><button
          type="button"
          class="pm-button pm-small"
          :disabled="!enabled"
          @click="emit('configure', 'sorts', active)"
        >
          <ArrowDownUp :size="15" />{{ active.sorts.length }} 项排序</button></ProcurementDisabledHint>
        </div>

      </div>
      <div v-if="active.rules.length || columnConditions.length || query" class="pm-filter-summary">
        <span>当前显示 {{ result?.total ?? '—' }} / {{ result?.summary?.total ?? '—' }} 条</span>
        <span v-if="query" class="pm-filter-chip">搜索：{{ query }}</span>
        <span v-for="(rule, index) in active.rules" :key="index" class="pm-filter-chip">{{ fieldDefinitions.find((field) => field.key === rule.field)?.label || rule.field }} {{ rule.op }} {{ rule.value }}</span>
        <span v-for="condition in columnConditions" :key="condition.key" class="pm-filter-chip">{{ condition.label }}：{{ condition.summary }}</span>
        <button type="button" class="pm-link" @click="clearConditions">清空条件</button>
      </div>
    </template>
    <template #default>
      <WorkbenchReadState :error="error" @retry="list.refresh"/>
      <DataTable v-if="!error" :loading="loading"
        v-model:selected="selected"
        :columns="columns"
        :rows="rows"
        :groups="groups"
        label="采购进度表"
        selectable
        resizable
        :filtered-fields="[...active.rules.map(r=>r.field), ...activeFilterKeys(inlineFilters)]"
        filterable
        :filters="inlineFilters"
        :filter-definitions="filterDefinitions"
        header-menu
        :freeze="active.freeze"
        action-label="展开记录"
        @open="emit('open', $event.taskId, `record:${$event.productId}`)"
        @resize="resize"
        @header-menu="openColumnMenu"
        @filter="inlineFilter"
      >
        <template #cell="{ row, column, value }"
          ><button
            v-if="['docNo', 'product'].includes(column.key)"
            type="button"
            class="pm-cell-link"
            :aria-label="String(value || '')"
            @click="emit('open', row.taskId, `record:${row.productId}`)"
          >
            {{ value }}<small  class="pm-demand-line-type">{{column.key==='docNo'?row.demandType:row.executionLabel}}</small></button
          ><StatusBadge
            v-else-if="
              ['production', 'warning', 'drawing', 'custom'].includes(
                column.key,
              )
            "
            :value="String(value || '')"
          /><span v-else>{{ column.key === "quantity" ? formatDecimal(value) : value ?? "—" }}</span></template
        >
      </DataTable>
      <WorkbenchPagination  :result="result" :loading="loading" :details="`${columns.length} 个字段${selected.length ? ` · 已选择 ${selected.length} 条` : ''}`" @change="emit('list-change',$event)"/>
      
    </template>
    <template #detail><slot name="detail" /></template>
  </TaskListLayout>
</template>

<style scoped>
.pm-demand-line-type { display: block; color: var(--mj-text-muted); font-weight: 400; }
</style>
