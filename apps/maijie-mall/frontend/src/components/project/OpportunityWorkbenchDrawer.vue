<script setup>
import { computed } from 'vue'
import { BriefcaseBusiness, Building2, CalendarClock, UserRound, X } from 'lucide-vue-next'
import PresalesProgressPanel from '../solution/PresalesProgressPanel.vue'
import SolutionOverviewPanel from '../solution/SolutionOverviewPanel.vue'
import { CRM_OPPORTUNITY_STATUS_FAILED, isHistoricalOpportunity } from '../../utils/opportunity'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  opportunity: { type: Object, default: null },
  solutions: { type: Array, default: () => [] },
  progress: { type: Object, default: null },
  progressNodes: { type: Array, default: () => [] },
  activeProgressKey: { type: String, default: '' },
  progressLoading: { type: Boolean, default: false },
  solutionLoading: { type: Boolean, default: false },
  historyLocked: { type: Boolean, default: false },
  historyEditEnabled: { type: Boolean, default: false },
  stageLabels: { type: Object, default: () => ({}) },
})

const emit = defineEmits([
  'update:modelValue',
  'closed',
  'selectProgressNode',
  'createSolution',
  'openSolution',
  'viewOpportunity',
  'toggleHistoryEdit',
])

const stageLabel = computed(() => props.stageLabels[props.opportunity?.stage] || props.opportunity?.stage || '未设置')
const isHistoryOpportunity = computed(() => isHistoricalOpportunity(props.opportunity))

function formatMoney(value) {
  const amount = Number(value)
  if (!Number.isFinite(amount)) return '--'
  return `¥${amount.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function formatDate(value) {
  if (!value) return '--'
  return new Date(value).toLocaleDateString('zh-CN')
}

</script>

<template>
  <el-drawer
    :model-value="modelValue"
    direction="rtl"
    size="84%"
    resizable
    :z-index="2000"
    append-to-body
    destroy-on-close
    :show-close="false"
    :close-on-click-modal="true"
    :close-on-press-escape="true"
    class="opportunity-workbench-drawer"
    modal-class="opportunity-workbench-mask"
    @update:model-value="emit('update:modelValue', $event)"
    @closed="emit('closed')"
  >
    <template #header>
      <div class="drawer-header">
        <div class="drawer-heading">
          <span class="drawer-mark" aria-hidden="true"></span>
          <div>
            <small>商机工作台</small>
            <strong>{{ opportunity?.name || '商机' }}</strong>
          </div>
        </div>
        <button type="button" class="close-button" title="关闭" aria-label="关闭" @click="emit('update:modelValue', false)">
          <X :size="18" />
        </button>
      </div>
    </template>

    <div v-if="opportunity" class="drawer-content">
      <section class="opportunity-summary">
        <div class="summary-main">
          <div class="summary-title-line">
            <span class="stage-badge">{{ stageLabel }}</span>
            <span v-if="isHistoryOpportunity" class="history-badge">历史商机</span>
            <span v-if="opportunity.crm_status === CRM_OPPORTUNITY_STATUS_FAILED" class="failed-badge">失败/放弃</span>
          </div>
          <h2>{{ opportunity.name }}</h2>
          <p><Building2 :size="15" />{{ opportunity.customer_name || '未填写客户' }}</p>
        </div>

        <dl class="summary-facts">
          <div>
            <dt>预计金额</dt>
            <dd class="money">{{ formatMoney(opportunity.expected_amount) }}</dd>
          </div>
          <div>
            <dt>负责人</dt>
            <dd><UserRound :size="14" />{{ opportunity.owner_name || '未分配' }}</dd>
          </div>
          <div>
            <dt>订单类型</dt>
            <dd><BriefcaseBusiness :size="14" />{{ opportunity.order_type || '--' }}</dd>
          </div>
          <div>
            <dt>最近更新</dt>
            <dd><CalendarClock :size="14" />{{ formatDate(opportunity.updated_at) }}</dd>
          </div>
        </dl>

        <div class="summary-actions">
          <div v-if="isHistoryOpportunity" class="history-tools">
            <span>{{ historyEditEnabled ? '编辑已开启' : '历史数据已锁定' }}</span>
            <el-button size="small" text @click="emit('toggleHistoryEdit')">
              {{ historyEditEnabled ? '重新锁定' : '开启编辑' }}
            </el-button>
          </div>
          <el-button type="primary" @click="emit('viewOpportunity', opportunity)">查看商机资料</el-button>
        </div>
      </section>

      <main class="workspace-grid">
        <section class="workspace-section progress-section">
          <header class="section-heading">
            <div>
              <span>售前推进</span>
              <h3>{{ isHistoryOpportunity ? '售前进度记录' : '售前进度管控' }}</h3>
            </div>
            <strong>{{ progress?.progress_percent || 0 }}%</strong>
          </header>
          <div class="section-body progress-body" v-loading="progressLoading">
            <PresalesProgressPanel
              :nodes="progressNodes"
              :progress-percent="progress?.progress_percent || 0"
              :active-key="activeProgressKey"
              @select-node="emit('selectProgressNode', $event)"
            />
          </div>
        </section>

        <aside class="workspace-section solution-section">
          <header class="section-heading">
            <div>
              <span>方案沉淀</span>
              <h3>唯一方案</h3>
            </div>
            <span class="solution-heading-note">修改通过版本管理</span>
          </header>

          <div class="section-body solution-body">
            <SolutionOverviewPanel
              :solution="solutions[0] || null"
              :loading="solutionLoading"
              :history-locked="historyLocked"
              @create="emit('createSolution')"
              @open="emit('openSolution', $event)"
            />
          </div>
        </aside>
      </main>
    </div>
  </el-drawer>
</template>

<style scoped>
.drawer-header { width: 100%; display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.drawer-heading { min-width: 0; display: flex; align-items: center; gap: 11px; }
.drawer-mark { width: 4px; height: 34px; flex: 0 0 4px; border-radius: 3px; background: #2563eb; }
.drawer-heading div { min-width: 0; }
.drawer-heading small, .drawer-heading strong { display: block; }
.drawer-heading small { color: #7b8da3; font-size: 11px; font-weight: 700; }
.drawer-heading strong { overflow: hidden; margin-top: 2px; color: #142033; font-size: 16px; font-weight: 800; text-overflow: ellipsis; white-space: nowrap; }
.close-button { width: 34px; height: 34px; display: grid; place-items: center; border: 1px solid #e2e8f0; border-radius: 7px; color: #64748b; background: #fff; cursor: pointer; transition: color 160ms ease, background 160ms ease, transform 160ms ease; }
.close-button:hover { color: #0f172a; background: #f1f5f9; }
.close-button:active { transform: translateY(1px); }

.drawer-content { min-height: 100%; display: flex; flex-direction: column; gap: 12px; padding: 14px 16px 18px; background: #f4f7fb; }
.opportunity-summary { display: grid; grid-template-columns: minmax(250px, 1.1fr) minmax(480px, 2fr) auto; align-items: center; gap: 20px; padding: 16px 18px; border: 1px solid #dbe5ef; border-radius: 8px; background: #fff; }
.summary-title-line { display: flex; align-items: center; gap: 7px; }
.stage-badge, .history-badge, .failed-badge { display: inline-flex; min-height: 23px; align-items: center; padding: 0 8px; border-radius: 5px; font-size: 11px; font-weight: 750; }
.stage-badge { border: 1px solid #cfe0f5; color: #315a88; background: #f4f8fd; }
.history-badge { color: #64748b; background: #f1f5f9; }
.failed-badge { color: #b91c1c; background: #fee2e2; }
.summary-main h2 { overflow: hidden; margin: 7px 0 4px; color: #172033; font-size: 20px; font-weight: 850; text-overflow: ellipsis; white-space: nowrap; }
.summary-main p { display: flex; align-items: center; gap: 6px; margin: 0; color: #64748b; font-size: 12px; }
.summary-facts { display: grid; grid-template-columns: repeat(4, minmax(104px, 1fr)); margin: 0; }
.summary-facts div { min-width: 0; padding: 2px 15px; border-left: 1px solid #e2e8f0; }
.summary-facts dt { color: #7b8da3; font-size: 11px; font-weight: 700; }
.summary-facts dd { min-width: 0; display: flex; align-items: center; gap: 5px; overflow: hidden; margin: 5px 0 0; color: #334155; font-size: 12px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.summary-facts dd.money { color: #dc2626; font-family: 'Cascadia Code', Consolas, monospace; font-variant-numeric: tabular-nums; }
.summary-actions { display: flex; align-items: flex-end; flex-direction: column; gap: 7px; }
.history-tools { display: flex; align-items: center; gap: 4px; color: #64748b; font-size: 11px; }

.workspace-grid { min-height: 0; display: grid; flex: 1; grid-template-columns: minmax(620px, 1.85fr) minmax(320px, 0.85fr); gap: 12px; }
.workspace-section { min-width: 0; min-height: 0; display: flex; flex-direction: column; overflow: hidden; border: 1px solid #dbe5ef; border-radius: 8px; background: #fff; }
.section-heading { min-height: 64px; display: flex; flex: 0 0 auto; align-items: center; justify-content: space-between; gap: 14px; padding: 10px 14px; border-bottom: 1px solid #dbe5ef; background: #fbfdff; }
.section-heading span, .section-heading h3 { display: block; }
.section-heading span { color: #7b8da3; font-size: 10px; font-weight: 750; }
.section-heading h3 { margin: 2px 0 0; color: #172033; font-size: 15px; font-weight: 800; }
.section-heading > strong { color: #2563eb; font-size: 18px; font-variant-numeric: tabular-nums; }
.section-body { min-height: 0; flex: 1; overflow: auto; }
.progress-body { container-type: inline-size; }
.progress-body :deep(.presales-panel) { min-height: 100%; }

.solution-heading-note { color: #7b8da3 !important; font-size: 10px !important; font-weight: 700 !important; }
.solution-body { overflow: auto; }

@media (max-width: 1120px) {
  .opportunity-summary { grid-template-columns: 1fr; gap: 13px; }
  .summary-facts div:first-child { border-left: 0; }
  .summary-actions { align-items: flex-start; }
  .workspace-grid { grid-template-columns: 1fr; overflow: auto; }
  .workspace-section { min-height: 440px; }
}
</style>
