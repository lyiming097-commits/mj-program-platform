<script setup>
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, ref, watch } from 'vue';
import { UsersRound } from '@lucide/vue';
import { apiGet } from '@/api';
import MaterialDefinitionSettings from './MaterialDefinitionSettings.vue';
import MaterialPermissionDialog from './MaterialPermissionDialog.vue';
import UnsavedChangesDialog from './UnsavedChangesDialog.vue';
import { uniqueMemberIds } from './material-permission-members.js';

const props = defineProps({ session: { type: Object, default: null }, embedded: Boolean, suspended: Boolean, active: { type: Boolean, default: true } });
const emit = defineEmits(['saved', 'dirty-change', 'busy-change', 'confirm-open-change']);
const definitionsRef = ref(null), permissionRef = ref(null), target = ref(null);
const definitionDirty = ref(false), definitionBusy = ref(false), definitionConfirm = ref(false);
const permissionDirty = ref(false), permissionBusy = ref(false), loading = ref(false), refreshing = ref(false);
const employees = ref([]), management = ref(null), error = ref(''), success = ref(''), confirmOpen = ref(false);
const secondary = 'inline-flex h-9 items-center justify-center gap-2 rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-60';
let returnFocus = null;
let pendingAction = null, generation = 0, disposed = false, activated = true;
const identity = computed(() => JSON.stringify([props.session?.userId, props.session?.actorUserId, props.session?.sessionId, props.session?.isProxying,
  props.session?.canUseSystemAdmin, Object.entries(props.session?.versionMainAccess || {}).map(([id, flags]) => [id, flags.manage])]));
const dirty = computed(() => definitionDirty.value || permissionDirty.value);
const busy = computed(() => loading.value || refreshing.value || definitionBusy.value || permissionBusy.value);
const current = stamp => !disposed && activated && props.active && stamp === generation;
function directory(data) { employees.value = data.employees || []; }
async function loadDirectory() {
  const stamp = generation; loading.value = true;
  try {
    const data = await apiGet('/api/dev-management/versions/main-permissions/directory');
    if (current(stamp)) directory(data);
  } catch (reason) { if (current(stamp)) error.value = reason.message || '人员目录加载失败，暂以人员 ID 展示。请刷新重试。'; }
  finally { if (stamp === generation) loading.value = false; }
}
async function refresh() {
  target.value = null;
  error.value = ''; success.value = '';
  await Promise.all([definitionsRef.value?.refresh(), loadDirectory()]);
}
function requestLeave(action) {
  if (busy.value || confirmOpen.value || definitionConfirm.value) return false;
  permissionRef.value?.closePicker();
  if (!dirty.value) { action(); return true; }
  pendingAction = action; confirmOpen.value = true; return true;
}
function discardChanges() { permissionRef.value?.discard(); definitionsRef.value?.discardChanges(); }
function discard() {
  const action = pendingAction; pendingAction = null;
  discardChanges(); confirmOpen.value = false; action?.();
}
function cancel() { pendingAction = null; confirmOpen.value = false; }
function openPermission(row) {
  returnFocus = document.activeElement;
  requestLeave(() => {
    discardChanges(); error.value = ''; success.value = '';
    target.value = row ? { ...row, id: row.mainKind || row.id } : { id: 'managers', name: '权限管理员' };
  });
}
function closePermission(action) {
  requestLeave(() => { if (typeof action === 'function') action(); else { target.value = null; permissionRef.value?.discard(); } });
}
async function restoreFocus() {
  await nextTick();
  if (!target.value && !busy.value && returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
}
async function saved() {
  const stamp = generation;
  target.value = null; refreshing.value = true;
  const ok = await definitionsRef.value?.refresh();
  if (!current(stamp)) return;
  refreshing.value = false;
  if (ok) success.value = '版本主干读写权限已保存';
  else error.value = '权限已保存成功，但列表刷新失败。请使用页面右上角的刷新按钮后再编辑、删除或排序。';
  void restoreFocus(); emit('saved');
}
function invalidate(keepSuccess = false) {
  generation++; target.value = null; management.value = null; employees.value = [];
  pendingAction = null; confirmOpen.value = false; loading.value = false; refreshing.value = false;
  error.value = ''; if (!keepSuccess) success.value = ''; permissionRef.value?.discard();
}
watch(dirty, value => emit('dirty-change', value), { immediate: true });
watch(busy, value => emit('busy-change', value), { immediate: true });
watch(() => confirmOpen.value || definitionConfirm.value, value => emit('confirm-open-change', value));
watch(identity, (value, previous) => {
  const samePrincipal = previous && JSON.stringify(JSON.parse(value).slice(0, 4)) === JSON.stringify(JSON.parse(previous).slice(0, 4));
  invalidate(Boolean(samePrincipal));
  if (props.active && activated) void loadDirectory();
}, { immediate: true });
watch(() => props.active, active => { if (!active) invalidate(); else if (!employees.value.length) void loadDirectory(); });
onActivated(() => {
  const returning = !activated; activated = true;
  if (props.active && returning) void refresh();
  else if (props.active && !employees.value.length && !loading.value) void loadDirectory();
});
onDeactivated(() => { activated = false; invalidate(); });
onBeforeUnmount(() => { disposed = true; invalidate(); });
defineExpose({ hasPendingChanges: () => dirty.value || busy.value, requestLeave, discardChanges,
  closePicker: () => permissionRef.value?.closePicker(), refresh, busy });
</script>

<template>
  <section class="flex min-h-0 min-w-0 flex-1 flex-col" :aria-busy="busy" aria-label="版本主干读写权限配置">
    <header v-if="!embedded" class="mb-4"><h1 class="pd-permission-page-title">主干权限</h1></header>
    <div class="flex min-h-0 min-w-0 flex-1 flex-col gap-3 overflow-hidden rounded-lg border border-slate-200 bg-white p-4 shadow-sm" data-material-settings-card>
      <p v-if="error" role="alert" class="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">{{ error }}</p>
      <p v-if="success" role="status" class="text-sm text-emerald-700">{{ success }}</p>
      <MaterialDefinitionSettings ref="definitionsRef" :active="active" :identity="identity" :suspended="suspended || confirmOpen || Boolean(target)" :parent-busy="loading || refreshing || permissionBusy" :guard="requestLeave" :employees="employees"
        @snapshot="management = $event.management" @access="openPermission" @confirm-open-change="definitionConfirm = $event" @dirty-change="definitionDirty = $event" @busy-change="definitionBusy = $event" @saved="emit('saved')">
        <template #toolbar><button type="button" :class="secondary" :disabled="busy || !management" @click="openPermission()"><UsersRound :size="16" />权限管理员（{{ uniqueMemberIds(management?.managers).length }} 人）</button></template>
      </MaterialDefinitionSettings>
    </div>
    <MaterialPermissionDialog ref="permissionRef" :target="target" :active="active" :identity="identity" :suspended="suspended || confirmOpen || refreshing" @close="closePermission" @closed="restoreFocus" @saved="saved" @authority-change="emit('saved')" @directory="directory" @dirty-change="permissionDirty = $event" @busy-change="permissionBusy = $event" />
    <UnsavedChangesDialog :open="confirmOpen" :z-index="220" @cancel="cancel" @confirm="discard" />
  </section>
</template>

<style scoped>
.pd-permission-page-title { margin: 0; color: var(--pd-page-title-color); font-family: var(--pd-title-font-family); font-size: var(--pd-page-title-size); font-weight: var(--pd-page-title-weight); line-height: var(--pd-page-title-line-height); }
</style>
