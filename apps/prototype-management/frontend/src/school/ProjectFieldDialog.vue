<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue';
import { PlatformSearchSelect, loginSessionIdentityKey } from '@platform-ui';
import { loadLoginSession, LOGIN_SESSION_CHANGE_EVENT } from '@/session';
import { schoolApi, projectStatuses } from './api';
import FieldError from './FieldError.vue';
import MultiEmployeeField from './MultiEmployeeField.vue';
import CollaboratorField from './iteration/CollaboratorField.vue';
import IterationModal from './iteration/IterationModal.vue';

const props = defineProps({
  field: { type: String, required: true },
  project: { type: Object, required: true },
  service: { type: Object, required: true },
  identityKey: String,
  suspended: Boolean,
  returnFocus: Object,
});
const emit = defineEmits(['close', 'saved', 'refreshed', 'dirty-change', 'busy-change', 'invalidated']);
const fieldTitles = {
  name: '编辑项目名称',
  status: '编辑项目阶段',
  owners: '编辑负责人',
  collaborators: '编辑协作者',
  description: '编辑需求说明',
  remarks: '编辑备注',
};
const title = fieldTitles[props.field];
const projectId = props.project.id;
const initialIdentity = loginSessionIdentityKey(loadLoginSession());
const id = useId();
const modal = ref(null);
const fields = ref({});
const error = ref('');
const busy = ref(false);
const conflict = ref(false);
const forbidden = ref(false);
const revision = ref(props.project.revision);
const draft = ref(readField(props.project));

function readField(project) {
  switch (props.field) {
    case 'owners': {
      const owners = project.owners?.length ? project.owners : project.owner_id ? [{
        id: project.owner_id, name: project.owner_name, platform_user_id: project.owner_platform_user_id,
      }] : [];
      return owners.map(person => ({ ...person }));
    }
    case 'collaborators': return (project.collaborators || []).map(person => ({
      userId: person.user_id, name: person.name, active: person.active,
    }));
    default: return project[props.field] || '';
  }
}
function signature() {
  switch (props.field) {
    case 'owners': return JSON.stringify(draft.value.map(person => person.platform_user_id ? `platform:${person.platform_user_id}` : person.id).sort());
    case 'collaborators': return JSON.stringify(draft.value.map(person => person.userId).sort());
    default: return draft.value;
  }
}
const initial = ref(signature());
const dirty = computed(() => signature() !== initial.value);
const locked = computed(() => busy.value || conflict.value || forbidden.value || props.suspended || !canWrite(props.project));
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(busy, value => emit('busy-change', value), { flush: 'sync' });

let mounted = true;
function current() {
  return mounted && props.project.id === projectId && loginSessionIdentityKey(loadLoginSession()) === initialIdentity;
}
function identityChanged() { if (!current()) emit('close'); }
window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, identityChanged);
watch(() => props.identityKey, () => emit('close'));
onBeforeUnmount(() => {
  mounted = false;
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, identityChanged);
  emit('dirty-change', false);
  emit('busy-change', false);
});

function firstField() {
  return document.getElementById(`${id}-form`)?.querySelector('input:not(:disabled),textarea:not(:disabled),button[role="combobox"]:not(:disabled)') || null;
}
function permissionLost() {
  forbidden.value = true;
  error.value = '当前账号不再拥有此项编辑权限。';
  emit('invalidated');
}
function canWrite(data) {
  if (data.deleted_at) return false;
  if (props.field === 'collaborators') return data.can_manage_collaborators === true && Array.isArray(data.collaborators);
  return data.can_manage_project === true;
}
function validate() {
  if (props.field === 'name' && !draft.value.trim()) {
    return { name: ['请输入项目名称。'] };
  }
  if (props.field === 'owners' && !draft.value.length) {
    return { owner_ids: ['请至少选择一名负责人。'] };
  }
  if (props.field === 'status' && !draft.value) {
    return { status: ['请选择项目阶段。'] };
  }
  return {};
}
function projectUpdate() {
  if (props.field === 'owners') {
    return {
      revision: revision.value,
      owner_ids: draft.value.filter(person => !person.platform_user_id).map(person => person.id),
      owner_platform_user_ids: draft.value.filter(person => person.platform_user_id).map(person => person.platform_user_id),
    };
  }
  return { revision: revision.value, [props.field]: draft.value };
}
function handleError(reason) {
  const status = Number(reason.status || reason.code);
  error.value = reason.message || '操作失败，请重试。';
  fields.value = reason.data?.fields || {};
  conflict.value = status === 409 || conflict.value;
  if ([401, 403, 404].includes(status)) {
    forbidden.value = true;
    emit('invalidated', error.value);
  }
}

async function save() {
  if (locked.value || !dirty.value || !current()) return;
  fields.value = validate();
  error.value = '';
  if (Object.keys(fields.value).length) {
    await nextTick();
    firstField()?.focus();
    return;
  }
  const editedField = props.field;
  busy.value = true;
  try {
    const updated = editedField === 'collaborators'
      ? await props.service.saveMembers(revision.value, draft.value)
      : await schoolApi.patch(`projects/${projectId}/`, projectUpdate());
    if (!current()) return;
    if (editedField === 'collaborators') {
      emit('saved', {
        ...props.project, revision: updated.revision,
        collaborators: updated.members.map(person => ({
          user_id: person.userId, name: person.name, active: person.active,
        })),
      }, editedField);
    } else emit('saved', updated, editedField);
  } catch (reason) {
    if (current()) handleError(reason);
  } finally {
    if (current()) busy.value = false;
  }
}

async function reload() {
  if (busy.value || props.suspended || !current()) return;
  busy.value = true;
  try {
    const fresh = await schoolApi.get(`projects/${projectId}/`);
    if (!current()) return;
    emit('refreshed', fresh);
    if (!canWrite(fresh)) { permissionLost(); return; }
    revision.value = fresh.revision;
    draft.value = readField(fresh);
    initial.value = signature();
    conflict.value = forbidden.value = false;
    error.value = '';
    fields.value = {};
  } catch (reason) {
    if (current()) handleError(reason);
  } finally {
    if (current()) busy.value = false;
  }
  await nextTick();
  if (current()) firstField()?.focus({ preventScroll: true });
}
function reloadAfterConfirm() { modal.value?.leave(() => void reload()); }
</script>

<template>
  <IterationModal ref="modal" :title="title" :busy="busy" :dirty="dirty" :suspended="suspended" :initial-focus="firstField"
    :return-focus="returnFocus" @close="emit('close')">
    <form :id="`${id}-form`" class="project-field-form" data-people-menu-above novalidate @submit.prevent="save">
      <div v-if="field === 'name'" class="prototype-field">
        <label :for="`${id}-text`">项目名称</label>
        <input :id="`${id}-text`" v-model="draft" maxlength="200" required
          :disabled="locked" :aria-invalid="Boolean(fields.name)" :aria-describedby="fields.name ? 'school-error-name' : undefined"/>
        <FieldError :errors="fields" field="name"/>
      </div>
      <div v-else-if="field === 'status'" class="prototype-field">
        <label :for="`${id}-status`">项目阶段</label>
        <PlatformSearchSelect v-model="draft" :input-id="`${id}-status`"
          aria-label="项目阶段" :options="projectStatuses" :disabled="locked" :invalid="Boolean(fields.status)"/>
        <FieldError :errors="fields" field="status"/>
      </div>
      <div v-else-if="field === 'owners'" class="prototype-field">
        <label :for="`${id}-owner`">负责人</label>
        <MultiEmployeeField :project-id="projectId" v-model="draft"
          :input-id="`${id}-owner`" :disabled="locked" :invalid="Boolean(fields.owner_platform_user_ids || fields.owner_ids)"/>
        <FieldError :errors="fields" field="owner_platform_user_ids"/>
        <FieldError :errors="fields" field="owner_ids"/>
      </div>
      <div v-else-if="field === 'collaborators'" class="prototype-field">
        <label :for="`${id}-collaborators`">协作者</label>
        <CollaboratorField v-model="draft" :input-id="`${id}-collaborators`"
          :service="service" :disabled="locked" :invalid="Boolean(fields.collaborators || fields.members)"
          @permission-lost="permissionLost"/>
        <FieldError :errors="fields" field="members"/>
        <FieldError :errors="fields" field="collaborators"/>
      </div>
      <div v-else-if="field === 'description'" class="prototype-field">
        <label :for="`${id}-text`">需求说明</label>
        <textarea :id="`${id}-text`" v-model="draft" rows="6" maxlength="10000"
          :disabled="locked" :aria-invalid="Boolean(fields.description)" :aria-describedby="fields.description ? 'school-error-description' : undefined"/>
        <FieldError :errors="fields" field="description"/>
      </div>
      <div v-else-if="field === 'remarks'" class="prototype-field">
        <label :for="`${id}-text`">备注</label>
        <textarea :id="`${id}-text`" v-model="draft" rows="4" maxlength="4000"
          :disabled="locked" :aria-invalid="Boolean(fields.remarks)" :aria-describedby="fields.remarks ? 'school-error-remarks' : undefined"/>
        <FieldError :errors="fields" field="remarks"/>
      </div>
    </form>
    <p v-if="error" class="prototype-error" role="alert">{{ error }}</p>
    <button v-if="conflict || forbidden" type="button" class="prototype-button"
      :disabled="busy || suspended" @click="reloadAfterConfirm">重新加载并核对</button>
    <template #footer="{ close }">
      <button type="button" class="prototype-button" :disabled="busy" @click="close">取消</button>
      <button type="submit" class="prototype-button primary" :form="`${id}-form`" :disabled="locked || !dirty">
        {{ busy ? '保存中…' : '保存' }}
      </button>
    </template>
  </IterationModal>
</template>

<style scoped>
.project-field-form { display: grid; gap: var(--mj-space-4, 16px); }
.project-field-form .prototype-field { margin: 0; }
.project-field-form textarea { resize: vertical; }
</style>
