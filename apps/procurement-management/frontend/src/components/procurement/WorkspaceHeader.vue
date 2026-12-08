<script setup>
import ProcurementFilterControl from './ProcurementFilterControl.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { Plus, Download, ClipboardCheck, RefreshCw } from "@lucide/vue";
import { ROLES, HOME_VIEWS, WORKSPACES } from "../../domain/constants.js";
import { canDemand, canPurchase } from "../../domain/access.js";
import { inboxEntries } from '../../domain/inbox.js';
import { computed, useId } from "vue";

import { homeViews, isListWorkspace, standaloneWorkspace } from '../../domain/workspace-navigation.js';
const props = defineProps({ state:Object, title:String, page:String, view:String, writable:Boolean, refreshing:Boolean, documentMaking:Boolean, actionsOnly:Boolean });
const emit = defineEmits(["context","view","action","inbox","export","refresh"]);

const views = computed(() => homeViews(true));
const taskActionOrder = computed(() => (['purchase', 'demand']));
const standalone = computed(() => standaloneWorkspace(props.page));
const pending = computed(() => props.state.server?props.state.server.workbenchSummary?.ledgerId===props.state.context.account?props.state.server.workbenchSummary.intakePending??'—':'—':inboxEntries(props.state,'intake').filter(t=>t.status==='待接单审批').length);
const intakePendingId = `pm-intake-approval-count-${useId()}`;
const purchasePendingId = `pm-purchase-approval-count-${useId()}`;
const purchasePending = computed(() => {
  const summary = props.state.server?.workbenchSummary;
  return summary?.ledgerId === props.state.context.account ? summary.purchasePending ?? '—' : '—';
});
const breadcrumb = computed(() => {
  if (standalone.value) return `迈杰采购订单管理 / ${standalone.value.label}`;
  const current = props.page === 'purchaseTasks'
    ? HOME_VIEWS.find(item => item.id === props.view)?.label || '流程节点'
    : WORKSPACES.find(item => item.id === props.page)?.label || props.title;
  return `采购任务管理 / ${current}`;
});
const subtitle = computed(() => {
  if (standalone.value) return standalone.value.subtitle;
  if (props.page === 'bomBreakdown') return '按产品 BOM、账套库存和物料属性生成采购、生产及委外草稿。';
  if (props.page === 'inventoryMerge') return '按物料编码汇总库存、占用、待检和缺口，辅助采购判断。';
  if (props.page === 'technicalEvaluation') return '定制、研发、内产、委外和缺少有效 BOM 的需求先完成技术确认。';
  if (props.page === 'productionTask') return '内产材料直接下发生产任务单，跟踪车间、半成品入库和后续组装。';
  return '接收销售任务与内部需求，跟踪备料、到货和整体生产计划。';
});
</script>
<template>
  <header class="pm-page-header pm-page-header-shell" :class="{ 'pm-page-header-home': isListWorkspace(page), 'pm-page-header-task-home': page === 'purchaseTasks', 'pm-page-header-standalone': Boolean(standalone), 'pm-page-header-plan': view === 'plan' }" :aria-label="actionsOnly ? `${title}操作` : undefined">
    <div class="pm-page-header-main">
      <slot v-if="!actionsOnly" name="heading">
        <nav v-if="page==='purchaseTasks'" class="pm-home-tabs" aria-label="采购首页视图"><button v-for="item in views" :key="item.id" type="button" :class="{active:view===item.id}" :aria-pressed="view===item.id" @click="emit('view',item.id)"><strong>{{ item.label }}</strong></button></nav>
        <div v-else class="pm-page-heading">
          <h1>{{ title }}</h1>
          <p class="pm-page-subtitle">{{ subtitle }}</p>
          <nav class="pm-breadcrumb" aria-label="当前位置">{{ breadcrumb }}</nav>
        </div>
      </slot>
      <div class="pm-header-actions">
        <slot name="actions">
        <template v-if="(view === 'plan') && !documentMaking && standalone?.kind !== 'outsource'">
          <ProcurementDisabledHint :disabled="(!writable) || !canPurchase(state)" :reason="!writable ? readOnlyReason(state) : ('当前账号没有采购办理权限，需要采购人或主管岗位。')">
            <button type="button" class="pm-button pm-primary" :disabled="(!writable) || !canPurchase(state)" @click="emit('action', 'purchasePlan')">新增采购计划</button>
          </ProcurementDisabledHint>
        </template>
        <slot name="before-refresh" />
        <div class="pm-header-group pm-header-context">
          <label v-if="!state.server" class="pm-context-field">当前岗位<ProcurementFilterControl type="select" :model-value="state.context.role" aria-label="当前角色" :options="ROLES.map(r=>({value:r.value,label:r.label+'：'+r.name}))" :clearable="false" @update:model-value="emit('context','role',$event)" /></label>
          <ProcurementDisabledHint v-if="state.server" :disabled="refreshing" reason="正在刷新数据，请稍候。"><button type="button" class="pm-button" :disabled="refreshing" @click="emit('refresh')"><RefreshCw :size="15"/>刷新</button></ProcurementDisabledHint>
        </div>
        <div v-if="isListWorkspace(page)" class="pm-header-group pm-header-intake">
          <button type="button" class="pm-button" @click="emit('export')"><Download :size="15"/>导出</button>
          <button v-if="page==='purchaseTasks'" type="button" class="pm-button" :aria-label="('接单审批')" :aria-describedby="(intakePendingId)" @click="emit('inbox','intake')"><ClipboardCheck :size="15"/>接单审批<span  :id="intakePendingId" class="pm-badge" aria-live="polite" :aria-label="pending === '—' ? '待审批数量尚未获取' : `${pending} 张任务待接单审批`">{{ pending }}</span></button>
        </div>
        <div v-if="page==='purchaseTasks'" class="pm-header-group pm-header-inbox">
          <template v-for="action in taskActionOrder" :key="action">
            <ProcurementDisabledHint v-if="action==='demand'" :disabled="!writable||!canDemand(state)" :reason="(!writable) ? (readOnlyReason(state)) : (!canDemand(state)) ? ('当前账号没有新增或修改采购需求的权限。') : ''"><button type="button" class="pm-button pm-primary" :disabled="!writable||!canDemand(state)" @click="emit('action','demand',{demandKind:'internal'})"><Plus :size="16"/>新增内部需求</button></ProcurementDisabledHint>
            <button v-else type="button" class="pm-button" aria-label="采购审批" :aria-describedby="(purchasePendingId)" @click="emit('inbox','purchase')">采购审批<span  :id="purchasePendingId" class="pm-badge" aria-live="polite" :aria-label="purchasePending === '—' ? '待审批数量尚未获取' : `${purchasePending} 张采购单待审批`">{{ purchasePending }}</span></button>
          </template>
        </div>
        </slot>
      </div>
    </div>
  </header>
</template>
