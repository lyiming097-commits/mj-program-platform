<script setup>
import { computed, ref, watch } from 'vue';
import { ChevronRight, Pencil, Plus, Trash2 } from '@lucide/vue';
import { PlatformConfirmDialog, PlatformUnsavedChangesDialog } from '@platform-ui';
import { apiGet } from '@/api';
import { useCrmBusinessSettings } from './use-crm-business-settings_web.js';
import './crm-business-settings_web.css';

const endpoint = '/api/crm/expense-categories';
const { data, draft, busy, error, dirty, save, load, reset } = useCrmBusinessSettings(() => endpoint);
const editing = ref(false), query = ref(''), range = ref(''), expanded = ref(new Set()), reason = ref('');
const editor = ref(null), editorError = ref(''), removing = ref(null), showNotes = ref(false);
const historyOpen = ref(false), historyVersion = ref(0), historyDraft = ref(null), historyError = ref('');
const pendingAction = ref(null);
let historyRequest = 0;
const nodes = computed(() => draft.value?.nodes || []);
const byParent = computed(() => {
  const rows = Object.create(null);
  for (const row of nodes.value) (rows[row.parentId] ||= []).push(row);
  for (const items of Object.values(rows)) items.sort((a, b) => a.code.localeCompare(b.code, 'zh-CN', { numeric: true }));
  return rows;
});
const visible = computed(() => {
  const search = query.value.trim().toLocaleLowerCase('zh-CN');
  const parents = new Map(nodes.value.map(row => [row.id, row.parentId]));
  const matches = new Set();
  for (const row of nodes.value) {
    if (range.value && !row.code.startsWith(range.value)) continue;
    if (search && !`${row.code} ${row.name} ${row.note}`.toLocaleLowerCase('zh-CN').includes(search)) continue;
    for (let id = row.id; id && !matches.has(id); id = parents.get(id)) matches.add(id);
  }
  function collect(parentId, depth) {
    return (byParent.value[parentId] || []).filter(row => matches.has(row.id)).flatMap(row => {
      const open = expanded.value.has(row.id) || Boolean(search) || Boolean(range.value);
      const branch = Boolean(byParent.value[row.id]?.length);
      return [{ ...row, depth, branch, open }, ...(open ? collect(row.id, depth + 1) : [])];
    });
  }
  return collect('', 0);
});

function descendants(id) {
  return [id, ...(byParent.value[id] || []).flatMap(row => descendants(row.id))];
}
const parents = computed(() => {
  const subtree = editor.value?.id ? new Set(descendants(editor.value.id)) : new Set();
  return nodes.value.filter(row => !subtree.has(row.id) && row.code.split('.').length < 8);
});
const changed = computed(() => dirty.value || Boolean(editor.value));

function resetEditor() {
  editor.value = null;
  editorError.value = '';
}
function toggle(id) {
  const next = new Set(expanded.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  expanded.value = next;
}
function proposedCode(parent, id) {
  const siblings = (byParent.value[parent] || []).filter(row => row.id !== id);
  const code = nodes.value.find(row => row.id === parent)?.code;
  const last = Math.max(0, ...siblings.map(row => Number(row.code.split('.').at(-1)) || 0));
  return code ? `${code}.${last + 1}` : String(last + 1);
}
function openEditor(row, parentId = '') {
  const stored = row && nodes.value.find(item => item.id === row.id);
  editor.value = stored ? { ...stored } : { id: window.crypto.randomUUID(), name: '', code: proposedCode(parentId), parentId, note: '', enabled: true, reviewed: true };
  editorError.value = '';
}
function applyEditor() {
  const item = editor.value;
  const original = nodes.value.find(row => row.id === item.id);
  const group = original ? descendants(original.id).slice(1) : [];
  const rows = nodes.value.filter(row => row.id !== item.id).map(row => group.includes(row.id) && original.code !== item.code
    ? { ...row, code: item.code + row.code.slice(original.code.length) } : row);
  const parent = nodes.value.find(row => row.id === item.parentId);
  if (!item.name.trim() || !/^\d+(\.\d+){0,7}$/.test(item.code) || rows.some(row => row.code === item.code) ||
    (parent ? item.code.slice(0, item.code.lastIndexOf('.')) !== parent.code : item.code.includes('.')) ||
    new Set(rows.map(row => row.code)).size !== rows.length || rows.some(row => row.code.length > 32 || row.code.split('.').length > 8)) {
    editorError.value = '请填写名称和唯一科目编码，编码需与上级分类一致';
    return;
  }
  if (rows.some(row => row.parentId === item.parentId && row.name === item.name.trim())) {
    editorError.value = '同级分类名称不能重复';
    return;
  }
  draft.value.nodes = [...rows, { ...item, name: item.name.trim() }];
  expanded.value = new Set([...expanded.value, item.parentId]);
  resetEditor();
}
function remove() {
  const ids = new Set(descendants(removing.value.id));
  draft.value.nodes = nodes.value.filter(row => !ids.has(row.id));
  removing.value = null;
}
function stop() {
  editing.value = false; reason.value = ''; resetEditor(); reset();
}
function guard(action) {
  if (changed.value) pendingAction.value = action;
  else action();
}
function discard() {
  const action = pendingAction.value;
  pendingAction.value = null;
  stop(); action?.();
}
async function commit() {
  if (await save(draft.value, reason.value.trim())) stop();
}
async function viewHistory(version) {
  const request = ++historyRequest;
  historyVersion.value = version;
  historyDraft.value = null;
  historyError.value = '';
  if (!version) return;
  try {
    const result = await apiGet(endpoint, { version });
    if (request === historyRequest) historyDraft.value = result.settings;
  } catch (cause) {
    if (request === historyRequest) historyError.value = cause?.message || '历史版本读取失败';
  }
}

watch(() => data.value?.revision, (version, previous) => {
  if (historyOpen.value && (historyVersion.value === previous || !data.value.history.some(row => row.revision === historyVersion.value))) {
    void viewHistory(version);
  }
});

defineExpose({ hasPendingChanges: () => changed.value, isBusy: () => busy.value });
void load();
</script>

<template>
  <section class="crm-business-settings expense-settings" aria-label="费用设置" :aria-busy="busy">
    <header class="settings-panel settings-row">
      <h2 class="settings-heading">费用分类</h2>
      <span v-if="data" class="settings-muted">V{{ data.revision }} · {{ nodes.length }}项 · {{ nodes.filter(row => !row.reviewed).length }}项待确认</span>
      <div class="settings-actions">
        <input v-model="query" type="search" class="settings-input" aria-label="搜索费用分类" placeholder="编码 / 名称">
        <select v-model="range" class="settings-input" aria-label="费用分类范围"><option value="">全部科目</option><option value="59">59xx费用</option><option value="5401">5401成本</option></select>
        <button type="button" class="settings-button" @click="expanded = new Set(nodes.map(row => row.id))">展开</button>
        <button type="button" class="settings-button" @click="expanded = new Set(); query = ''; range = ''">收起</button>
        <button type="button" class="settings-button" :disabled="!data" @click="showNotes = !showNotes">整理说明</button>
        <button type="button" class="settings-button" :disabled="!data" @click="historyOpen = !historyOpen; if (historyOpen) viewHistory(data.revision)">修改记录</button>
        <button type="button" class="settings-button" :disabled="busy" @click="guard(load)">重新读取</button>
        <button v-if="data && !editing" type="button" class="settings-button" :disabled="busy" @click="editing = true">编辑</button>
        <template v-if="editing">
          <button type="button" class="settings-button" :disabled="busy || Boolean(editor)" @click="openEditor()">新增</button>
          <button type="button" class="settings-button is-primary" :disabled="busy || !dirty || Boolean(editor)" @click="commit">保存</button>
          <button type="button" class="settings-button" :disabled="busy" @click="guard(stop)">退出编辑</button>
        </template>
      </div>
    </header>
    <p v-if="error" role="alert" class="settings-error">{{ error }}</p>
    <section v-if="showNotes && draft" class="settings-panel">
      <label class="settings-field is-stacked">费用分级整理说明 <textarea v-model="draft.notes" class="settings-input" rows="4" maxlength="6000" :readonly="!editing || busy" /></label>
    </section>
    <section v-if="historyOpen && data" class="settings-panel" aria-label="费用分类修改记录">
      <div class="settings-row">
        <h3 class="settings-subheading">费用分类修改记录</h3>
        <select :value="historyVersion" class="settings-input" aria-label="分类历史版本" @change="viewHistory(Number($event.target.value))">
          <option v-if="!data.history.length" :value="0">暂无修改记录</option>
          <option v-for="row in data.history" :key="row.revision" :value="row.revision">V{{ row.revision }} · {{ row.updatedBy }} · {{ new Date(row.updatedAt).toLocaleString('zh-CN') }}</option>
        </select>
        <span>{{ data.history.find(row => row.revision === historyVersion)?.reason }}</span>
      </div>
      <p v-if="historyError" role="alert" class="settings-error">{{ historyError }}</p>
      <p v-if="historyDraft?.notes" class="settings-muted mt-2">{{ historyDraft.notes }}</p>
      <ul v-if="historyDraft" class="mt-2 max-h-52 overflow-auto"><li v-for="row in historyDraft.nodes" :key="row.id">{{ row.code }}　{{ row.name }}　{{ row.enabled ? '启用' : '停用' }}</li></ul>
    </section>
    <section v-if="data" class="settings-panel expense-classifications">
      <label v-if="editing" class="settings-field mb-2">调整原因 <input v-model="reason" class="settings-input w-full" maxlength="500" placeholder="调整原因（选填）"></label>
      <form v-if="editor" class="settings-form-grid mb-3" @submit.prevent="applyEditor">
        <label class="settings-field is-stacked">上级分类 <select v-model="editor.parentId" class="settings-input" @change="editor.code = proposedCode(editor.parentId, editor.id)">
          <option value="">无上级（一级科目）</option><option v-for="row in parents" :key="row.id" :value="row.id">{{ row.code }} {{ row.name }}</option>
        </select></label>
        <label class="settings-field is-stacked">科目编码 <input v-model.trim="editor.code" class="settings-input" required maxlength="32"></label>
        <label class="settings-field is-stacked">分类名称 <input v-model="editor.name" class="settings-input" required maxlength="100"></label>
        <label class="settings-field is-stacked">说明 <input v-model="editor.note" class="settings-input" maxlength="1000"></label>
        <label class="settings-field"><input v-model="editor.enabled" type="checkbox">启用分类</label>
        <label class="settings-field"><input v-model="editor.reviewed" type="checkbox">已确认</label>
        <div class="settings-row"><button class="settings-button is-primary" type="submit">确定</button><button class="settings-button" type="button" @click="resetEditor">取消</button></div>
        <p v-if="editorError" role="alert" class="settings-error">{{ editorError }}</p>
      </form>
      <div class="settings-table-frame">
        <table class="settings-table" aria-label="费用分类">
          <thead><tr><th class="w-[28%]">分类名称</th><th class="w-[15%]">科目编码</th><th class="w-[7%]">状态</th><th class="w-[10%]">来源 / 核对</th><th>说明</th><th v-if="editing">操作</th></tr></thead>
          <tbody>
            <tr v-for="row in visible" :key="row.id">
              <td><div class="settings-field" :style="{ paddingInlineStart: `${row.depth * 16}px` }">
                <button v-if="row.branch" type="button" :aria-label="`${row.open ? '收起' : '展开'}${row.name}`" :aria-expanded="row.open" @click="toggle(row.id)"><ChevronRight :size="15" :class="{ 'rotate-90': row.open }" /></button>
                <span>{{ row.name }}</span>
              </div></td>
              <td>{{ row.code }}</td><td>{{ row.enabled ? '启用' : '停用' }}</td>
              <td :class="{ 'text-amber-800': !row.reviewed }">{{ row.reviewed ? '已确认' : '待确认' }}</td><td>{{ row.note }}</td>
              <td v-if="editing"><div class="settings-row">
                <button type="button" :aria-label="`编辑${row.name}`" :disabled="busy || Boolean(editor)" @click="openEditor(row)"><Pencil :size="15" /></button>
                <button type="button" :aria-label="`新增${row.name}下级`" :disabled="busy || Boolean(editor) || row.depth >= 7" @click="openEditor(null, row.id)"><Plus :size="15" /></button>
                <button type="button" :aria-label="`删除${row.name}`" :disabled="busy || Boolean(editor)" @click="removing = row"><Trash2 :size="15" /></button>
              </div></td>
            </tr>
            <tr v-if="!visible.length"><td :colspan="editing ? 6 : 5" class="settings-muted">没有符合条件的分类</td></tr>
          </tbody>
        </table>
      </div>
    </section>
    <PlatformUnsavedChangesDialog :open="Boolean(pendingAction)" @cancel="pendingAction = null" @confirm="discard" />
    <PlatformConfirmDialog :open="Boolean(removing)" title="删除费用分类" :message="`确认删除 ${removing?.name || ''} 及其下级分类？`" confirm-text="删除" @cancel="removing = null" @confirm="remove" />
  </section>
</template>

<style scoped>
.expense-settings { display: flex; flex-direction: column; min-height: 100%; background: white; }
.expense-settings .settings-panel { margin: 0; padding: 8px 10px; border: 0; border-bottom: 1px solid #e2e8f0; border-radius: 0; }
.expense-settings .expense-classifications { flex: 1; padding: 0; border: 0; }
.expense-settings .settings-table-frame { max-height: none; border: 0; border-radius: 0; }
.expense-settings .settings-table td { height: 36px; border-bottom-color: #e2e8f0; }
.expense-settings .settings-button, .expense-settings .settings-input { font-size: 12px; }
</style>
