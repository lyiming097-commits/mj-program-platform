import { computed, onMounted, onUnmounted, ref } from 'vue'
import api from '../api'
import { auxiliaryFeeValidationMessage, normalizeAuxiliaryFees } from '../utils/auxiliaryFees'

// Public fees have their own revision and queue. They never trigger or read a
// personal product draft, and a conflict never silently retries with a newer
// revision (which would overwrite the other editor).
export function usePublicAuxiliaryFees({ fees, editable, convert }) {
  const revision = ref(0)
  const state = ref('')
  const error = ref('')
  const saved = ref('')
  const solutionId = ref(null)
  let generation = 0
  let timer
  let pollTimer
  let request = null
  const signature = () => JSON.stringify(normalizeAuxiliaryFees(fees.value))
  const pending = computed(() => Boolean(solutionId.value && saved.value && signature() !== saved.value))
  const hasPublic = computed(() => revision.value > 0)
  const statusText = computed(() => {
    if (error.value) return error.value
    if (pending.value && auxiliaryFeeValidationMessage(fees.value)) return '请填写完整费用名称后自动保存'
    if (state.value === 'saving') return '正在自动保存…'
    if (pending.value) return '等待自动保存…'
    return solutionId.value ? '辅助费用自动保存，项目可见用户均可查看' : ''
  })

  function accept(value) {
    fees.value = convert(value.auxiliary_fees || {})
    revision.value = Number(value.revision || 0)
    saved.value = signature()
    error.value = ''
    state.value = 'saved'
  }

  async function initialize(id, value) {
    generation += 1
    clearTimeout(timer)
    solutionId.value = id || null
    request = null
    saved.value = ''
    revision.value = 0
    state.value = ''
    error.value = ''
    if (!solutionId.value) return
    const current = generation
    if (!value) value = (await api.get(`/solutions/${solutionId.value}/auxiliary-fees`)).data
    if (current === generation) accept(value)
  }

  function schedule() {
    clearTimeout(timer)
    if (!solutionId.value || !editable() || !pending.value || error.value) return
    state.value = 'pending'
    timer = setTimeout(() => { flush().catch(() => {}) }, 600)
  }

  function publishLegacy(value) {
    if (hasPublic.value || !editable()) return
    fees.value = convert(value)
    // Persist existing/template-derived fees once, even when they equal the
    // old version fallback. Subsequent loads always prefer the public record.
    saved.value = '{}'
    schedule()
  }

  async function flush() {
    clearTimeout(timer)
    if (request) return request
    if (!pending.value) return
    const validation = auxiliaryFeeValidationMessage(fees.value)
    if (validation) throw new Error(validation)
    if (error.value) throw new Error(error.value)
    if (!editable()) throw new Error('当前方案不能修改辅助费用')
    const current = generation
    const id = solutionId.value
    const worker = (async () => {
      while (current === generation && pending.value) {
        const next = normalizeAuxiliaryFees(fees.value)
        const sent = JSON.stringify(next)
        const validation = auxiliaryFeeValidationMessage(next)
        if (validation) throw new Error(validation)
        state.value = 'saving'
        try {
          const response = await api.put(`/solutions/${id}/auxiliary-fees`, {
            auxiliary_fees: next, revision: revision.value,
          })
          if (current !== generation) return
          revision.value = Number(response.data.revision)
          saved.value = JSON.stringify(normalizeAuxiliaryFees(convert(response.data.auxiliary_fees)))
          if (signature() === sent) fees.value = convert(response.data.auxiliary_fees)
          state.value = 'saved'
        } catch (reason) {
          if (current !== generation) return
          const conflict = reason?.code === 'AUXILIARY_FEES_CONFLICT' || reason?.response?.data?.code === 'AUXILIARY_FEES_CONFLICT'
          state.value = conflict ? 'conflict' : 'error'
          error.value = conflict ? '辅助费用已被他人更新，请重新读取后修改' : (reason?.response?.data?.message || '辅助费用未保存，请检查网络后重试')
          throw new Error(error.value)
        }
      }
    })()
    request = worker
    try { await worker } finally { if (request === worker) request = null }
  }

  async function retry() {
    if (state.value === 'conflict') return
    error.value = ''
    await flush()
  }

  async function refresh(force = false) {
    if (!solutionId.value || request || (!force && (pending.value || error.value || document.hidden))) return
    const current = generation
    const before = signature()
    const response = await api.get(`/solutions/${solutionId.value}/auxiliary-fees`)
    if (current === generation && Number(response.data.revision || 0) >= revision.value
      && before === signature() && (force || !pending.value)) accept(response.data)
  }

  function backgroundRefresh() { refresh().catch(() => {}) }
  function protectUnload(event) {
    if (!pending.value && !request) return
    event.preventDefault()
    event.returnValue = ''
  }
  onMounted(() => {
    pollTimer = setInterval(backgroundRefresh, 30000)
    window.addEventListener('focus', backgroundRefresh)
    document.addEventListener('visibilitychange', backgroundRefresh)
    window.addEventListener('beforeunload', protectUnload)
  })
  onUnmounted(() => {
    generation += 1
    clearTimeout(timer)
    clearInterval(pollTimer)
    window.removeEventListener('focus', backgroundRefresh)
    document.removeEventListener('visibilitychange', backgroundRefresh)
    window.removeEventListener('beforeunload', protectUnload)
  })
  return { revision, hasPublic, pending, state, error, statusText, initialize, accept, schedule, publishLegacy, flush, retry, refresh }
}
