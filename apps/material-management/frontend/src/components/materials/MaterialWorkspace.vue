<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { Box, ChevronLeft, ChevronRight, Download, FileSpreadsheet, Plus, RefreshCw, Search, SlidersHorizontal, Trash2, X } from '@lucide/vue';
import { PlatformTableFilterMenu } from '@platform-ui';
import { apiGet } from '@/api';
import { categories, confirmation, display, processes, supplyTypes, tableKeys, tablePan as vTablePan } from '@/materials';
import MaterialDrawer from './MaterialDrawer.vue';
import ImportMaterialsDrawer from './ImportMaterialsDrawer.vue';
import { downloadFile } from '@/materials';

const props = defineProps({ canMaintain: Boolean, suspended: Boolean });
const emit = defineEmits(['dirty-change', 'busy-change', 'notify']);
const params = new URLSearchParams(location.search);
const views = ['materials', 'production', 'recycle'];
const view = ref(views.includes(params.get('view')) ? params.get('view') : 'materials');
const filters = reactive({ q: params.get('q') || '', materialCategory: params.get('category') || '', supplyType: params.get('supply') || '', workshopProcess: params.get('process') || '' });
const page = ref(Math.max(1, parseInt(params.get('page')) || 1)), pageSize = ref(20);
const rows = ref([]), total = ref(0), totalPages = ref(1), loading = ref(true), error = ref('');
const drawerOpen = ref(false), selected = ref(null), drawer = ref(null);
let sequence = 0, timer;
const shownRows = computed(() => rows.value);
const count = computed(() => total.value);
const importOpen=ref(false), importer=ref(null), exporting=ref(false);
const hasFilters = computed(() => Object.values(filters).some(Boolean));
const tabs = computed(() => [{id:'materials',label:'物料档案'}, {id:'production',label:'生产资料'}, {id:'recycle',label:'回收站'}]);
function remember() {
  const query = new URLSearchParams();
  if (view.value !== 'materials') query.set('view', view.value);
  for (const [field, key] of [['q','q'], ['materialCategory','category'], ['supplyType','supply'], ['workshopProcess','process']]) if (filters[field]) query.set(key, filters[field]);
  if (page.value > 1) query.set('page', String(page.value));
  history.replaceState(history.state, '', `${location.pathname}${query.size ? `?${query}` : ''}`);
}
async function load() {
  clearTimeout(timer); const ticket = ++sequence; remember(); error.value = '';
  loading.value = true;
  try {
    const data = await apiGet('/api/material-management/materials/', { ...filters, page: page.value, pageSize: pageSize.value, deleted: view.value === 'recycle' ? '1' : '0' });
    if (ticket !== sequence) return;
    rows.value = data.items || []; total.value = Number(data.total || 0); totalPages.value = Number(data.totalPages || 1); page.value = Number(data.page || 1); remember();
  } catch (reason) { if (ticket === sequence) { rows.value = []; total.value = 0; totalPages.value = 1; error.value = reason.message || '物料读取失败，请重试'; } }
  finally { if (ticket === sequence) loading.value = false; }
}
watch(filters, () => { page.value = 1; clearTimeout(timer); ++sequence; loading.value = true; timer = setTimeout(load, 280); });
function switchView(id) { view.value = id; page.value = 1; load(); }
function reset() { Object.keys(filters).forEach(key => filters[key] = ''); }
function open(row = null) { selected.value = row; drawerOpen.value = true; }
function changePage(value) { page.value = value; load(); }
function exportPage() {
  const headings = ['物料代码', '物料名称', '物料规格', '单位', '物料分类', '来源类型', '车间工艺'];
  const keys = ['materialCode', 'materialName', 'materialSpec', 'unit', 'materialCategory', 'supplyType', 'workshopProcess'];
  const cell = value => { const raw = Array.isArray(value) ? value.join('、') : String(value ?? ''); return `"${(/^[=+\-@\t\r]/.test(raw) ? "'" + raw : raw).replaceAll('"', '""')}"`; };
  const csv = '\uFEFF' + [headings, ...shownRows.value.map(row => keys.map(key => row[key]))].map(row => row.map(cell).join(',')).join('\r\n');
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a'); link.href = url; link.download = '物料档案-当前页.csv'; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function saved() { emit('notify', '物料已保存'); load(); }
async function exportExcel() { exporting.value=true;error.value='';try { const query=new URLSearchParams({...filters,deleted:view.value==='recycle'?'1':'0'});await downloadFile('/api/material-management/materials/export/?'+query,'物料档案.xlsx'); } catch(reason){error.value=reason.message;}finally{exporting.value=false;} }
function discard() { drawer.value?.discard(); importer.value?.discard(); }
defineExpose({ discard });
onMounted(load);
onBeforeUnmount(() => { ++sequence; clearTimeout(timer); emit('dirty-change', false); });
</script>

<template>
  <section class="mm-workspace" aria-labelledby="materials-heading">
    <h1 id="materials-heading" class="sr-only">物料档案</h1>
    <nav class="mm-tabbar" aria-label="物料视图"><button v-for="tab in tabs" :key="tab.id" class="mm-tab" :class="{active:view === tab.id}" :aria-current="view === tab.id ? 'page' : undefined" @click="switchView(tab.id)"><Trash2 v-if="tab.id === 'recycle'" :size="14" />{{ tab.label }}</button></nav>
    <div class="mm-workspace-body"><div class="mm-panel">
      <form class="mm-toolbar" role="search" aria-label="搜索和筛选物料" @submit.prevent="load">
        <div class="mm-search"><Search :size="16" aria-hidden="true" /><input v-model="filters.q" aria-label="搜索物料" placeholder="搜索物料代码、名称、规格或图号" /><button v-if="filters.q" type="button" aria-label="清除物料搜索" @click="filters.q = ''"><X :size="14" /></button></div>
        <div class="mm-filter"><PlatformTableFilterMenu v-model="filters.materialCategory" :options="categories" aria-label="物料分类筛选" placeholder="全部分类" /></div>
        <div class="mm-filter"><PlatformTableFilterMenu v-model="filters.supplyType" :options="supplyTypes" aria-label="来源类型筛选" placeholder="全部来源" /></div>
        <div class="mm-filter"><PlatformTableFilterMenu v-model="filters.workshopProcess" :options="processes" searchable aria-label="车间工艺筛选" placeholder="全部工艺" /></div>
        <button v-if="hasFilters" class="mm-text-button" type="button" @click="reset">重置筛选</button>
        <button class="mm-icon-button" type="submit" aria-label="刷新物料列表" :disabled="loading"><RefreshCw :size="16" :class="{'mm-spin':loading}" /></button>
        <div class="mm-toolbar-actions">
          <button type="button" class="mm-button" :disabled="loading || !shownRows.length" @click="exportPage"><Download :size="16" />导出当前页</button>
          <button type="button" class="mm-button" :disabled="exporting" @click="exportExcel">{{exporting?'导出中…':'导出 Excel'}}</button>
          <button type="button" class="mm-button" :disabled="!canMaintain" @click="importOpen=true">导入 Excel</button>
          <button type="button" class="mm-button is-primary" :disabled="!canMaintain" :title="canMaintain ? '新增物料' : '需要本系统维护权限'" @click="open()"><Plus :size="16" />新增物料</button>
        </div>
      </form>
      <div class="mm-list-meta"><span><SlidersHorizontal :size="14" />{{ view === 'recycle' ? '已删除物料' : '当前物料' }}<strong>{{ loading ? '…' : count.toLocaleString() }}</strong>条</span><span>{{view==='recycle'?'可在详情中恢复物料':'物料与 BOM 独立维护'}}</span></div>
      <div v-if="error" class="mm-state mm-error" role="alert"><FileSpreadsheet :size="30" /><strong>物料读取失败</strong><p>{{ error }}</p><button class="mm-button" @click="load">重新加载</button></div>
      <div v-else-if="loading" class="mm-state" role="status"><RefreshCw class="mm-spin" :size="24" /><p>正在读取物料…</p></div>
      <div v-else-if="!shownRows.length" class="mm-state" role="status"><Box :size="34" /><strong>{{ hasFilters ? '没有符合条件的物料' : view === 'recycle' ? '回收站为空' : '暂无物料' }}</strong><p>{{ hasFilters ? '调整关键词或筛选条件后重新查看。' : '点击“新增物料”或导入 Excel 建立档案。' }}</p><button v-if="hasFilters" class="mm-button" @click="reset">清除筛选</button></div>
      <div v-else class="mm-table-scroll" v-table-pan tabindex="0" role="region" aria-label="物料表格，可用左右方向键横向浏览" @keydown="tableKeys">
        <table class="mm-table" aria-label="物料档案列表"><thead><tr><th scope="col" class="mm-col-index">序号</th><th scope="col" class="mm-col-name">物料名称 / 规格</th><th scope="col">物料代码</th><th scope="col">单位</th><th scope="col">物料分类</th><th scope="col">来源类型</th>
          <template v-if="view === 'production'"><th scope="col">材料</th><th scope="col">净重</th><th scope="col">毛重</th><th scope="col">零件周期（天）</th><th scope="col">加工时间（小时）</th><th scope="col">计时工时 / 工价</th><th scope="col">计件工时 / 工价</th></template>
          <template v-else><th scope="col">车间工艺</th><th scope="col">图纸确认</th><th scope="col">打样确认</th><th scope="col">备注</th></template>
        </tr></thead><tbody><tr v-for="(row,index) in shownRows" :key="row.id">
          <td class="mm-col-index">{{ (page - 1) * pageSize + index + 1 }}</td><td class="mm-col-name"><button class="mm-record-link" @click="open(row)">{{ row.materialName || '未命名物料' }}</button><span class="mm-secondary-line">{{ display(row.materialSpec) }}</span></td><td class="mm-code">{{ display(row.materialCode) }}</td><td>{{ display(row.unit) }}</td><td><span class="mm-tag" :class="{'is-blue':row.materialCategory === '组件'}">{{ display(row.materialCategory) }}</span></td><td>{{ display(row.supplyType) }}</td>
          <template v-if="view === 'production'"><td>{{ display(row.materialMaterial) }}</td><td>{{ display(row.netWeight) }}</td><td>{{ display(row.grossWeight) }}</td><td>{{ display(row.partCycleDays) }}</td><td>{{ display(row.processingTimeHours) }}</td><td>{{ display(row.timedWorkHours) }} / {{ display(row.timedWorkPrice) }}</td><td>{{ display(row.pieceWorkHours) }} / {{ display(row.pieceWorkPrice) }}</td></template>
          <template v-else><td class="mm-col-process"><div class="mm-chips"><span v-for="process in row.workshopProcess || []" :key="process" class="mm-tag">{{ process }}</span><span v-if="!row.workshopProcess?.length">—</span></div></td><td v-for="prefix in ['drawing','workshopSample']" :key="prefix"><span class="mm-confirmation" :class="confirmation(row,prefix) === '已确认' ? 'is-success' : 'is-muted'"><i />{{ confirmation(row,prefix) }}</span></td><td class="mm-col-remark" :title="row.remark">{{ display(row.remark) }}</td></template>
        </tr></tbody></table>
      </div>
      <footer class="mm-pagination"><span>每页 {{ pageSize }} 条<span v-if="!loading"> · 共 {{ total.toLocaleString() }} 条</span></span><div class="mm-actions"><button class="mm-icon-button" aria-label="上一页" :disabled="page <= 1 || loading" @click="changePage(page - 1)"><ChevronLeft :size="16" /></button><span aria-live="polite">第 {{ page }} / {{ totalPages }} 页</span><button class="mm-icon-button" aria-label="下一页" :disabled="page >= totalPages || loading" @click="changePage(page + 1)"><ChevronRight :size="16" /></button></div></footer>
    </div></div>
    <MaterialDrawer ref="drawer" :open="drawerOpen" :record="selected" :can-maintain="canMaintain" :suspended="suspended" @close="drawerOpen = false" @dirty-change="emit('dirty-change', $event)" @saved="saved" @busy-change="emit('busy-change',$event)" />
    <ImportMaterialsDrawer ref="importer" :open="importOpen" :suspended="suspended" @close="importOpen=false" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)" @saved="load();emit('notify',`已导入 ${$event} 条物料`)" />
  </section>
</template>
