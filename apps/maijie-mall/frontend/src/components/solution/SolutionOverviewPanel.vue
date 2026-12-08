<script setup>
import { computed } from 'vue'
import { ArrowRight, BriefcaseBusiness, CalendarClock, FilePlus2, GitBranch, UserRound } from 'lucide-vue-next'

const props = defineProps({
  solution: { type: Object, default: null },
  loading: { type: Boolean, default: false },
  historyLocked: { type: Boolean, default: false },
})

const emit = defineEmits(['create', 'open'])

const statusLabels = {
  draft: '草稿',
  pending: '待审核',
  approved: '已通过',
  rejected: '已驳回',
}

const isUnpublishedWorkspace = computed(() => (
  props.solution
  && Number(props.solution.version_no) === 0
  && !props.solution.is_current
  && props.solution.review_status === 'draft'
))

const currentVersionLabel = computed(() => {
  if (isUnpublishedWorkspace.value) return '未保存'
  if (!props.solution?.is_current) return '尚未生效'
  return `V${props.solution.version_no ?? 0}`
})

const latestVersionLabel = computed(() => {
  if (isUnpublishedWorkspace.value) return '未保存'
  const version = props.solution?.latest_version_no ?? props.solution?.version_no
  return version == null ? '--' : `V${version}`
})

const personalVersion = computed(() => (
  (props.solution?.visible_versions || []).find(version => version.review_status !== 'approved') || null
))

const primaryStatus = computed(() => {
  if (isUnpublishedWorkspace.value) return { label: '未保存草稿', tone: 'draft' }
  if (props.solution?.is_current) return { label: '当前生效', tone: 'approved' }
  const status = props.solution?.review_status || 'draft'
  return { label: statusLabels[status] || '草稿', tone: status }
})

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
  <div class="solution-overview" v-loading="loading">
    <button
      v-if="solution"
      type="button"
      class="solution-summary"
      aria-label="查看方案详情"
      @click="emit('open', solution)"
    >
      <span class="summary-topline">
        <span class="solution-symbol"><BriefcaseBusiness :size="18" /></span>
        <span class="solution-title">
          <small>{{ isUnpublishedWorkspace ? '个人工作区' : '唯一方案' }}</small>
          <strong>{{ solution.name }}</strong>
        </span>
        <span class="status-badge" :class="primaryStatus.tone">{{ primaryStatus.label }}</span>
      </span>

      <span class="effective-version">
        <span>
          <small>当前生效版本</small>
          <strong>{{ currentVersionLabel }}</strong>
        </span>
        <GitBranch :size="18" />
        <span>
          <small>最新可见版本</small>
          <strong>{{ latestVersionLabel }}</strong>
        </span>
      </span>

      <span v-if="personalVersion" class="personal-version" :class="personalVersion.review_status">
        <span>我的版本</span>
        <strong>V{{ personalVersion.version_no }} · {{ statusLabels[personalVersion.review_status] || '草稿' }}</strong>
      </span>

      <span class="solution-facts">
        <span>
          <small>方案金额</small>
          <strong class="money">{{ formatMoney(solution.total_amount) }}</strong>
        </span>
        <span>
          <small>方案创建人</small>
          <strong><UserRound :size="13" />{{ solution.created_by_name || '--' }}</strong>
        </span>
        <span>
          <small>最近更新</small>
          <strong><CalendarClock :size="13" />{{ formatDate(solution.updated_at) }}</strong>
        </span>
      </span>

      <span class="open-hint">查看方案 <ArrowRight :size="15" /></span>
    </button>

    <div v-else-if="!loading" class="solution-empty">
      <span class="empty-symbol"><BriefcaseBusiness :size="24" /></span>
      <strong>还没有方案</strong>
      <span>为这个商机建立唯一方案，后续修改通过版本管理完成</span>
      <el-button v-if="!historyLocked" size="small" type="primary" @click="emit('create')">
        <FilePlus2 :size="14" />创建方案
      </el-button>
    </div>
  </div>
</template>

<style scoped>
.solution-overview { min-height: 100%; }
.solution-summary { width: 100%; min-height: 100%; display: flex; align-items: stretch; flex-direction: column; padding: 18px; border: 0; color: #334155; background: #fff; text-align: left; cursor: pointer; transition: background 180ms ease; }
.solution-summary:hover { background: #f8fbff; }
.solution-summary:focus-visible { outline: 2px solid #3b82f6; outline-offset: -3px; }
.solution-summary:active { background: #f1f6fc; }
.summary-topline { display: grid; grid-template-columns: 40px minmax(0, 1fr) auto; align-items: center; gap: 11px; }
.solution-symbol, .empty-symbol { display: grid; place-items: center; border-radius: 7px; color: #2563eb; background: #eaf2ff; }
.solution-symbol { width: 40px; height: 40px; }
.solution-title { min-width: 0; }
.solution-title small, .solution-title strong { display: block; }
.solution-title small { color: #7b8da3; font-size: 10px; font-weight: 700; }
.solution-title strong { overflow: hidden; margin-top: 3px; color: #172033; font-size: 15px; font-weight: 800; text-overflow: ellipsis; white-space: nowrap; }
.status-badge { display: inline-flex; min-height: 25px; align-items: center; padding: 0 8px; border-radius: 5px; font-size: 11px; font-weight: 750; }
.status-badge.approved { border: 1px solid #bfdbfe; color: #1d4ed8; background: #eff6ff; }
.status-badge.pending { border: 1px solid #fde68a; color: #a16207; background: #fffbeb; }
.status-badge.rejected { border: 1px solid #fecaca; color: #b91c1c; background: #fef2f2; }
.status-badge.draft { border: 1px solid #dbe5ef; color: #64748b; background: #f8fafc; }
.effective-version { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 12px; margin-top: 18px; padding: 14px 0; border-top: 1px solid #e4ecf4; border-bottom: 1px solid #e4ecf4; color: #9aabc0; }
.effective-version > span { min-width: 0; }
.effective-version > span:last-child { text-align: right; }
.effective-version small, .effective-version strong { display: block; }
.effective-version small { color: #7b8da3; font-size: 10px; font-weight: 700; }
.effective-version strong { margin-top: 4px; color: #155eef; font-size: 18px; font-weight: 850; font-variant-numeric: tabular-nums; }
.personal-version { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: 10px; padding: 9px 10px; border-left: 3px solid #94a3b8; color: #64748b; background: #f8fafc; font-size: 11px; }
.personal-version strong { color: #334155; font-size: 12px; }
.personal-version.pending { border-left-color: #eab308; background: #fffbeb; }
.personal-version.pending strong { color: #a16207; }
.personal-version.rejected { border-left-color: #ef4444; background: #fef2f2; }
.personal-version.rejected strong { color: #b91c1c; }
.solution-facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); margin-top: 15px; }
.solution-facts > span { min-width: 0; padding: 0 10px; border-left: 1px solid #e4ecf4; }
.solution-facts > span:first-child { padding-left: 0; border-left: 0; }
.solution-facts > span:last-child { padding-right: 0; }
.solution-facts small, .solution-facts strong { display: block; }
.solution-facts small { color: #7b8da3; font-size: 10px; font-weight: 700; }
.solution-facts strong { min-width: 0; display: flex; align-items: center; gap: 4px; overflow: hidden; margin-top: 5px; color: #475569; font-size: 11px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.solution-facts strong.money { color: #dc2626; font-family: 'Cascadia Code', Consolas, monospace; font-size: 12px; font-variant-numeric: tabular-nums; }
.open-hint { display: flex; align-items: center; justify-content: flex-end; gap: 5px; margin-top: auto; padding-top: 18px; color: #2563eb; font-size: 11px; font-weight: 750; }
.solution-empty { min-height: 260px; display: flex; align-items: center; justify-content: center; flex-direction: column; gap: 8px; padding: 24px; color: #7b8da3; text-align: center; }
.empty-symbol { width: 46px; height: 46px; margin-bottom: 2px; }
.solution-empty strong { color: #334155; font-size: 14px; }
.solution-empty > span:not(.empty-symbol) { max-width: 250px; font-size: 11px; line-height: 1.65; }

@media (max-width: 520px) {
  .solution-summary { padding: 14px; }
  .solution-facts { grid-template-columns: 1fr; gap: 10px; }
  .solution-facts > span { padding: 0; border-left: 0; }
}
</style>
