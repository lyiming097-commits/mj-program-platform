<script setup>
import { nextTick, onBeforeUnmount, ref, watch } from 'vue';
import IterationModal from './iteration/IterationModal.vue';

const props = defineProps({ projectId: String, identityKey: String, revision: Number, enabled: Boolean, canManage: Boolean, disabled: Boolean, suspended: Boolean, api: Object });
const emit = defineEmits(['saved', 'busy-change', 'open-change', 'permission-change']);
const pending = ref(null), trigger = ref(null), busy = ref(false), permitted = ref(props.canManage);
const cancelButton = ref(null), reloadButton = ref(null), confirmButton = ref(null);
const error = ref(''), status = ref(''), conflict = ref(false), alreadyApplied = ref(false);
const permissionError = '项目维护权限已失效，当前操作已保留。';
let generation = 0;
let fallbackFocus = null;
watch(busy, value => emit('busy-change', value), { flush: 'sync' });
watch(() => !!pending.value, value => emit('open-change', value), { flush: 'sync' });
watch(() => props.canManage, value => {
  permitted.value = value;
  if (!value && pending.value) error.value = permissionError;
});

function discard() {
  generation++;
  pending.value = null;
  busy.value = conflict.value = alreadyApplied.value = false;
  error.value = status.value = '';
}

async function show() {
  if (props.disabled || props.suspended || !permitted.value || busy.value || pending.value || !Number.isInteger(props.revision)) return;
  fallbackFocus = trigger.value?.closest('header')?.querySelector('[role="tab"][aria-selected="true"]');
  const current = generation;
  pending.value = { enabled: !props.enabled, revision: props.revision };
  await nextTick();
  await nextTick();
  if (current === generation) cancelButton.value?.focus({ preventScroll: true });
}

async function restoreFocus() {
  await nextTick();
  const target = trigger.value ?? fallbackFocus;
  if (target?.isConnected && !target.matches(':disabled') && !target.closest('[inert]')) target.focus({ preventScroll: true });
  fallbackFocus = null;
}

function close() {
  if (busy.value || props.suspended) return;
  discard();
  void restoreFocus();
}

watch(() => [props.projectId, props.identityKey], () => {
  fallbackFocus = null;
  permitted.value = props.canManage;
  discard();
}, { flush: 'sync' });

function failed(cause, fallback) {
  const code = Number(cause.status ?? cause.code);
  if ([401, 403, 404].includes(code)) {
    permitted.value = false;
    emit('permission-change');
    return permissionError;
  }
  return cause.message || fallback;
}

async function reload() {
  if (!pending.value || !conflict.value || busy.value || props.suspended || !permitted.value) return;
  const current = generation;
  busy.value = true;
  try {
    const result = await props.api.get(`projects/${props.projectId}/`);
    if (current !== generation) return;
    permitted.value = result.can_manage_proposal_settings === true;
    if (!permitted.value) {
      error.value = permissionError;
      emit('permission-change');
      return;
    }
    if (!Number.isInteger(result.revision) || typeof result.proposal_enabled !== 'boolean') {
      error.value = '无法确认项目当前的提议设置，请重新读取。';
      return;
    }
    pending.value.revision = result.revision;
    conflict.value = false;
    error.value = '';
    alreadyApplied.value = result.proposal_enabled === pending.value.enabled;
    status.value = alreadyApplied.value
      ? `项目已${pending.value.enabled ? '开放' : '关闭'}提议，无需重复操作。`
      : '已读取当前设置，请核对后确认。';
    if (alreadyApplied.value) emit('saved', result);
    else emit('permission-change');
  } catch (cause) {
    if (current === generation) error.value = failed(cause, '读取提议设置失败，请重试。');
  } finally {
    if (current === generation) {
      busy.value = false;
      await nextTick();
      if (current === generation) (reloadButton.value ?? cancelButton.value)?.focus({ preventScroll: true });
    }
  }
}

async function save() {
  if (!pending.value || !permitted.value || busy.value || conflict.value || alreadyApplied.value || props.suspended) return;
  const { enabled, revision } = pending.value;
  const current = generation;
  busy.value = true;
  error.value = status.value = '';
  try {
    const result = await props.api.put(`projects/${props.projectId}/proposal-settings/`, { revision, proposal_enabled: enabled });
    if (current !== generation) return;
    emit('saved', result);
    discard();
    void restoreFocus();
  } catch (cause) {
    if (current !== generation) return;
    conflict.value = Number(cause.status ?? cause.code) === 409;
    error.value = conflict.value ? '项目已被其他操作更新，当前操作已保留。请重新读取并核对。' : failed(cause, '保存提议设置失败，请重试。');
  } finally {
    if (current === generation) {
      busy.value = false;
      await nextTick();
      if (current === generation) (reloadButton.value ?? (permitted.value ? confirmButton.value : cancelButton.value))?.focus({ preventScroll: true });
    }
  }
}

onBeforeUnmount(() => { generation++; emit('busy-change', false); emit('open-change', false); });
defineExpose({ discard });
</script>
<template>
  <button v-if="permitted" ref="trigger" class="prototype-button" type="button" aria-haspopup="dialog" :aria-expanded="!!pending" :title="enabled ? '项目已开放提议' : '项目尚未开放提议'" :disabled="disabled || suspended || busy || !!pending || !Number.isInteger(revision)" @click="show">
    {{ enabled ? '关闭提议' : '开放提议' }}
  </button>
  <IterationModal v-if="pending" :title="pending.enabled ? '是否开放提议？' : '是否关闭提议？'" :busy="busy" :suspended="suspended" @close="close">
    <p v-if="!alreadyApplied" class="prototype-help">
      {{ pending.enabled ? '开放后，有权查看项目及对应已发布版本的人员可以提出提议。' : '关闭后，用户将无法新增提议，已有提议仍可继续查看和处理。' }}
    </p>
    <p v-if="status" class="prototype-help" role="status">{{ status }}</p>
    <p v-if="error" class="prototype-error" role="alert">{{ error }}</p>
    <button v-if="conflict && permitted" ref="reloadButton" class="prototype-text-button" type="button" :disabled="busy || suspended" @click="reload">重新读取并核对</button>
    <template #footer="{ close: cancel }">
      <button ref="cancelButton" class="iw-button" type="button" :disabled="busy || suspended" @click="cancel">{{ alreadyApplied ? '关闭' : '取消' }}</button>
      <button v-if="!alreadyApplied" ref="confirmButton" class="iw-button" :class="pending.enabled ? 'primary' : 'danger'" type="button" :disabled="busy || suspended || conflict || !permitted" @click="save">{{ busy ? '处理中…' : pending.enabled ? '确认开放' : '确认关闭' }}</button>
    </template>
  </IterationModal>
</template>
