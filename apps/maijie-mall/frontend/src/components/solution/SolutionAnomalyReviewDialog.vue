<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useMediaQuery } from '@vueuse/core'
import api from '../../api'

const props = defineProps({ modelValue: Boolean, solutionId: [Number, String], hasWorkingDraft: Boolean })
const emit = defineEmits(['update:modelValue', 'reviewed'])
const router = useRouter()
const isDesktop = useMediaQuery('(min-width: 768px)')
const dialogWidth = computed(() => isDesktop.value ? 'min(1160px, calc(100vw - 32px))' : '900px')
const tableMetrics = { quantityWidth: 90, quoteUnitWidth: 140, quoteTotalWidth: 160 }
const loading = ref(false)
const saving = ref(false)
const confirming = ref(false)
const data = ref(null)
const reason = ref('')
const originalReason = ref('')
const operation = ref('')
const noteRole = ref('')
const noteRoles = [
  { key: 'sales_manager', label: '销售经理' }, { key: 'sales_supervisor', label: '销售主管' },
  { key: 'business', label: '商务' }, { key: 'finance', label: '财务' },
]
const notes = computed(() => ({ ...(data.value?.review?.historicalRoleNotes || {}), ...(data.value?.review?.roleNotes || {}) }))
const canWriteRole = role => Boolean(data.value?.canWriteNoteRoles?.[role])
const completedCount = computed(() => noteRoles.filter(role => notes.value[role.key]?.content).length)
// The preview uses production APIs: disable old reset behavior until the
// independently retained explanations have been released on the backend.
const notesWritesBlocked = computed(() => Boolean(isDesktop.value && data.value?.review && !data.value?.supportsIndependentRoleNotes && (
  !data.value.review.versionMatches || data.value.review.revokedAt || Object.keys(data.value.review.historicalRoleNotes || {}).length
)))
const canConfirm = computed(() => Boolean(data.value?.canConfirm && !notesWritesBlocked.value))
const canEdit = computed(() => Boolean(data.value?.canEdit && !notesWritesBlocked.value))
const roleActionLabel = role => notes.value[role] ? '修改' : '填写'
const error = ref('')
const reasonError = ref('')
const reasonInput = ref(null)
const conflict = ref(false)
let sequence = 0
let requestKey = ''
let discardPromise = null
const busy = computed(() => saving.value || confirming.value)
const dirty = computed(() => reason.value !== originalReason.value)
const canSubmit = computed(() => !conflict.value && (operation.value === 'revoke' || canWriteRole(noteRole.value)) && ({ confirm: canConfirm.value, edit: canEdit.value, revoke: data.value?.canRevoke }[operation.value]))
const reasonLabel = computed(() => operation.value === 'revoke' ? '撤销原因' : `${noteRoles.find(role => role.key === noteRole.value)?.label || ''}异常说明`)
const submitLabel = computed(() => ({ confirm: '保存说明', edit: '保存修改', revoke: '确认撤销' }[operation.value] || ''))
const stateLabel = computed(() => ({
  pending: '待审核', confirmed_normal: '已确认非异常', invalidated: '审核已失效',
  revoked: '已撤销', normal: '当前版本无异常', unavailable: '非当前生效版本',
}[data.value?.status] || ''))
const formatTime = value => value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—'
const sourceLabel = value => ({ 'maijie-mall': '商城', 'crm-backend': 'CRM' }[value] || '外部系统')
const money = value => value == null ? '未填写' : Number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const quantity = value => value == null ? '—' : Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 3 })
const message = e => e?.response?.data?.message || e?.message || '请求失败，请重试'

async function load() {
  const current = ++sequence
  loading.value = true
  error.value = ''
  data.value = null
  try {
    const response = await api.get(`/solutions/${props.solutionId}/anomaly-review`)
    if (current !== sequence) return
    data.value = response.data
    conflict.value = false
    operation.value = ''
    noteRole.value = ''
    reason.value = ''
    originalReason.value = ''
    requestKey = crypto.randomUUID()
  } catch (e) {
    if (current === sequence) error.value = message(e)
  } finally {
    if (current === sequence) loading.value = false
  }
}

watch(() => [props.modelValue, props.solutionId], ([open]) => {
  if (!open) { sequence++; return }
  reason.value = ''
  originalReason.value = ''
  operation.value = ''
  reasonError.value = ''
  conflict.value = false
  requestKey = crypto.randomUUID()
  load()
})

async function allowClose() {
  if (busy.value) return false
  if (!dirty.value) return true
  if (!discardPromise) {
    discardPromise = ElMessageBox.confirm('当前填写的内容尚未保存，离开后将丢失。', '是否放弃修改', {
      confirmButtonText: '确认放弃', cancelButtonText: '继续编辑', type: 'warning',
      confirmButtonClass: 'el-button--danger', cancelButtonClass: 'el-button--primary',
      closeOnClickModal: false, closeOnPressEscape: false,
    }).then(() => true).catch(() => false).finally(() => { discardPromise = null })
  }
  return discardPromise
}
async function close(done) {
  if (discardPromise || !(await allowClose())) return
  reason.value = ''
  emit('update:modelValue', false)
  if (typeof done === 'function') done()
}
const removeGuard = router.beforeEach(async () => {
  if (!props.modelValue) return true
  if (!(await allowClose())) return false
  reason.value = ''
  emit('update:modelValue', false)
  return true
})
function beforeUnload(event) {
  if (props.modelValue && (busy.value || dirty.value)) {
    event.preventDefault()
    event.returnValue = ''
  }
}
window.addEventListener('beforeunload', beforeUnload)
onBeforeUnmount(() => {
  sequence++
  removeGuard()
  window.removeEventListener('beforeunload', beforeUnload)
})

async function begin(action, role = '') {
  if (busy.value || conflict.value || !(await allowClose())) return
  operation.value = action
  noteRole.value = role
  originalReason.value = action === 'edit' ? notes.value[role]?.content || '' : ''
  reason.value = originalReason.value
  reasonError.value = ''
  error.value = ''
  requestKey = crypto.randomUUID()
  await nextTick()
  reasonInput.value?.focus()
}
async function cancelEdit() {
  if (!(await allowClose())) return
  operation.value = ''
  noteRole.value = ''
  reason.value = ''
  originalReason.value = ''
  reasonError.value = ''
}
async function reload() {
  if (!(await allowClose())) return
  await load()
}
async function confirm() {
  if (busy.value || !canSubmit.value) return
  if (!reason.value.trim()) {
    reasonError.value = `请填写${reasonLabel.value}`
    await nextTick()
    reasonInput.value?.focus()
    return
  }
  reasonError.value = ''
  error.value = ''
  if (operation.value === 'revoke') {
    confirming.value = true
    try {
      await ElMessageBox.confirm('撤销后，商城和 CRM 将按系统规则重新显示异常，原审核记录仍会保留。', '确认撤销审核', {
        confirmButtonText: '确认撤销', cancelButtonText: '取消', type: 'warning',
        confirmButtonClass: 'el-button--danger', closeOnClickModal: false,
      })
    } catch { return }
    finally { confirming.value = false }
  }
  saving.value = true
  try {
    const action = operation.value
    const response = await api.post(`/solutions/${props.solutionId}/anomaly-review/${action}`, {
      reason: reason.value.trim(), contentRevision: data.value.contentRevision, requestKey,
      reviewRevision: data.value.review?.revision || 0,
      noteRole: noteRole.value,
    })
    data.value = response.data
    reason.value = ''
    originalReason.value = ''
    operation.value = ''
    noteRole.value = ''
    requestKey = crypto.randomUUID()
    emit('reviewed', response.data)
    ElMessage.success(action === 'revoke' ? '审核已撤销' : response.data.status === 'confirmed_normal' ? '四栏已填齐，已确认非异常' : '说明已保存，待其他岗位填写')
  } catch (e) {
    error.value = message(e)
    if (e?.response?.status === 409) conflict.value = true
  } finally { saving.value = false }
}
</script>

<template>
  <el-dialog :model-value="modelValue" title="方案异常审核" :width="dialogWidth" append-to-body
    :before-close="close" :close-on-click-modal="!busy" :close-on-press-escape="!busy"
    :show-close="!busy" @opened="reasonInput?.focus()">
    <div class="anomaly-review-detail" :aria-busy="loading || saving">
      <p v-if="loading" role="status">正在读取方案异常…</p>
      <template v-if="data">
        <div class="review-heading">
          <div><strong>{{ data.projectName }}</strong><p>{{ data.solutionName }} · V{{ data.versionNo }}</p></div>
          <el-tag :type="data.status === 'confirmed_normal' ? 'success' : 'warning'">{{ stateLabel }}</el-tag>
        </div>
        <p class="review-hint">销售经理、销售主管、商务、财务分别维护自己的说明，每次修改保留记录。</p>
        <p v-if="isDesktop" class="review-hint">保存只更新所选岗位，其他岗位的说明、填写人和时间保持不变。</p>
        <p v-if="isDesktop" class="review-hint">方案变化或审核失效不影响已填写说明，无需原岗位再次确认。</p>
        <el-alert v-if="notesWritesBlocked" type="info" :closable="false" title="当前仅可查看说明，请待功能发布后再编辑。" />
        <el-alert v-if="isDesktop && hasWorkingDraft" type="warning" :closable="false" show-icon
          :title="`当前存在方案工作草稿。本次审核对应已保存的 V${data.versionNo}，草稿内容不参与审核。`" />
        <el-table :data="data.anomalies" max-height="280" empty-text="当前版本没有检测到异常产品" aria-label="异常产品明细">
          <el-table-column prop="productName" label="产品" min-width="150" />
          <el-table-column prop="classroomType" label="教室" min-width="95" />
          <el-table-column v-if="isDesktop" label="总数量" :width="tableMetrics.quantityWidth" align="right">
            <template #header><span title="项目销售按单间数量 × 教室数量计算；产品销售按清单数量计算。">总数量</span></template>
            <template #default="{ row }">{{ quantity(row.totalQuantity) }}</template>
          </el-table-column>
          <el-table-column label="异常原因" min-width="180"><template #default="{ row }">{{ row.reasons.join('、') }}</template></el-table-column>
          <el-table-column label="A1 单价" width="105" align="right"><template #default="{ row }">{{ money(row.a1UnitPrice) }}</template></el-table-column>
          <el-table-column :label="isDesktop ? '业务员报价单价' : '业务员报价'" :width="isDesktop ? tableMetrics.quoteUnitWidth : 110" align="right"><template #default="{ row }">{{ money(row.quoteUnitPrice) }}</template></el-table-column>
          <el-table-column v-if="isDesktop" label="业务员报价金额" :width="tableMetrics.quoteTotalWidth" align="right">
            <template #header><span title="业务员报价金额 = 业务员报价单价 × 总数量">业务员报价金额</span></template>
            <template #default="{ row }">{{ money(row.quoteTotal) }}</template>
          </el-table-column>
          <el-table-column label="毛利率" width="85" align="right"><template #default="{ row }">{{ row.grossMarginRate == null ? '—' : `${Number(row.grossMarginRate).toFixed(2)}%` }}</template></el-table-column>
        </el-table>
        <section class="review-record" aria-label="四岗位异常说明">
          <h3>异常说明 · 已填写 {{ completedCount }}/4</h3>
          <div class="role-notes-grid">
            <section v-for="role in noteRoles" :key="role.key" class="role-note" :aria-label="`${role.label}说明`">
              <header>
                <strong>{{ role.label }}</strong>
                <el-tag :type="notes[role.key]?.content ? 'success' : 'info'" size="small">{{ notes[role.key]?.content ? '已填写' : '待填写' }}</el-tag>
                <el-button v-if="canWriteRole(role.key) && !conflict && (notes[role.key] ? canEdit : canConfirm)"
                  link type="primary" :disabled="busy" :aria-label="`${roleActionLabel(role.key)}${role.label}说明`"
                  @click="begin(notes[role.key] ? 'edit' : 'confirm', role.key)">{{ roleActionLabel(role.key) }}</el-button>
              </header>
              <p class="reason-text">{{ notes[role.key]?.content || '尚未填写' }}</p>
              <p v-if="notes[role.key]" class="review-hint">{{ notes[role.key].userName }} · {{ formatTime(notes[role.key].writtenAt) }}</p>
            </section>
          </div>
          <p v-if="data.status === 'invalidated'" role="status">原审核结论已失效；各岗位说明仍保留，无需再次确认。</p>
          <p v-if="data.status === 'revoked'" role="status">审核已撤销，系统异常判断已恢复；各岗位已填写说明仍保留。</p>
        </section>
        <div v-if="operation || dirty" class="review-reason">
          <label for="anomaly-review-reason">{{ reasonLabel }} <span aria-hidden="true">*</span></label>
          <el-input id="anomaly-review-reason" ref="reasonInput" v-model="reason" type="textarea" :rows="3"
            :maxlength="2000" show-word-limit :disabled="busy" aria-required="true"
            :aria-invalid="Boolean(reasonError)" aria-describedby="anomaly-reason-error"
            :placeholder="operation === 'revoke' ? '请说明撤销本次审核的原因' : `请填写${reasonLabel}`" @input="reasonError = ''" />
          <p v-if="reasonError" id="anomaly-reason-error" class="review-error" role="alert">{{ reasonError }}</p>
        </div>
        <p v-else-if="data.status === 'pending' && !Object.values(data.canWriteNoteRoles || {}).some(Boolean) && !conflict" class="review-hint">当前账号可查看说明，没有岗位填写权限。</p>
        <section v-if="data.history?.length" class="review-history" aria-label="操作历史">
          <h3>操作历史</h3>
          <ol>
            <li v-for="entry in data.history" :key="entry.id">
              <div><strong>{{ entry.label }}{{ entry.noteRoleLabel ? `（${entry.noteRoleLabel}）` : '' }}</strong> · {{ entry.operatorName }} <span v-if="entry.actorName">（代理：{{ entry.actorName }}）</span></div>
              <p class="review-hint">{{ formatTime(entry.createdAt) }} · {{ sourceLabel(entry.sourceService) }}</p>
              <p v-if="entry.action === 'edit_anomaly_review'" class="reason-text">修改前：{{ entry.previousReason }}</p>
              <p class="reason-text">{{ entry.action === 'edit_anomaly_review' ? '修改后：' : '' }}{{ entry.reason }}</p>
            </li>
          </ol>
        </section>
      </template>
      <p v-if="error" class="review-error" role="alert">{{ error }}</p>
      <el-button v-if="!loading && (conflict || (!data && error))" :disabled="busy" @click="reload">重新读取</el-button>
    </div>
    <template #footer>
      <el-button :disabled="busy" @click="close()">关闭</el-button>
      <template v-if="operation">
        <el-button :disabled="busy" @click="cancelEdit">取消</el-button>
      </template>
      <template v-else>
        <el-button v-if="data?.canRevoke && !conflict" type="danger" plain :disabled="busy" @click="begin('revoke')">撤销审核</el-button>
      </template>
      <el-button v-if="canSubmit" :type="operation === 'revoke' ? 'danger' : 'primary'" :loading="saving" :disabled="loading || busy || (operation === 'edit' && !dirty)" @click="confirm">{{ submitLabel }}</el-button>
      <el-button v-else-if="!operation && data?.status === 'confirmed_normal'" type="primary" disabled>已确认非异常</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.anomaly-review-detail { display: grid; gap: 16px; color: var(--el-text-color-regular); font-size: 13px; }
.review-heading { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; }
.review-heading strong { font-size: 16px; color: var(--el-text-color-primary); }
.review-heading p, .review-hint { margin: 6px 0 0; color: var(--el-text-color-secondary); line-height: 1.6; }
.review-record { padding: 16px; border: 1px solid var(--el-border-color); border-radius: var(--el-border-radius-base); background: var(--el-fill-color-light); }
.review-record h3 { margin: 0 0 12px; font-size: 14px; }
.role-notes-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.role-note { min-width: 0; border-top: 1px solid var(--el-border-color); padding-top: 12px; }
.role-note header { display: flex; align-items: center; gap: 8px; }
.role-note header .el-button { margin-left: auto; }
.role-note .reason-text { overflow-wrap: anywhere; line-height: 1.6; }
.review-record dl { display: grid; grid-template-columns: 90px minmax(0, 1fr); gap: 8px 12px; margin: 0; }
.review-record dt { color: var(--el-text-color-secondary); }
.review-record dd { margin: 0; overflow-wrap: anywhere; }
.reason-text { white-space: pre-wrap; }
.review-reason { display: grid; gap: 8px; }
.review-reason label { font-weight: 600; }
.review-reason label span, .review-error { color: var(--el-color-danger); }
.review-error { margin: 0; }
.review-history h3 { margin: 0 0 12px; font-size: 14px; }
.review-history ol { list-style: none; margin: 0; padding: 0; }
.review-history li { border-left: 2px solid var(--el-border-color); padding: 0 0 16px 16px; }
.review-history li:last-child { padding-bottom: 0; }
.review-history .reason-text { margin: 8px 0 0; overflow-wrap: anywhere; }
</style>
