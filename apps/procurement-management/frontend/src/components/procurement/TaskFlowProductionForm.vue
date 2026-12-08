<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import AttachmentUploadButton from './AttachmentUploadButton.vue';
import { computed, ref, useId, watch } from 'vue';
import { ChevronDown } from '@lucide/vue';
import { PlatformSearchSelect } from '@platform-ui';
import PreparationBatchButton from './PreparationBatchButton.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import FormField from './FormField.vue';
import TaskFlowFiles from './TaskFlowFiles.vue';
import TaskFlowProductionRow from './TaskFlowProductionRow.vue';
import TaskFlowSupplyDependencies from './TaskFlowSupplyDependencies.vue';
import { productionFormat as format, productionPendingIssue } from '../../domain/production-preparation.js';
import { useProcurementToast } from '../../composables/useProcurementToast.js';
import '../../styles/production-preparation.css';
const props = defineProps({ ui: Object, task: Object, state: Object, batchDisabledReason: String });
const emit = defineEmits(['progress']);
const draft = computed(() => props.ui.draft), row = computed(() => props.ui.form.row);
const editing = computed(() => Boolean(props.ui.form.registrationId));
const available = computed(() => draft.value.parts.filter(props.ui.canSelectPart));
const selected = computed(() => available.value.filter(part => part.selected));
const history = computed(() => props.ui.records.filter(record => record.action === 'production'));
const batchRequiredDate = ref('');
const toast = useProcurementToast();
const batchDateEditReason = computed(() => props.ui.busy ? '正在办理操作，请稍候再试。'
  : props.ui.uncertain ? '原请求结果尚未确认，请先完成核对。'
  : props.ui.committed ? '登记已保存，请先完成剩余保存步骤。' : props.batchDisabledReason || '');
const groupId = useId();
const collapsed = ref({}), rowOrder = ref({});
const groupTypes = [{ key: 'production', name: '内部生产' }, { key: 'outsource', name: '委外加工' }];
const groupKey = part => part.sourceType === 'outsource' ? 'outsource' : 'production';
const canRegister = part => !editing.value && props.ui.canSelectPart(part);
const groups = computed(() => groupTypes.map(group => {
  const parts = draft.value.parts.filter(part => groupKey(part) === group.key);
  // Keep rendering the original objects; validation paths still use the BOM array.
  const rows = parts.map((part, index) => ({ part, rank: rowOrder.value[part.id] ?? index }))
    .sort((a, b) => a.rank - b.rank).map(item => item.part);
  const available = parts.filter(canRegister), selected = available.filter(part => part.selected);
  const pendingCount = available.length;
  const hasPending = pendingCount > 0 || group.key === 'production'
    && parts.some(part => productionPendingIssue(part, props.ui.executionFor(part)));
  return { ...group, parts, rows, available, selected, pendingCount, hasPending,
    allSelected: pendingCount > 0 && selected.length === pendingCount,
    someSelected: selected.length > 0 && selected.length < pendingCount,
    disabledReason: props.batchDisabledReason || props.ui.registrationReason(parts.map(part => part.id))
      || (!pendingCount ? '本组没有可重复登记的待办理物料。' : ''),
    collapsed: collapsed.value[group.key] ?? !hasPending };
}).filter(group => group.rows.length));
function syncGroups() {
  if (props.ui.busy) return;
  const order = {};
  for (const group of groups.value) {
    const parts = draft.value.parts.filter(part => groupKey(part) === group.key);
    [...parts.filter(canRegister), ...parts.filter(part => !canRegister(part))]
      .forEach((part, index) => { order[part.id] = index; });
    if (!Object.hasOwn(collapsed.value, group.key)) {
      collapsed.value[group.key] = !group.hasPending;
    }
  }
  rowOrder.value = order;
}
// Reorder only at load/refresh/save boundaries, never on checkbox or field input.
watch(() => [draft.value.parts, props.ui.run, props.ui.busy, props.ui.committed, editing.value], syncGroups, { immediate: true, flush: 'post' });
watch([() => props.task.id, () => draft.value.productId, () => draft.value.splitKey], () => {
  batchRequiredDate.value = '';
  collapsed.value = {}; rowOrder.value = {}; syncGroups();
}, { flush: 'post' });
function reveal(key) {
  const match = /^parts\.(\d+)(?:\.|$)/.exec(key);
  const part = match ? draft.value.parts[Number(match[1])] : key === 'parts' ? available.value[0] : null;
  if (part) collapsed.value[groupKey(part)] = false;
}
defineExpose({ reveal });
function selectAll(group, checked) { selection.reset(); group.available.forEach(part => { part.selected = checked; }); }
function batchDateInputReason(group) {
  return batchDateEditReason.value || (!group.pendingCount ? '当前没有可登记的委外物料。' : '');
}
function batchDateReason(group) {
  return batchDateInputReason(group) || (!group.selected.length ? '请先勾选待登记委外物料。'
    : !batchRequiredDate.value ? '请先填写批量需求日期。' : '');
}
function applyRequiredDate(group) {
  if (editing.value || group.key !== 'outsource' || batchDateReason(group)) return;
  const parts = group.selected;
  parts.forEach(part => { part.requiredDate = batchRequiredDate.value; });
  toast.success(`已为 ${parts.length} 项委外物料填写需求日期，登记前仍可逐行调整。`);
}
function files(event) { props.ui.fileList = [...event.target.files]; event.target.value = ''; }
const selection = useListRangeSelection(() => groups.value.filter(group => !group.collapsed).flatMap(group => group.rows), {
  eligible: canRegister,
  group: groupKey,
  scope: () => [draft.value, props.ui.run, editing.value],
});
</script>

<template>
  <div class="pm-production-form">
    <section class="pm-production-section" aria-label="车间生产产品信息">
      <h3>产品信息</h3>
      <dl class="pm-production-overview"><div><dt>产品 / 编码</dt><dd>{{ row.name }}<small>{{ row.code }}</small></dd></div><div><dt>产品数量</dt><dd>{{ format(row.quantity) }} {{ row.unit }}</dd></div><div><dt>{{ editing ? '已登记数量' : '本次配套产品数量' }}</dt><dd>{{ format(draft.quantity) }} {{ row.unit }}</dd></div><div><dt>要求交期</dt><dd>{{ task.due || '未注明' }}</dd></div></dl>
    </section>
    <section class="pm-production-section" v-validation-field="{key: 'parts', value: selected, label: '待办理物料'}" aria-label="车间生产零部件清单">
      <div class="pm-production-heading"><h3>车间生产零部件清单</h3><span class="pm-muted">{{ draft.parts.length }} 项</span><ProcurementDisabledHint v-if="!editing" :disabled="ui.busy || ui.uncertain" reason="正在办理或核对库存，请稍候。"><button class="pm-button" type="button" :disabled="ui.busy || ui.uncertain" @click="ui.refreshInventory()">刷新库存</button></ProcurementDisabledHint></div>
      <p v-if="ui.supply.error" class="pm-error" role="alert">{{ui.supply.error}} <button type="button" class="pm-link" @click="ui.supply.load()">重试供货关系</button></p>
      <TaskFlowSupplyDependencies v-if="!editing" :ui="ui" />
      <p v-if="ui.busy && !draft.parts.length" role="status" class="pm-muted">正在读取产品 BOM 与生产执行记录…</p>
      <div v-else-if="draft.parts.length" class="pm-production-material-list">
        <section v-for="group in groups" :key="group.key" class="pm-production-operation-group" :aria-label="group.name">
          <h4 class="pm-production-group-heading"><button type="button" class="pm-production-group-toggle"
            :aria-label="`${group.collapsed ? '展开' : '收起'}${group.name}`"
            :aria-expanded="!group.collapsed" :aria-controls="`${groupId}-${group.key}`"
            @click="collapsed[group.key] = !group.collapsed">
            <ChevronDown :size="16" :class="{ 'is-collapsed': group.collapsed }" aria-hidden="true" />
            <strong>{{ group.name }}</strong><span>共 {{ group.rows.length }} 项 · 待登记 {{ group.pendingCount }} 项</span>
            <span class="pm-production-group-toggle-label" aria-hidden="true">{{ group.collapsed ? '展开' : '收起' }}</span>
          </button></h4>
          <div v-show="!group.collapsed" :id="`${groupId}-${group.key}`" class="pm-production-group-content" @pm-validation-reveal="collapsed[group.key] = false">
            <div v-if="!editing" class="pm-production-batch-toolbar" role="group" :aria-label="`${group.name}批量操作`"
              v-validation-field="{key: ui.materialGroupKey(group.parts), value: group.selected, label: `${group.name}待办理物料`}">
              <label class="pm-production-choice">
                <ProcurementDisabledHint :disabled="!group.pendingCount" reason="本组没有待办理物料，已登记且未变化或已锁定的明细不参与全选。">
                  <input type="checkbox" :aria-label="group.key === 'production' ? '全选待办理生产物料' : '全选待办理委外物料'"
                    :checked="group.allSelected" :indeterminate.prop="group.someSelected" :disabled="!group.pendingCount" @change="selectAll(group, $event.target.checked)" />
                </ProcurementDisabledHint><span>全选本组待办理项</span>
              </label>
              <span class="pm-production-selection pm-muted" role="status">已选 {{ group.selected.length }} 项</span>
              <div v-if="group.key === 'outsource'" class="pm-production-batch-date" role="group" aria-label="批量填写委外需求日期">
                <FormField label="批量需求日期"><ProcurementDisabledHint :disabled="Boolean(batchDateInputReason(group))" :reason="batchDateInputReason(group)">
                  <input v-model="batchRequiredDate" type="date" aria-label="批量需求日期" :disabled="Boolean(batchDateInputReason(group))" />
                </ProcurementDisabledHint></FormField>
                <ProcurementDisabledHint :disabled="Boolean(batchDateReason(group))" :reason="batchDateReason(group)">
                  <button class="pm-button" type="button" :disabled="Boolean(batchDateReason(group))" @click="applyRequiredDate(group)">应用到已选物料</button>
                </ProcurementDisabledHint>
              </div>
              <PreparationBatchButton type="button" :label="group.key === 'production' ? '批量登记生产' : '批量登记委外'"
                :count="group.selected.length" :disabled-reason="group.disabledReason" @click="ui.submitMaterialGroup(group.parts)" />
            </div>
            <TaskFlowProductionRow v-for="part in group.rows" :key="part.id" :part="part" :selection="selection.bind(part)" :execution="ui.executionFor(part)" :ui="ui" :editing="editing" :custom="row.custom === '定制'" @progress="(part, drawing) => emit('progress', part, drawing)" />
          </div>
        </section>
      </div>
      <p v-else class="pm-muted">当前产品没有匹配的生产或委外零部件，请先在产品档案维护 BOM、供货方式和工艺说明。</p>
    </section>
    <section class="pm-production-section" aria-label="车间生产登记信息">
      <h3>{{ editing ? '编辑执行登记' : '执行登记' }}</h3>
      <div class="pm-production-registration"><FormField label="生产负责人" required><PlatformSearchSelect v-validation-field="{ key: 'handlerUserId', value: draft.handlerUserId }" v-model="draft.handlerUserId" :options="ui.people" aria-label="生产负责人" size="control" :menu-z-index="180" required /></FormField><FormField v-if="editing" label="登记日期" required><input v-validation-field="{ key: 'date', value: draft.date }" v-model="draft.date" type="date" aria-label="登记日期" required /></FormField></div>
      <FormField label="备注"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="2" placeholder="填写生产车间、办理要求、异常风险等。" /></FormField>
      <div class="pm-production-files"><span>附件</span><AttachmentUploadButton><input type="file" multiple aria-label="附件" @change="files" /></AttachmentUploadButton><span class="pm-muted">{{ ui.fileList.length ? `已选择 ${ui.fileList.length} 个文件，保存时上传` : '未选择附件' }}</span></div>
      <ul v-if="ui.fileList.length" class="pm-production-selected-files"><li v-for="(file,index) in ui.fileList" :key="`${file.name}-${index}`"><span>{{ file.name }}</span><button class="pm-link" type="button" :aria-label="`移除附件 ${file.name}`" @click="ui.fileList.splice(index,1)">移除</button></li></ul>
    </section>
    <section v-if="history.length" class="pm-production-section" aria-label="车间生产历史执行登记"><h3>历史执行登记</h3><ol class="pm-production-history"><li v-for="record in history" :key="record.id"><div class="pm-production-heading"><strong>{{ record.handlerName }} · {{ record.registeredDate }} · {{ format(record.quantity) }} {{ row.unit }}</strong><button class="pm-link" type="button" @click="ui.edit(record)">编辑执行登记</button></div><p v-if="record.note">{{ record.note }}</p><TaskFlowFiles :files="record.files" /></li></ol></section>
  </div>
</template>
