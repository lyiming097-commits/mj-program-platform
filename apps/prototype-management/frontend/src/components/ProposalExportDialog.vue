<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, useId } from 'vue';
import RecordDrawer from './ProposalExportShell.vue';
import { attachmentTasks, trackDownload } from '../ui/attachment-tasks.js';
const props = defineProps({ file: Object, context: Object, read: Function, download: Function, suspended: Boolean });
const emit = defineEmits(['close', 'busy-change']);
const q = ref(''), creator = ref(''), status = ref(''), page = ref(1), rows = shallowRef([]), creators = ref([]), total = ref(0);
const selected = shallowRef(new Map()), loading = ref(false), exporting = ref(false), error = ref(''), stale = ref(false), includeEvidence = ref(true);
const owner = {}, uid = useId(); let controller, generation = 0, disposed = false;
const pages = computed(() => Math.max(1, Math.ceil(total.value / 20)));
const statuses = {pending:'待受理',returned:'已退回',processing:'处理中',review:'完成待确认',completed:'已完成'};
const params = target => ({q:q.value, creator:creator.value, status:status.value, page:target});
function normalize(data) { return {...data, results:data.results || data.items || [], count:data.count ?? data.total ?? 0}; }
function stop() { generation++; controller?.abort(); controller = null; }
async function load(target = 1, reset = false) {
  if (exporting.value || props.suspended) return;
  stop(); const token = generation; controller = new AbortController(); loading.value = true; error.value = '';
  if (reset) { selected.value = new Map(); stale.value = false; }
  try { const data = normalize(await props.read(params(target), controller.signal)); if (disposed || token !== generation) return; rows.value = data.results; creators.value = data.creators || []; total.value = data.count; page.value = target; }
  catch (cause) { if (token === generation && cause.name !== 'AbortError') error.value = cause.message || '无法读取导出候选，请重试。'; }
  finally { if (token === generation) loading.value = false; }
}
function select(row, checked) { if (loading.value || exporting.value || props.suspended) return; const values = new Map(selected.value); if (checked) { if (values.size >= 500 && !values.has(row.id)) {error.value='每次最多导出 500 条，请缩小范围。';return;} values.set(row.id, {id:row.id,revision:row.revision}); } else values.delete(row.id); selected.value = values; }
async function selectAll() {
  if (loading.value || exporting.value || props.suspended) return;
  stop(); const token = generation; controller = new AbortController(); loading.value = true; error.value = '';
  try {
    const values = new Map(selected.value); let target = 1, seen = new Set();
    while (true) {
      const data = normalize(await props.read(params(target), controller.signal));
      if (disposed || token !== generation) return;
      if (data.count > 500) throw new Error('当前筛选超过 500 条，请缩小范围后全选。');
      for (const row of data.results) {values.set(row.id,{id:row.id,revision:row.revision});seen.add(row.id);}
      if (values.size > 500) throw new Error('跨筛选选择合计超过 500 条，请先清空部分选择。');
      if (target >= Math.max(1,Math.ceil(data.count/20))) {if (seen.size !== data.count) throw new Error('候选列表已变化，请重新查询。');break;}
      if (!data.results.length) throw new Error('候选分页不完整，请重新查询。');
      target++;
    }
    selected.value = values;
  } catch (cause) {if (token === generation && cause.name !== 'AbortError') error.value = cause.message;}
  finally {if (token === generation) loading.value = false;}
}
function save(blob) { const url=URL.createObjectURL(blob); const a=document.createElement('a'); a.href=url;a.download=`${props.context.projectName || '原型'}-标注提议.zip`;a.click();window.setTimeout(()=>URL.revokeObjectURL(url),1000); }
async function exportSelected() {
  if (exporting.value || loading.value || props.suspended || stale.value || !selected.value.size) return;
  stop(); controller = new AbortController(); exporting.value = true; emit('busy-change',true); error.value = '';
  try {
    await trackDownload({name:'标注提议导出包'}, transfer => props.download({proposals:[...selected.value.values()],include_evidence:includeEvidence.value}, transfer), save, {signal:controller.signal,taskContext:{owner}});
  } catch (cause) {if (disposed) return; if(cause.name==='AbortError')error.value='导出已取消，选择保留。';else {error.value=cause.message || '导出失败，请重试。';stale.value=Number(cause.status ?? cause.code)===409;}}
  finally {if (!disposed) {exporting.value=false;emit('busy-change',false);}}
}
function close() { if (exporting.value || props.suspended) return; stop();emit('close'); }
onMounted(()=>load());
onBeforeUnmount(()=>{disposed=true;stop();attachmentTasks.releaseOwner(owner);emit('busy-change',false);});
</script>
<template>
  <RecordDrawer title="导出标注提议"  :busy="exporting" :suspended="suspended" :error="error" @close="close">
    <div class="proposal-export">
      <section class="proposal-export-card" :aria-labelledby="uid+'-scope'">
        <div class="proposal-export-card-heading"><h3 :id="uid+'-scope'">导出范围</h3><span>当前预览版本与原型</span></div>
        <dl class="proposal-export-meta">
          <div><dt>项目</dt><dd :title="context.projectName">{{ context.projectName }}</dd></div>
          <div><dt>版本</dt><dd :title="context.versionLabel">{{ context.versionLabel }}</dd></div>
          <div><dt>原型附件</dt><dd :title="file.name || file.meta?.name">{{ file.name || file.meta?.name }}</dd></div>
        </dl>
      </section>
      <section class="proposal-export-card proposal-export-list" :aria-labelledby="uid+'-list'" :aria-busy="loading">
        <div class="proposal-export-card-heading"><h3 :id="uid+'-list'">选择提议</h3><span class="proposal-export-count" role="status">共 {{total}} 条，已选择 {{selected.size}} 条</span></div>
        <form class="proposal-export-filters" @submit.prevent="load(1)">
          <label :for="uid+'-q'">搜索<input :id="uid+'-q'" v-model="q" type="search" placeholder="搜索提议内容" :disabled="loading||exporting"/></label>
          <label :for="uid+'-creator'">提议人<select :id="uid+'-creator'" v-model="creator" :disabled="loading||exporting"><option value="">全部提议人</option><option v-for="person in creators" :key="person.id" :value="person.id">{{person.name}}</option></select></label>
          <label :for="uid+'-status'">状态<select :id="uid+'-status'" v-model="status" :disabled="loading||exporting"><option value="">全部状态</option><option v-for="(name,value) in statuses" :key="value" :value="value">{{name}}</option></select></label>
          <button type="submit" class="prototype-button" :disabled="loading||exporting">查询</button>
        </form>
        <div class="proposal-export-selection"><button type="button" class="text-button" :disabled="loading||exporting" @click="selectAll">全选筛选结果</button><button type="button" class="text-button" :disabled="loading||exporting||!selected.size" @click="selected=new Map()">清空选择</button><span>支持跨页选择，最多 500 条</span></div>
        <p v-if="loading" class="proposal-export-loading" role="status">正在读取标注提议…</p>
        <div class="proposal-export-table" role="region" aria-label="提议选择表格滚动区域" tabindex="0" :inert="loading||exporting||undefined">
          <table aria-label="可导出的标注提议"><colgroup><col class="proposal-export-check-column"/><col/><col class="proposal-export-person-column"/><col class="proposal-export-state-column"/></colgroup>
            <thead><tr><th scope="col">选择</th><th scope="col">当前开发要求</th><th scope="col">提议人</th><th scope="col">状态</th></tr></thead>
            <tbody><tr v-for="row in rows" :key="row.id" :class="{'is-selected':selected.has(row.id)}"><td><input type="checkbox" :aria-label="`选择提议 ${row.title}`" :checked="selected.has(row.id)" @change="select(row,$event.target.checked)"/></td><td class="proposal-export-title">{{row.title}}</td><td>{{row.creator_name || row.creatorName}}</td><td><span class="proposal-export-state" :data-status="row.status">{{statuses[row.status] || row.status}}</span></td></tr><tr v-if="!rows.length&&!loading"><td colspan="4" class="proposal-export-empty">当前范围没有可导出的标注提议</td></tr></tbody>
          </table>
        </div>
        <nav class="proposal-export-pagination" aria-label="导出候选分页"><span>{{page}} / {{pages}}</span><button type="button" class="prototype-button" :disabled="loading||exporting||page<=1" @click="load(page-1)">上一页</button><button type="button" class="prototype-button" :disabled="loading||exporting||page>=pages" @click="load(page+1)">下一页</button></nav>
      </section>
      <section class="proposal-export-card" :aria-labelledby="uid+'-options'">
        <div class="proposal-export-card-heading"><h3 :id="uid+'-options'">导出内容</h3><span>ZIP 格式</span></div>
        <label class="proposal-export-evidence"><input v-model="includeEvidence" type="checkbox" :disabled="exporting"/>复制全部记录引用的证据附件（最多 500 MiB）</label>
        <p class="proposal-export-help">包含编程任务、完整记录及定位数据。所有勾选提议均列为任务，以当前执行稿为准。</p>
      </section>
      <button v-if="stale" type="button" class="prototype-button proposal-export-recheck" :disabled="loading||exporting" @click="load(1,true)">重新查询并清空选择</button>
    </div>
    <template #footer>
      <span class="proposal-export-footer-summary" role="status">{{exporting?'正在打包并传输，可在附件任务面板查看进度。':`已选择 ${selected.size} 条提议`}}</span>
      <button v-if="exporting" type="button" class="prototype-button" @click="controller?.abort()">取消导出</button><button v-else type="button" class="prototype-button" @click="close">关闭</button><button type="button" class="prototype-button primary" :disabled="loading||exporting||stale||!selected.size" @click="exportSelected">{{exporting?'导出中…':'导出 ZIP'}}</button>
    </template>
  </RecordDrawer>
</template>
<style scoped>
.proposal-export {
  --export-gap: 12px;
  --export-card-inset: 10px;
  --export-control-height: 36px;
  --export-table-height: clamp(160px, 22dvh, 240px);
  display: grid;
  gap: var(--export-gap);
  min-width: 0;
}
.proposal-export-card { min-width: 0; padding: var(--export-card-inset); border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius, 8px); background: var(--mj-surface); }
.proposal-export-card-heading { display: flex; align-items: baseline; justify-content: space-between; gap: var(--export-gap); margin-bottom: 8px; min-width: 0; }
.proposal-export-card-heading h3 { margin: 0; color: var(--mj-text); font-size: 14px; line-height: 20px; }
.proposal-export-card-heading > span { color: var(--mj-muted); font-size: 12px; line-height: 18px; text-align: right; }
.proposal-export-meta { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, .6fr) minmax(0, 1.5fr); gap: 6px var(--export-gap); margin: 0; }
.proposal-export-meta > div { min-width: 0; }
.proposal-export-meta dt { margin-bottom: 3px; color: var(--mj-muted); font-size: 12px; }
.proposal-export-meta dd { margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--mj-text); font-size: 14px; line-height: 20px; }
.proposal-export-filters { display: grid; grid-template-columns: minmax(180px, 2fr) repeat(2, minmax(130px, 1fr)) auto; gap: var(--export-gap); align-items: end; }
.proposal-export-filters label { display: grid; gap: 6px; min-width: 0; color: var(--mj-muted); font-size: 12px; }
.proposal-export-filters :is(input, select) { width: 100%; min-width: 0; height: var(--export-control-height); box-sizing: border-box; padding: 6px 10px; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius, 8px); background: var(--mj-surface); color: var(--mj-text); font: inherit; font-size: 13px; }
.proposal-export-selection { display: flex; align-items: center; gap: var(--export-gap); padding: 10px 0; font-size: 12px; }
.proposal-export-selection .text-button { padding: 2px 0; border: 0; background: transparent; color: var(--mj-primary); font: inherit; cursor: pointer; }
.proposal-export-selection .text-button:disabled { color: var(--mj-muted); opacity: .55; cursor: not-allowed; }
.proposal-export-selection > span { margin-left: auto; color: var(--mj-muted); }
.proposal-export-loading { margin: 0 0 8px; color: var(--mj-muted); font-size: 12px; }
.proposal-export-table { max-height: var(--export-table-height); min-width: 0; overflow: auto; overscroll-behavior: contain; border: 1px solid var(--mj-table-border, var(--mj-border)); border-radius: var(--mj-control-radius, 8px); scrollbar-width: thin; }
.proposal-export-table table { width: 100%; table-layout: fixed; border-collapse: collapse; font-size: 13px; }
.proposal-export-check-column { width: 56px; }.proposal-export-person-column { width: 140px; }.proposal-export-state-column { width: 130px; }
.proposal-export-table :is(th, td) { padding: 8px 10px; text-align: left; line-height: 22px; border-bottom: 1px solid var(--mj-table-border, var(--mj-border)); overflow-wrap: anywhere; vertical-align: middle; }
.proposal-export-table th { position: sticky; top: 0; background: var(--mj-surface-soft, #f8fafc); color: var(--mj-body); font-weight: 600; z-index: 1; }
.proposal-export-table tbody tr:nth-child(even) { background: var(--mj-surface-soft, #f8fafc); }
.proposal-export-table tbody tr:is(:hover, .is-selected) { background: var(--mj-primary-soft, #eff6ff); }
.proposal-export-table tbody tr:last-child td { border-bottom: 0; }
.proposal-export-title { color: var(--mj-text); }
.proposal-export-state { display: inline-block; padding: 1px 7px; border-radius: var(--mj-tag-radius, 6px); background: var(--mj-primary-soft, #eff6ff); color: var(--mj-primary); font-size: 12px; white-space: nowrap; }
.proposal-export-state[data-status="returned"] { color: var(--mj-danger, #dc2626); background: var(--mj-danger-soft, #fef2f2); }
.proposal-export-state[data-status="review"] { color: var(--mj-warning, #b45309); background: var(--mj-warning-soft, #fffbeb); }
.proposal-export-state[data-status="completed"] { color: var(--mj-success, #047857); background: var(--mj-success-soft, #ecfdf5); }
.proposal-export-table .proposal-export-empty { padding: 28px 10px; color: var(--mj-muted); text-align: center; }
.proposal-export-pagination { display: flex; align-items: center; justify-content: flex-end; gap: 8px; margin-top: 8px; font-size: 12px; color: var(--mj-muted); font-variant-numeric: tabular-nums; }
.proposal-export-evidence { display: flex; align-items: center; gap: 8px; color: var(--mj-text); font-size: 13px; line-height: 22px; }
.proposal-export input[type="checkbox"] { width: 16px; height: 16px; flex-shrink: 0; margin: 0; accent-color: var(--mj-primary); cursor: pointer; }
.proposal-export-help { margin: 6px 0 0; color: var(--mj-muted); font-size: 12px; line-height: 20px; }
.proposal-export-recheck { justify-self: start; }
.proposal-export-footer-summary { min-width: 0; flex: 1; color: var(--mj-muted); font-size: 12px; line-height: 20px; }
.proposal-export :is(input, select, button, [tabindex]):focus-visible { outline: 2px solid var(--mj-primary); outline-offset: 2px; }
</style>
