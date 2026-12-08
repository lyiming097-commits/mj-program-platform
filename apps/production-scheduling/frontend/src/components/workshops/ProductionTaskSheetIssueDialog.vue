<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import BusinessDialog from '../procurement/BusinessDialog.vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import WorkshopIssueRoutes from './WorkshopIssueRoutes.vue';
import WorkshopFeedingFields from './WorkshopFeedingFields.vue';
import { commandId, createWorkshopGateway, workshopLabels } from '../../data/workshop-gateway.js';
import { workshopForm } from '../../data/workshop-forms.js';
import { groupIssueInput, groupIssueProblem } from '../../domain/production-sheet-issue.js';
import { serverFieldErrors } from '../../domain/form-validation.js';
import { createValidationGate } from '../../validation/validation-gate.js';
import { productionRouteRules } from '../../validation/workshop-rules.js';
import { useProcurementToast } from '../../composables/useProcurementToast.js';
import '../../styles/workshop-issue-dialog.css';
import '../../styles/production-sheet-issue.css';

const props = defineProps({ sheet: Object, lineIds: Array, groupName: String,
  suspended: Boolean, requestLeave: Function });
const emit = defineEmits(['close', 'issued', 'dirty-change', 'busy-change']);
const gateway = createWorkshopGateway(), feedback = useProcurementToast(), validation = createValidationGate();
const context = ref(null), drafts = ref({}), loading = ref(false), busy = ref(false), error = ref(''), fieldErrors = ref({});
const baseline = ref(''), operation = commandId();
const dirty = computed(() => Boolean(context.value) && JSON.stringify(drafts.value) !== baseline.value);
const blocked = computed(() => context.value ? groupIssueProblem(context.value.sources, drafts.value, context.value.workshop) : '正在读取生产来源，请稍候。');
const validationRules = () => (context.value?.sources || []).flatMap((source, index) =>
  productionRouteRules(drafts.value[source.id], `sources.${index}.`));
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(() => busy.value || loading.value, value => emit('busy-change', value), { flush: 'sync' });
onBeforeUnmount(() => { emit('dirty-change', false); emit('busy-change', false); });
function discard() { context.value = null; drafts.value = {}; baseline.value = ''; }
defineExpose({ discard });
async function load() {
  if (busy.value || loading.value) return;
  loading.value = true; error.value = ''; fieldErrors.value = {};
  try {
    const result = await gateway.read(`workshops/production-sheets/${props.sheet.id}/issue-context`,
      { productionLineIds: props.lineIds.join(',') });
    context.value = result.item;
    drafts.value = Object.fromEntries(result.item.sources.map(source => [source.id,
      workshopForm('issue', { source }, {}).draft]));
    baseline.value = JSON.stringify(drafts.value);
  } catch (cause) { error.value = cause.message || '读取生产下达范围失败，请重试。'; }
  finally { loading.value = false; }
}
function close() {
  if (busy.value || loading.value) return;
  const action = () => { discard(); emit('close'); };
  if (dirty.value && props.requestLeave) props.requestLeave(action, { dirty: true, discard });
  else action();
}
async function submit() {
  if (busy.value || loading.value || blocked.value || !validation.validate()) return;
  busy.value = true; error.value = ''; fieldErrors.value = {};
  try {
    const result = await gateway.send(`workshops/production-sheets/${props.sheet.id}/issue`,
      groupIssueInput(context.value, drafts.value, operation));
    baseline.value = JSON.stringify(drafts.value);
    feedback.success(`已下达 ${result.sourceCount} 张来源生产单`);
    emit('issued', result);
  } catch (cause) { fieldErrors.value = serverFieldErrors(cause); error.value = cause.message || '下达失败，请核对；本批次未下达，填写内容已保留。'; }
  finally { busy.value = false; }
}
onMounted(load);
</script>

<template>
  <BusinessDialog open wide title="分组一键下达" :subtitle="`${sheet.orderNumber} · ${workshopLabels[sheet.workshopCode]} · ${groupName}`"
    panel-class="ws-issue-dialog ws-group-issue-dialog" :suspended="suspended" :busy="busy || loading" @close="close">
    <form v-form-validation="{ gate: validation, errors: fieldErrors, rules: validationRules }" class="ws-command-form" @submit.prevent="submit">
      <div class="ws-form-body ws-group-issue-body">
        <p v-if="loading" role="status">正在读取完整生产来源、工艺与材料…</p>
        <template v-if="context">
          <p class="ws-group-issue-scope">本次完整下达 {{context.sources.length}} 张来源生产单，共 {{context.sources.reduce((total, source) => total + source.lines.length, 0)}} 条明细。各单据按实际工艺进入对应车间。</p>
          <p v-if="context.additionalLineIds.length" class="pm-inline-warning" role="status">原生产单包含本组之外的 {{context.additionalLineIds.length}} 条明细，已在下方完整列出，将随原单一起下达。</p>
          <ProcurementDisabledHint region :disabled="busy" reason="正在下达生产任务，请稍候。"><fieldset :disabled="busy" class="ws-group-issue-sources">
            <section v-for="(source, sourceIndex) in context.sources" :key="source.id" class="ws-group-issue-source" :aria-label="`来源生产单 ${source.number}`">
              <h3>{{source.number}}</h3>
              <ul class="ws-group-issue-lines"><li v-for="line in source.lines" :key="line.id">{{line.itemName}} · {{line.itemCode}} · {{line.quantity}} {{line.unit}}<strong v-if="context.additionalLineIds.includes(line.id)"> · 原单其他明细</strong></li></ul>
              <WorkshopIssueRoutes :source="source" :draft="drafts[source.id]" :field-prefix="`sources.${sourceIndex}.`" compact/>
              <WorkshopFeedingFields :candidates="source.feedingCandidates || []" :draft="drafts[source.id]"
                :routes="drafts[source.id].routes" :processes="source.processes" :field-prefix="`sources.${sourceIndex}.`" compact enforce-availability/>
            </section>
          </fieldset></ProcurementDisabledHint>
        </template>
      </div>
      <p v-if="blocked && context" class="ws-form-error" role="status">{{blocked}}</p>
      <p v-if="error" class="ws-form-error" role="alert">{{error}}</p>
      <footer class="pm-dialog-footer">
        <span class="pm-muted">全部校验通过后下达；任一失败整批回滚。</span>
        <ProcurementDisabledHint :disabled="busy || loading" reason="正在读取或下达生产任务，请稍候。"><button class="pm-button" type="button" :disabled="busy || loading" @click="close">取消</button></ProcurementDisabledHint>
        <ProcurementDisabledHint v-if="error && !context" :disabled="loading" reason="正在读取生产来源，请稍候。"><button class="pm-button" type="button" :disabled="loading" @click="load">重新读取</button></ProcurementDisabledHint>
        <ProcurementDisabledHint :disabled="busy || loading || Boolean(blocked)" :reason="busy || loading ? '正在读取或下达生产任务，请稍候。' : blocked"><button class="pm-button pm-primary" type="submit" :disabled="busy || loading || Boolean(blocked)">{{busy ? '正在下达…' : '确认一键下达'}}</button></ProcurementDisabledHint>
      </footer>
    </form>
  </BusinessDialog>
</template>
