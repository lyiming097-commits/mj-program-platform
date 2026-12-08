<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { watch } from 'vue';
import { useTaskOperationAutosave } from '../../composables/useTaskOperationAutosave.js';

const props = defineProps({
  task: { type: Object, required: true },
  node: { type: Object, required: true },
  writable: Boolean,
  command: { type: Function, default: null },
  autoSave: Boolean,
  suspended: Boolean,
  requestLeave: Function,
  title: { type: String, default: '节点操作' },
});
const emit = defineEmits(['reload', 'error', 'dirty-change']);
const { operations, saving, dirty, editable, update, retry, discard, status } = useTaskOperationAutosave(props, {
  saved: () => emit('reload'),
});
watch(dirty, value => emit('dirty-change', value), { immediate: true, flush: 'sync' });
defineExpose({ discard });

const statusLabels = { pending: '待处理', processing: '处理中', completed: '已完成', blocked: '受阻' };
function display(value) {
  if (value === null || value === undefined || value === '') return '待回传';
  if (typeof value === 'object') return value.name || value.label || JSON.stringify(value);
  return String(value);
}
function reload() {
  const action = () => { discard(); emit('reload'); };
  if (props.requestLeave) props.requestLeave(action);
  else action();
}
</script>

<template>
  <section class="pm-info-section pm-operation-list-section" aria-label="节点操作">
    <div class="pm-section-heading">
      <div><h3>{{ title }}</h3><p class="pm-muted">{{ autoSave ? '状态修改后自动保存，说明停止输入或离开输入框后自动保存。' : '操作内容、负责人、结果/对象、状态和说明。' }}</p></div>
    </div>
    <div class="pm-operation-list-desktop">
      <article v-for="operation in operations" :key="operation.operationKey" class="pm-operation-item" :data-operation-id="operation.operationKey" :aria-busy="operation.saving">
        <div class="pm-operation-item-heading">
          <h4>{{ operation.operation }}</h4>
          <label><span>状态</span><ProcurementDisabledHint :disabled="!editable" reason="当前节点操作仅供查看，不能编辑。"><select v-validation-field="{ key: ['operations',operations.indexOf(operation),'status'].join('.'), value: operation.status, identity: operation }" v-model="operation.status" :disabled="!editable" :aria-label="`${operation.operation}状态`" @change="update(operation, true)">
            <option v-for="(label, value) in statusLabels" :key="value" :value="value">{{ label }}</option>
          </select></ProcurementDisabledHint></label>
        </div>
        <dl class="pm-operation-values">
          <div><dt>负责人</dt><dd>{{ display(operation.owner) }}</dd></div>
          <div><dt>结果/对象</dt><dd>{{ display(operation.result) }}</dd></div>
        </dl>
        <label class="pm-operation-note"><span>说明</span><ProcurementDisabledHint :disabled="!editable" reason="当前节点操作仅供查看，不能编辑。"><textarea v-validation-field="{ key: ['operations',operations.indexOf(operation),'note'].join('.'), value: operation.note, identity: operation }" v-model="operation.note" rows="2" :disabled="!editable" :aria-label="`${operation.operation}说明`" placeholder="补充说明" @input="update(operation)" @blur="update(operation, true)" /></ProcurementDisabledHint></label>
        <div class="pm-operation-actions">
          <span v-if="autoSave && status(operation)" class="pm-muted pm-operation-save-status" role="status">{{ status(operation) }}</span>
          <ProcurementDisabledHint v-if="!autoSave" :disabled="!editable || !writable || Boolean(saving)" :reason="(!editable) ? ('当前节点操作仅供查看，不能编辑。') : (!writable) ? (readOnlyReason()) : (Boolean(saving)) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button pm-small" :disabled="!editable || !writable || Boolean(saving)" @click="retry(operation)">{{ saving === operation.operationKey ? '保存中…' : '保存' }}</button></ProcurementDisabledHint>
          <ProcurementDisabledHint v-if="operation.error && !operation.conflict && autoSave" :disabled="!writable || Boolean(saving)" :reason="(!writable) ? (readOnlyReason()) : (Boolean(saving)) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button pm-small" :disabled="!writable || Boolean(saving)" @click="retry(operation)">重试保存</button></ProcurementDisabledHint>
          <ProcurementDisabledHint v-if="operation.conflict" :disabled="!writable || Boolean(saving)" :reason="(!writable) ? (readOnlyReason()) : (Boolean(saving)) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button pm-small" :disabled="!writable || Boolean(saving)" @click="reload">重新加载</button></ProcurementDisabledHint>
        </div>
        <p v-if="operation.error" class="pm-inline-warning" role="alert">{{ operation.error }}</p>
      </article>
      <p v-if="!operations.length" class="pm-muted" role="status">暂无节点操作。</p>
    </div>
  </section>
</template>
