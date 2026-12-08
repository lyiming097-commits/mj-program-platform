<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import ProjectActionDialog from './ProjectActionDialog.vue';
import EntryDialog from './ProjectEntryShell.vue';
import PreviewLoadingIndicator from '../components/PreviewLoadingIndicator.vue';
import { useModalFocus } from '../composables/useModalFocus.js';
const props = defineProps({ loadProject: Function, deleteProject: Function, identityKey: String, canDelete: Boolean, suspended: Boolean });
const emit = defineEmits(['preview', 'workspace', 'deleted', 'invalidated', 'busy-change', 'confirm-open-change']);
const kind = ref(''), row = ref(null), item = ref(null), loading = ref(false), busy = ref(false), error = ref(''), stale = ref(false);
let generation = 0, trigger = null, controller = null;
const files = computed(() => item.value?.prototypeFiles || []);
const loadingIndicator = ref(null);
const previewPending = computed(() => kind.value === 'preview' && loading.value);
useModalFocus(previewPending, computed(() => loadingIndicator.value?.$el), { onEscape: close });
const title = computed(() => kind.value === 'scope' ? '内部可见范围' : kind.value === 'people' ? '项目负责人' : kind.value === 'schools' ? '开放学校' : '选择原型');
watch(busy, value => emit('busy-change', value), { flush: 'sync' });
watch(kind, value => emit('confirm-open-change', value === 'delete'), { flush: 'sync' });
function close() { if (busy.value || props.suspended) return; generation++; controller?.abort(); loading.value = false; kind.value = ''; row.value = item.value = null; error.value = ''; }
async function load() {
  const request = ++generation, identity = props.identityKey;
  controller?.abort(); controller = new AbortController();
  loading.value = true; error.value = ''; stale.value = false; item.value = null;
  try {
    const data = await props.loadProject(row.value.id, controller.signal);
    if (request !== generation || identity !== props.identityKey) return;
    item.value = data;
    if (kind.value === 'preview') {
      if ((data.lifecycleState || data.lifecycle_state) === 'draft' || !files.value.length) { const id = row.value.id, focus = trigger; close(); emit('workspace', id, focus); }
      else if (files.value.length === 1) await select(files.value[0]);
    }
  } catch (reason) {
    if (request !== generation || identity !== props.identityKey || reason.name === 'AbortError') return;
    error.value = reason.message;
    if ([403,404].includes(reason.code || reason.status)) { stale.value = true; emit('invalidated'); }
  } finally { if (request === generation) loading.value = false; }
}
function open(mode, project) {
  if (props.suspended || busy.value || loading.value || (mode === 'delete' && !props.canDelete)) return;
  loading.value = false; stale.value = false; trigger = document.activeElement; row.value = project; item.value = null; error.value = ''; kind.value = mode;
  if (!['people','schools','scope'].includes(mode)) void load();
}
async function select(file) {
  if (props.suspended) return;
  const focus = trigger, identity = props.identityKey; close(); const request = generation; await nextTick(); if (request === generation && identity === props.identityKey) emit('preview', file, focus);
}
async function remove() {
  if (!props.canDelete || !item.value || busy.value || loading.value || stale.value || props.suspended) return;
  const request = generation, identity = props.identityKey;
  busy.value = true; error.value = '';
  try {
    await props.deleteProject(item.value.id, item.value.revision);
    if (request !== generation || identity !== props.identityKey) return;
    busy.value = false; close(); emit('deleted');
  } catch (reason) {
    if (request !== generation || identity !== props.identityKey) return;
    error.value = reason.message; stale.value = [403,404,409].includes(reason.code || reason.status);
    if ([403,404].includes(reason.code || reason.status)) emit('invalidated');
  } finally { if (request === generation) busy.value = false; }
}
watch(() => props.identityKey, () => { generation++; controller?.abort(); busy.value = false; kind.value = ''; row.value = item.value = null; });
onBeforeUnmount(() => { generation++; controller?.abort(); emit('busy-change', false); emit('confirm-open-change', false); });
defineExpose({ preview: project => open('preview', project), people: project => open('people', project), remove: project => open('delete', project), schools: project => open('schools', project), scope: project => open('scope', project) });
</script>
<template>
  <Teleport to="body"><PreviewLoadingIndicator v-if="previewPending" ref="loadingIndicator" page fullscreen :inert="suspended || undefined" :aria-hidden="suspended || undefined" /></Teleport>
  <EntryDialog v-if="kind && kind !== 'delete' && !previewPending" :title="title" :subtitle="row?.name" :suspended="suspended" @close="close">
    <div v-if="error" role="alert"><p class="prototype-error">{{ error }}</p><button type="button" class="prototype-button" @click="load">重试</button></div>
    <template v-else-if="kind === 'scope'">
      <p v-if="(row.setupState || row.setup_state) === 'pending'">待设置可见范围：当前仍按创建人、负责人及管理员的私有范围访问。</p>
      <template v-else><h3>可见部门</h3><ul class="project-entry-options"><li v-for="department in row.departments || []" :key="department.id">{{ department.name }}</li><li v-if="!row.departments?.length">未指定部门</li></ul><h3>指定人员</h3><ul class="project-entry-options"><li v-for="person in row.visiblePeople || row.visible_people || []" :key="person.platformUserId || person.platform_user_id">{{ person.name }}{{ person.active === false ? '（已停用）' : '' }}</li><li v-if="!(row.visiblePeople || row.visible_people || []).length">未指定人员</li></ul></template>
    </template>
    <ul v-else-if="kind === 'people'" class="project-entry-options"><li v-for="person in row?.owners || []" :key="person.id || person.platformUserId || person.platform_user_id">{{ person.name }}{{ person.active === false ? '（已停用）' : '' }}</li></ul>
    <ul v-else-if="kind === 'schools'" class="project-entry-options"><li v-for="school in row?.open_schools || []" :key="school.id">{{ school.name }}{{ school.active === false ? '（已停用）' : '' }}</li><li v-if="!row?.open_schools?.length">未向学校开放</li></ul>
    <div v-else class="project-entry-options"><button v-for="file in files" :key="file.id" type="button" class="prototype-button" @click="select(file)">{{ file.name }}</button></div>
    <template #footer><button type="button" class="prototype-button" @click="close">{{ stale ? '返回列表' : '关闭' }}</button></template>
  </EntryDialog>
  <ProjectActionDialog :open="kind === 'delete'" title="删除项目" :message="`确认删除“${row?.name || ''}”？项目及其版本、已办结提议和附件将从正常入口隐藏，可在原型项目回收站恢复。有未办结提议时无法删除。`" confirm-text="确认删除" :busy="busy" :confirm-disabled="loading || !item || stale" :error="error" :suspended="suspended" @cancel="close" @confirm="remove"><p v-if="loading" role="status">正在核对项目…</p><button v-if="!loading && error" type="button" class="prototype-text-button" :disabled="busy" @click="load">重新加载并核对</button></ProjectActionDialog>
</template>
<style scoped>.project-entry-options{display:grid;gap:12px;padding:0;list-style:none}.project-entry-options .prototype-button{text-align:left;justify-content:flex-start;overflow-wrap:anywhere;height:auto;min-height:36px}</style>
