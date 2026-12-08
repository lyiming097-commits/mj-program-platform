<script setup>
import { computed, onBeforeUnmount, ref, useId, watch } from 'vue';
import { taskApi } from '@/taskApi';
import { externalTaskActions, externalTaskEditableFields } from '@/taskExternalSync';
import { openExternalTaskLocation } from '@/taskExternalNavigation';
import ExampleDetailEditPicker from './examples/ExampleDetailEditPicker.vue';
import ExampleDateField from './examples/ExampleDateField.vue';
const props = defineProps({ task: Object, disabled: Boolean, people: { type: Array, default: () => [] } });
const emit = defineEmits(['updated', 'busy-change', 'dirty-change']);
const busy = ref(false), error = ref(''), pending = ref([]), checked = ref(false), now = ref(Date.now());
const editorId = useId(), editing = ref(false), draft = ref({}), original = ref({});
let editVersion = null;
const labels = { complete: '完成', terminate: '终止', reopen: '重启' };
const actions = computed(() => externalTaskActions(props.task, now.value));
const fields = computed(() => externalTaskEditableFields(props.task, now.value));
const dirty = computed(() => editing.value && JSON.stringify(draft.value) !== JSON.stringify(original.value));
const blocked = computed(() => props.disabled || busy.value || !checked.value || pending.value.length > 0);
const canLocate = computed(() => props.task?.external?.capabilities?.canLocate === true
  && Date.parse(props.task.external.accessExpiresAt) > now.value);
let generation = 0, disposed = false, attempt = null;
let locationController = null;
const envelope = value => value?.data ? { ...value, ...value.data } : value;
const peopleOptions = computed(() => {
  const options = props.people.map(person => ({ value: String(person.id), label: person.name || String(person.id), type: 'employee' }));
  if (original.value.assignee && !options.some(person => person.value === original.value.assignee)) {
    options.unshift({ value: original.value.assignee, label: props.task.assigneeUserName || original.value.assignee, type: 'employee' });
  }
  return options;
});
function beginEdit() {
  if (blocked.value || !fields.value.length) return;
  original.value = { title: props.task.content || props.task.title || '', assignee: props.task.assigneeUserId || props.task.assignees?.[0]?.userId || '',
    startDate: props.task.startDate || '', dueDate: props.task.requiredCompletionDate || props.task.estimatedCompletionDate || '' };
  draft.value = { ...original.value }; editVersion = props.task.external.sourceVersion;
  editing.value = true; error.value = '';
}
function saveFields() {
  if (blocked.value || !dirty.value) return;
  const changed = Object.keys(draft.value).filter(field => draft.value[field] !== original.value[field]);
  if (changed.some(field => !fields.value.includes(field))) { error.value = '来源修改权限已变化，请刷新后重试'; return; }
  if (!draft.value.title.trim()) { error.value = '请输入任务标题'; return; }
  if (draft.value.startDate && draft.value.dueDate && draft.value.startDate > draft.value.dueDate) {
    error.value = '开始日期不能晚于要求完成日期'; return;
  }
  const updates = Object.fromEntries(changed.map(field => [field, field === 'assignee'
    ? (draft.value.assignee ? { userId: draft.value.assignee, name: peopleOptions.value.find(person => person.value === draft.value.assignee)?.label || draft.value.assignee } : null)
    : field === 'title' ? draft.value.title.trim() : (draft.value[field] || null)]));
  void execute('update', updates, editVersion);
}
async function readPending() {
  const read = ++generation;
  checked.value = false;
  try {
    const result = envelope(await taskApi.getExternalOperations(props.task.id));
    if (disposed || read !== generation) return;
    if (!Array.isArray(result?.items)) throw new Error('来源操作记录返回格式错误');
    pending.value = result.items; checked.value = true;
  } catch (reason) { if (!disposed && read === generation) error.value = reason?.message || '无法核对来源操作'; }
}
async function execute(action, fieldsToUpdate, expectedVersion = props.task.external.sourceVersion) {
  if (blocked.value || (action === 'update' ? !fields.value.length : editing.value || !actions.value.includes(action))) return;
  const read = generation, taskId = props.task.id;
  // The same attempt survives transport failure. Never manufacture a new ID
  // while the outcome of the first request is unknown.
  attempt ||= { operationId: crypto.randomUUID(), expectedVersion, command: action === 'update' ? { action, fields: fieldsToUpdate } : { action } };
  busy.value = true; error.value = '';
  try {
    const result = envelope(await taskApi.executeExternalTask(taskId, attempt));
    if (disposed || read !== generation) return;
    handleResult(result);
  } catch (reason) {
    if (disposed || read !== generation) return;
    if (knownCommandRejection(reason)) return;
    pending.value = [{ operationId: attempt.operationId, state: 'pending' }];
    error.value = reason?.message || '操作结果尚未确认，请核对结果';
  } finally { if (!disposed && read === generation) busy.value = false; }
}
function knownCommandRejection(reason) {
  // These failures happen before a new durable command is dispatched. In
  // particular lookup may revoke visibility: there is no receipt to poll then.
  if (!['EXTERNAL_ACTION_FORBIDDEN', 'EXTERNAL_VERSION_CONFLICT', 'INVALID_EXTERNAL_COMMAND', 'TASK_NOT_FOUND'].includes(reason?.code)) return false;
  attempt = null; pending.value = []; error.value = reason.message;
  busy.value = false; emit('updated'); return true;
}
function handleResult(result) {
  if (!['pending', 'succeeded', 'rejected'].includes(result?.state)) throw new Error('来源操作回执无效');
  if (result.state === 'pending') { pending.value = [result]; return; }
  if (result.state === 'succeeded') editing.value = false;
  attempt = null; pending.value = [];
  busy.value = false;
  if (result.state === 'rejected') error.value = `来源系统未允许此操作${result.code ? `（${result.code}）` : ''}`;
  emit('updated');
  void readPending();
}
async function refreshResult() {
  if (busy.value || props.disabled) return;
  if (!pending.value.length) { await readPending(); return; }
  const read = generation;
  busy.value = true; error.value = '';
  try {
    const result = envelope(await taskApi.refreshExternalOperation(pending.value[0].operationId));
    if (!disposed && read === generation) handleResult(result);
  } catch (reason) {
    if (disposed || read !== generation) return;
    if (reason?.code === 'OPERATION_NOT_FOUND' && attempt) {
      // The first request may not have reached the task server. Retry that
      // identical command ID; the source remains the idempotency authority.
      try {
        const result = envelope(await taskApi.executeExternalTask(props.task.id, attempt));
        if (!disposed && read === generation) handleResult(result);
      }
      catch (retry) {
        if (!disposed && read === generation && !knownCommandRejection(retry)) error.value = retry?.message || '仍无法确认操作结果';
      }
    } else error.value = reason?.message || '仍无法确认操作结果';
  } finally { if (!disposed && read === generation) busy.value = false; }
}
async function locate() {
  if (busy.value || props.disabled || !canLocate.value) return;
  const read = generation;
  busy.value = true; error.value = '';
  try {
    const location = envelope(await taskApi.locateExternalTask(props.task.id));
    if (!disposed && read === generation) {
      locationController = new AbortController();
      await openExternalTaskLocation({ appId: location.appId, locateId: location.locateId }, { signal: locationController.signal });
    }
  } catch (reason) { if (!disposed && read === generation) error.value = reason?.message || '来源位置暂不可用'; }
  finally { if (!disposed && read === generation) busy.value = false; }
}
watch(busy, value => emit('busy-change', value));
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(() => props.task?.id, () => { attempt = null; editing.value = false; busy.value = false; pending.value = []; error.value = ''; void readPending(); }, { immediate: true });
const timer = setInterval(() => { now.value = Date.now(); }, 1000);
onBeforeUnmount(() => { disposed = true; generation++; locationController?.abort(); clearInterval(timer); emit('busy-change', false); emit('dirty-change', false); });
defineExpose({ discardDraft: () => { editing.value = false; } });
</script>

<template>
  <div class="external-task-actions" role="group" aria-label="来源系统操作" data-ai-surface="task.external.actions">
    <span class="external-task-source">{{ task.external?.sourceName || '外部任务' }}</span>
    <button v-if="canLocate" type="button" class="mvp-button" :disabled="busy || disabled" @click="locate">打开来源</button>
    <button v-for="action in actions" :key="action" type="button" class="mvp-button" :disabled="blocked || editing" @click="execute(action)">{{ labels[action] }}</button>
    <button v-if="fields.length && !editing" type="button" class="mvp-button" :disabled="blocked" @click="beginEdit">修改任务</button>
    <template v-if="pending.length"><span role="status">操作结果待核对</span><button type="button" class="mvp-button" :disabled="busy || disabled" @click="refreshResult">核对结果</button></template>
    <button v-else-if="!checked" type="button" class="mvp-button" :disabled="busy || disabled" @click="readPending">重新读取</button>
    <form v-if="editing" class="external-task-editor" aria-label="来源任务字段" @submit.prevent="saveFields">
      <div v-if="fields.includes('title')" class="mvp-field external-task-title">
        <label :for="`${editorId}-title`">任务标题</label>
        <input :id="`${editorId}-title`" v-model="draft.title" class="mvp-input" maxlength="2000" :disabled="blocked" required />
      </div>
      <div v-if="fields.includes('assignee')" class="mvp-field">
        <label :for="`${editorId}-assignee`">负责人</label>
        <ExampleDetailEditPicker v-model="draft.assignee" :input-id="`${editorId}-assignee`" :options="peopleOptions"
          compact :disabled="blocked" aria-label="来源任务负责人" placeholder="未分配" search-placeholder="搜索负责人" />
      </div>
      <div v-for="field in ['startDate', 'dueDate'].filter(item => fields.includes(item))" :key="field" class="mvp-field">
        <label :for="`${editorId}-${field}`">{{ field === 'startDate' ? '开始日期' : '要求完成日期' }}</label>
        <ExampleDateField :id="`${editorId}-${field}`" v-model="draft[field]" :name="field" type="date" :disabled="blocked" />
      </div>
      <div class="external-task-editor-actions">
        <button type="submit" class="mvp-button primary" :disabled="blocked || !dirty || !fields.length">提交修改</button>
        <button type="button" class="mvp-button" :disabled="busy || pending.length > 0" @click="editing = false">取消</button>
      </div>
    </form>
    <p v-if="error" class="external-task-error" role="alert">{{ error }}</p>
  </div>
</template>

<style scoped src="./task-form-controls.css"></style>
<style scoped>
.external-task-actions { display:flex; flex-wrap:wrap; align-items:center; gap:8px; font-size:12px; }
.external-task-source { color:var(--mvp-muted, #64748b); }
.external-task-error { flex-basis:100%; margin:0; color:var(--task-danger, #b91c1c); }
.external-task-editor { flex-basis:100%; display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:12px; }
.external-task-title,.external-task-editor-actions { grid-column:1/-1; }
.external-task-editor-actions { display:flex; justify-content:center; gap:8px; }
</style>
