<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { X } from '@lucide/vue';
import { apiGet, apiPatch } from '@/api';
import DevManagementDetailDrawer from './DevManagementDetailDrawer.vue';
import PermissionEmployeeSources from './PermissionEmployeeSources.vue';
import PermissionEmployeePicker from './PermissionEmployeePicker.vue';
import { accessMemberIds, uniqueMemberIds } from './material-permission-members.js';

const props = defineProps({ target: Object, active: Boolean, identity: String, suspended: Boolean });
const emit = defineEmits(['close', 'closed', 'saved', 'authority-change', 'directory', 'dirty-change', 'busy-change']);
const endpoint = '/api/dev-management/versions/main-permissions';
const policy = ref(null), draft = ref({}), baseline = ref(''), employees = ref([]), orgRevision = ref(null);
const loading = ref(false), saving = ref(false), error = ref(''), pickerField = ref(''), conflicted = ref(false);
let generation = 0, disposed = false;
const isManagers = computed(() => props.target?.id === 'managers');
const fields = computed(() => isManagers.value ? ['managers'] : ['readers', 'writers']);
const labels = { managers: '权限管理员', readers: '读取人员', writers: '写入人员' };
const normalize = value => JSON.stringify(Object.fromEntries(Object.entries(value).map(([field, ids]) => [field, uniqueMemberIds(ids).sort()])));
const dirty = computed(() => Boolean(policy.value) && normalize(draft.value) !== baseline.value);
const busy = computed(() => loading.value || saving.value);
const canEdit = computed(() => Boolean(policy.value) && (isManagers.value ? policy.value.canAssignManagers === true : policy.value.canEditAccess === true));
const members = computed(() => {
  const byId = new Map(employees.value.map(person => [String(person.userId ?? person.id), person]));
  const writers = new Set(draft.value.writers || []);
  const ids = isManagers.value ? uniqueMemberIds(draft.value.managers) : accessMemberIds(draft.value, 'readers');
  return ids.map(id => ({ id, name: byId.get(id)?.name || id,
    departments: (byId.get(id)?.departments || []).map(department => department.name).filter(Boolean).join(' / ') || '未分配部门',
    source: isManagers.value ? '统一管理员名单（仅配置权限）' : writers.has(id) ? '写入名单（同时可读）' : '读取名单' }));
});
const secondary = 'inline-flex h-9 items-center justify-center rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-600 hover:bg-slate-50 disabled:opacity-50';
const primary = 'inline-flex h-9 items-center justify-center rounded-md bg-blue-600 px-4 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50';
const current = stamp => !disposed && props.active && props.target && stamp === generation;
function discard() { pickerField.value = ''; policy.value = null; draft.value = {}; baseline.value = ''; error.value = ''; conflicted.value = false; }
async function load() {
  if (!props.target || !props.active || saving.value) return;
  const stamp = ++generation, targetId = props.target.id;
  discard();
  loading.value = true; error.value = ''; conflicted.value = false;
  try {
    const [data, directory] = await Promise.all([apiGet(endpoint), apiGet(`${endpoint}/directory`)]);
    if (!current(stamp)) return;
    const item = targetId === 'managers' ? data.management : data.items.find(row => (row.mainKind || row.id) === targetId);
    if (!item) throw new Error('此默认项已不存在，请关闭弹窗并刷新列表。');
    policy.value = item; employees.value = directory.employees; orgRevision.value = directory.orgRevision;
    draft.value = Object.fromEntries(fields.value.map(field => [field, uniqueMemberIds(item[field])]));
    baseline.value = normalize(draft.value);
    emit('directory', directory);
  } catch (reason) {
    if (current(stamp)) error.value = reason.message || '权限配置加载失败，请重试。';
  } finally { if (stamp === generation) loading.value = false; }
}
function reload() { emit('close', load); }
function toggle(person) {
  if (!canEdit.value || busy.value || !pickerField.value) return;
  const field = pickerField.value, id = String(person.userId ?? person.id), ids = draft.value[field];
  draft.value[field] = ids.includes(id) ? ids.filter(value => value !== id) : [...ids, id];
}
function remove(field, id) { if (canEdit.value && !busy.value) draft.value[field] = draft.value[field].filter(value => value !== id); }
async function save() {
  if (!canEdit.value || !dirty.value || busy.value || conflicted.value || props.suspended) return;
  const stamp = generation, targetId = props.target.id;
  const payload = { revision: policy.value.revision, orgRevision: orgRevision.value,
    ...Object.fromEntries(fields.value.map(field => [field, [...draft.value[field]]])) };
  saving.value = true; error.value = '';
  try {
    const data = await apiPatch(targetId === 'managers' ? `${endpoint}/managers` : `${endpoint}/${targetId}/access`, payload);
    if (!current(stamp)) return;
    policy.value = targetId === 'managers' ? data.management : data.item;
    baseline.value = normalize(draft.value);
    emit('saved');
  } catch (reason) {
    if (!current(stamp)) return;
    if (reason.status === 409) {
      conflicted.value = true;
      error.value = '权限配置或组织架构已变化。草稿已保留，请重新加载并核对后再保存。';
    } else error.value = reason.message || '保存失败，草稿已保留，请重试。';
    if (reason.status === 403) {
      policy.value = { ...policy.value, canEditAccess: false, canAssignManagers: false };
      pickerField.value = ''; emit('authority-change');
    }
  } finally { if (stamp === generation) saving.value = false; }
}
watch([() => props.target, () => props.identity, () => props.active], () => {
  generation++; loading.value = false; saving.value = false; discard(); employees.value = [];
  if (props.target && props.active) void load();
}, { immediate: true });
watch(dirty, value => emit('dirty-change', value), { immediate: true });
watch(busy, value => emit('busy-change', value), { immediate: true });
onBeforeUnmount(() => { disposed = true; generation++; });
defineExpose({ dirty, busy, discard, closePicker: () => { pickerField.value = ''; } });
</script>

<template>
  <DevManagementDetailDrawer :open="Boolean(target) && active" presentation="dialog" :aria-label="isManagers ? '权限管理员' : `${target?.name}读写权限`" :suspended="suspended || Boolean(pickerField)" :close-on-escape="!saving" :z-index="170" @close="emit('close')" @after-leave="emit('closed')">
    <form class="flex max-h-full w-[880px] max-w-full flex-col overflow-hidden rounded-lg border border-slate-200 bg-white text-sm shadow-xl" data-dev-management-layer-panel @submit.prevent="save">
      <header class="flex shrink-0 items-start justify-between gap-3 border-b border-slate-100 p-4">
        <div class="min-w-0"><h2 class="break-words text-base font-semibold text-slate-900">{{ isManagers ? '权限管理员' : `${policy?.name || target?.name} · 读写权限` }}</h2>
          <p v-if="!isManagers" class="mt-2 text-xs text-slate-500">{{ (policy?.kind || target?.kind) === 'main' ? '默认主干' : '默认资料夹' }} · {{ (policy?.materialArea || target?.materialArea) === 'production' ? '生产资料' : '开发资料' }} · 关联 {{ target?.productCount ?? 0 }} 个产品</p>
        </div>
        <button type="button" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100" aria-label="关闭权限弹窗" :disabled="saving" @click="emit('close')"><X :size="18" /></button>
      </header>
      <div class="min-h-0 flex-1 overflow-auto p-4">
        <p v-if="loading" role="status" class="py-8 text-center text-slate-500">正在加载最新权限配置…</p>
        <template v-else-if="policy">
          <p class="mb-4 text-xs leading-5 text-slate-500">{{ isManagers ? '平台系统管理员和现有统一主干权限管理员均可维护此名单；可移除自己或清空。清空后由平台系统管理员重新指定。管理身份不自动获得内容读写权限。' : '分别配置读取和写入人员，写入包含读取。此名单统一作用于关联产品，管理身份和原 App 角色不自动获得内容权限。' }}</p>
          <div class="grid gap-3" :class="isManagers ? '' : 'grid-cols-2'">
            <PermissionEmployeeSources v-for="field in fields" :key="field" :label="labels[field]" :employees="employees" :ids="draft[field]" :disabled="!canEdit || busy" @add="pickerField = field" @remove="remove(field, $event)" />
          </div>
          <p v-if="!canEdit" class="mt-3 text-xs text-slate-500">当前为只读，编辑能力以服务端返回为准。</p>
          <p v-if="dirty" role="status" class="mt-3 text-xs text-amber-700">有未保存的权限修改</p>
          <h3 class="mb-2 mt-5 font-medium text-slate-800">生效人员（{{ members.length }} 人）</h3>
          <table class="w-full table-fixed text-left text-sm" aria-label="生效人员"><thead class="bg-slate-50 text-xs text-slate-500"><tr><th scope="col" class="p-3">人员</th><th scope="col" class="p-3">部门</th><th scope="col" class="p-3">生效权限与来源</th></tr></thead>
            <tbody><tr v-for="member in members" :key="member.id"><td class="break-words border-b border-slate-100 p-3"><span class="font-medium">{{ member.name }}</span><small class="block text-slate-400">{{ member.id }}</small></td><td class="break-words border-b border-slate-100 p-3">{{ member.departments }}</td><td class="break-words border-b border-slate-100 p-3">{{ member.source }}</td></tr></tbody>
          </table><p v-if="!members.length" role="status" class="py-8 text-center text-slate-400">暂无生效人员</p>
        </template>
      </div>
      <div v-if="error" role="alert" class="mx-4 mb-3 rounded-md bg-red-50 p-3 text-red-700">{{ error }} <button v-if="!saving" type="button" class="ml-2 underline" @click="reload">{{ policy ? '重新加载' : '重试' }}</button></div>
      <footer class="flex shrink-0 justify-end gap-2 border-t border-slate-100 p-4">
        <button type="button" :class="secondary" :disabled="saving" @click="emit('close')">{{ canEdit ? '取消' : '关闭' }}</button>
        <button v-if="canEdit" type="submit" :class="primary" :disabled="!dirty || busy || conflicted">{{ saving ? '保存中…' : '保存' }}</button>
      </footer>
    </form>
  </DevManagementDetailDrawer>
  <PermissionEmployeePicker :open="Boolean(pickerField) && active && Boolean(target)" :z-index="180" :disabled="busy || !canEdit" :employees="employees" :selected="draft[pickerField] || []" :label="`添加${labels[pickerField] || '人员'}`" @toggle="toggle" @close="pickerField = ''" />
</template>
