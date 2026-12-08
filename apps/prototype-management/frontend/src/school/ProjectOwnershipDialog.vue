<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { PlatformDetailDrawer, loginSessionIdentityKey } from '@platform-ui';
import { loadLoginSession, LOGIN_SESSION_CHANGE_EVENT } from '@/session';
import { X } from '@lucide/vue';
import DepartmentField from './DepartmentField.vue';
import VisiblePeopleField from './VisiblePeopleField.vue';
import FieldError from './FieldError.vue';
import { schoolApi, internalApi, departmentNames } from './api';
import IterationModal from './iteration/IterationModal.vue';

const props = defineProps({ id: String, projectType: String, canEdit: Boolean, canManage: Boolean, suspended: Boolean, identityKey: String,
  abovePreview: Boolean, initialProject: Object, returnFocus: Object });
const emit = defineEmits(['close', 'saved', 'committed', 'refreshed', 'invalidated', 'permission-change', 'dirty-change', 'busy-change', 'reload']);
const internal = computed(() => true);
const service = internal.value ? internalApi : schoolApi;
const modal = ref(null);
const item = ref(null), schools = ref([]), loading = ref(true), busy = ref(false), error = ref('');
const fields = ref({}), conflict = ref(false), forbidden = ref(false), unavailable = ref(false), initial = ref('');
const draft = reactive({ school_id: '', department_ids: [], visible_people: [] });
const pending = computed(() => item.value?.setup_state === 'pending');
const title = computed(() => internal.value
  ? props.abovePreview && (pending.value || item.value?.lifecycle_state === 'draft') ? '配置可见范围' : '管理可见范围'
  : '管理归属范围');
const scopeReady = computed(() => item.value?.capabilities?.project_lifecycle === 'v2');
const editable = computed(() => scopeReady.value && item.value?.can_manage_project === true);
const canSave = computed(() => editable.value && (!props.abovePreview || props.initialProject?.can_manage_project === true));
const peopleEditable = computed(() => internal.value && editable.value);
const same = (left, right) => JSON.stringify([...left].sort()) === JSON.stringify([...right].sort());
const signature = () => JSON.stringify([draft.school_id, [...draft.department_ids].sort(), draft.visible_people.map(p => p.platform_user_id).sort()]);
const dirty = computed(() => Boolean(initial.value && signature() !== initial.value));
watch(dirty, value => emit('dirty-change', value), { immediate: true, flush: 'sync' });
watch(() => busy.value || (props.abovePreview && loading.value), value => emit('busy-change', value), { immediate: true, flush: 'sync' });
let generation = 0;
const currentIdentity = () => loginSessionIdentityKey(loadLoginSession());
function current(request, identity) { return request === generation && identity === currentIdentity(); }
function scopeField() { return document.querySelector('#ownership-departments:not(:disabled)'); }
function populate() {
  if (!item.value) return;
  Object.assign(draft, { school_id: item.value.school_id || '', department_ids: item.value.departments?.map(d => d.id) || [], visible_people: (item.value.visible_people || []).map(p => ({ ...p })) });
  initial.value = signature();
}
async function load() {
  const request = ++generation, identity = currentIdentity();
  loading.value = true; error.value = ''; fields.value = {};
  try {
    const data = await service.get(`projects/${props.id}/`);
    if (!current(request, identity)) return;
    if (data.deleted_at) throw Object.assign(new Error('项目不属于当前列表或已移入回收站。'), { status: 404 });
    const directory = !internal.value && data.setup_state === 'pending' && props.canEdit ? await service.get('schools/') : [];
    if (!current(request, identity)) return;
    item.value = data; schools.value = directory; populate();
    conflict.value = forbidden.value = unavailable.value = false;
    if (props.abovePreview) emit('refreshed', data);
    loading.value = false;
    await nextTick();
    if (current(request, identity)) scopeField()?.focus({ preventScroll: true });
  } catch (reason) {
    if (!current(request, identity)) return;
    error.value = reason.message;
    unavailable.value = [401, 403, 404].includes(Number(reason.status || reason.code));
    if (unavailable.value) {
      item.value = null;
      initial.value = '';
      if (props.abovePreview) emit('invalidated', error.value);
    }
  } finally { if (current(request, identity)) loading.value = false; }
}
function reload() {
  if (props.abovePreview) modal.value?.leave(() => void load());
  else emit('reload');
}
async function save() {
  if (!canSave.value || busy.value || loading.value || props.suspended || conflict.value || forbidden.value || !dirty.value) return;
  fields.value = {}; error.value = '';
  if (!draft.department_ids.length && !draft.visible_people.length) {
    fields.value = { [internal.value ? 'department_ids' : 'school_id']: [internal.value ? '请至少选择一个可见部门或一名可见人员。' : '请选择已启用的学校。'] };
    await nextTick(); document.querySelector('[aria-invalid="true"]')?.focus(); return;
  }
  const payload = { revision: item.value.revision };
  if (!internal.value && draft.school_id !== (item.value.school_id || '')) payload.school_id = draft.school_id;
  if (internal.value && !same(draft.department_ids, item.value.departments?.map(d => d.id) || [])) payload.department_ids = [...draft.department_ids];
  if (peopleEditable.value && !same(draft.visible_people.map(p => p.platform_user_id), item.value.visible_people?.map(p => p.platform_user_id) || [])) payload.visible_platform_user_ids = draft.visible_people.map(p => p.platform_user_id);
  const request = generation, identity = currentIdentity();
  busy.value = true;
  try {
    const result = await service.patch(`projects/${props.id}/`, payload);
    if (!current(request, identity)) return;
    initial.value = signature(); busy.value = false;
    if (props.abovePreview) emit('committed', result);
    else emit('saved', Boolean(result.access_lost), item.value.lifecycle_state === 'draft' && result.lifecycle_state === 'active');
  } catch (reason) {
    if (!current(request, identity)) return;
    error.value = reason.message; fields.value = reason.data?.fields || {};
    const status = Number(reason.status || reason.code);
    conflict.value = status === 409;
    forbidden.value = [401, 403, 404].includes(status);
    if (forbidden.value && props.abovePreview) emit('permission-change');
  } finally { if (current(request, identity)) busy.value = false; }
}
function identityChanged() {
  if (currentIdentity() === sessionIdentity) return;
  generation++; item.value = null; initial.value = ''; busy.value = false; emit('close');
}
const sessionIdentity = currentIdentity();
window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, identityChanged);
watch(() => props.identityKey, () => { generation++; item.value = null; initial.value = ''; busy.value = false; emit('close'); }, { flush: 'sync' });
watch(() => props.id, id => {
  if (props.abovePreview && props.initialProject?.id === id) {
    item.value = props.initialProject;
    populate();
    loading.value = false;
  } else void load();
}, { immediate: true });
defineExpose({ discard: populate, reload: load });
onBeforeUnmount(() => { generation++; window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, identityChanged); emit('dirty-change', false); emit('busy-change', false); });
</script>

<template>
  <component :is="abovePreview ? IterationModal : PlatformDetailDrawer" ref="modal"
    v-bind="abovePreview ? { title, busy: busy || loading, dirty, returnFocus, initialFocus: scopeField } :
      { open: true, labelledBy: 'project-ownership-title', closeOnBackdrop: !busy, closeOnEscape: !busy }"
    :suspended="suspended" @close="emit('close')">
    <header v-if="!abovePreview" class="prototype-drawer-header" data-project-ownership data-prototype-dialog="compact"><div class="prototype-drawer-title"><div><h2 id="project-ownership-title">{{ title }}</h2><p v-if="item">{{ item.name }}</p></div></div><button type="button" class="prototype-icon-button" :aria-label="internal ? '关闭可见范围' : '关闭归属范围'" :disabled="busy" @click="emit('close')"><X :size="18"/></button></header>
    <div :class="!abovePreview && 'prototype-drawer-body ownership-body'" :inert="busy || undefined">
      <p v-if="loading" role="status">{{ internal ? '正在加载可见范围…' : '正在加载项目归属…' }}</p>
      <template v-else-if="item">
        <p v-if="!scopeReady && item.can_manage_project" class="prototype-help ownership-notice" role="status">可见范围的新保存规则等待后端更新。</p>
        <form id="project-ownership-form" class="ownership-fields" :data-people-menu-above="abovePreview || undefined" @submit.prevent="save">
          <div class="prototype-field">
            <label for="ownership-departments">可见部门</label>
            <DepartmentField :project-id="id" v-if="editable" v-model="draft.department_ids" input-id="ownership-departments" label="可见部门" :required="false" described-by="school-error-department_ids school-error-department_id" :selected-departments="item.departments || []" :disabled="busy || conflict || forbidden || !canSave" :invalid="Boolean(fields.department_ids || fields.department_id)"/>
            <p v-else>{{ pending ? '待设置可见范围' : departmentNames(item) }}</p>
            <FieldError :errors="fields" field="department_ids"/><FieldError :errors="fields" field="department_id"/>
          </div>
          <div class="prototype-field">
            <label for="ownership-people">指定人员</label>
            <VisiblePeopleField :project-id="id" v-if="peopleEditable" v-model="draft.visible_people" input-id="ownership-people" described-by="ownership-visibility-help school-error-visible_platform_user_ids" :disabled="busy || conflict || forbidden || !canSave" :invalid="Boolean(fields.visible_platform_user_ids)"/>
            <p v-else>{{ item.visible_people?.map(p => p.name + (p.active ? '' : '（已停用）')).join('、') || '未添加' }}</p>
            <FieldError :errors="fields" field="visible_platform_user_ids"/>
            <small id="ownership-visibility-help" class="prototype-muted">部门或人员至少选择一项，可仅选择人员。所选部门及其下级部门成员与指定人员均可查看，管理员仍可查看全部项目；移除个人授权后，符合部门范围的人员仍可查看。项目负责人和应用管理员可调整指定人员。</small>
          </div>
          <p v-if="!item.can_manage_project && (internal || pending)" class="prototype-muted">{{ internal ? '当前账号无权调整此项目的可见范围。' : '当前账号无权调整此项目的归属范围。' }}</p>
        </form>
      </template>
      <p v-if="error" class="prototype-error" role="alert">{{ error }} <button v-if="!loading" type="button" class="prototype-button" :disabled="busy" @click="reload">{{ conflict || forbidden ? '重新加载并核对' : '重试' }}</button></p>
      <p v-if="abovePreview && editable && item?.lifecycle_state === 'draft'" class="prototype-help">保存后，所选部门和指定人员将获得项目查看权限，项目会移出草稿箱。Git 仓库可稍后配置。</p>
    </div>
    <footer v-if="!abovePreview" class="prototype-drawer-footer ownership-footer">
      <button type="button" class="prototype-button" :disabled="busy" @click="unavailable ? emit('invalidated') : emit('close')">{{ editable ? '取消' : unavailable ? '返回列表' : '关闭' }}</button>
      <p v-if="editable && item?.lifecycle_state === 'draft'" class="prototype-help">保存后，所选部门和指定人员将获得项目查看权限，项目会移出草稿箱。Git 仓库可稍后配置。</p>
        <button v-if="editable" type="submit" form="project-ownership-form" class="prototype-button primary" :disabled="busy || loading || conflict || forbidden || !dirty">{{ busy ? '保存中…' : '保存' }}</button>
    </footer>
    <template #footer="{ close }">
      <button type="button" class="prototype-button" :disabled="busy || loading" @click="close">取消</button>
      <button v-if="editable" type="submit" form="project-ownership-form" class="prototype-button primary"
        :disabled="busy || loading || conflict || forbidden || !dirty || !canSave">{{ busy ? '保存中…' : '保存' }}</button>
    </template>
  </component>
</template>

<style>
  .ownership-body { padding: 20px; }
</style>
<style scoped>
  .ownership-fields { display: grid; gap: 20px; }
.ownership-fields p { margin: 0; overflow-wrap: anywhere; }
.ownership-notice { margin: 0 0 20px; }
.ownership-footer { justify-content: flex-end; }
</style>
