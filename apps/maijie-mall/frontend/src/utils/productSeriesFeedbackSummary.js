import { computed, onBeforeUnmount, onMounted, ref, unref, watch } from 'vue'
import { apiGet } from '../api'
import {
  isMallProductRequirementOpen,
  MALL_PRODUCT_REQUIREMENT_CREATED_EVENT,
  MALL_PRODUCT_FEEDBACK_WORKFLOW_CHANGED_EVENT,
} from './productFeedback'
import { MALL_CATEGORY_PROPOSAL_SOURCE_ID, mallSeriesProposalIdentity, mallSeriesProposalRecords } from './productSeriesFeedback'

export function useProductSeriesFeedbackSummary(scope) {
  const openCount = ref(null)
  const error = ref('')
  const identity = computed(() => mallSeriesProposalIdentity(unref(scope)))
  let sequence = 0
  let timer

  async function refresh() {
    const current = ++sequence
    const requestedScope = unref(scope)
    if (!requestedScope) return
    try {
      const response = await apiGet('/api/maijie-mall/product-requirements', { ...requestedScope, scope: 'all' })
      if (current !== sequence) return
      if (!Array.isArray(response?.data?.items)) throw new Error('分类提议返回格式错误')
      openCount.value = mallSeriesProposalRecords(response.data.items, requestedScope).filter(isMallProductRequirementOpen).length
      error.value = ''
    } catch (reason) {
      if (current === sequence) {
        openCount.value = null
        error.value = reason.message || '分类提议数量加载失败'
      }
    }
  }

  function setSummary(summary) {
    if (mallSeriesProposalIdentity(summary?.seriesScope) !== identity.value) return
    sequence += 1
    openCount.value = summary.openCount
    error.value = ''
  }

  function changed(event) {
    if (event.detail?.sourceId === MALL_CATEGORY_PROPOSAL_SOURCE_ID) refresh()
  }

  watch(identity, () => { openCount.value = null; error.value = ''; refresh() }, { immediate: true })
  onMounted(() => {
    window.addEventListener('focus', refresh)
    window.addEventListener(MALL_PRODUCT_REQUIREMENT_CREATED_EVENT, changed)
    window.addEventListener(MALL_PRODUCT_FEEDBACK_WORKFLOW_CHANGED_EVENT, changed)
    timer = window.setInterval(refresh, 60_000)
  })
  onBeforeUnmount(() => {
    sequence += 1
    window.clearInterval(timer)
    window.removeEventListener('focus', refresh)
    window.removeEventListener(MALL_PRODUCT_REQUIREMENT_CREATED_EVENT, changed)
    window.removeEventListener(MALL_PRODUCT_FEEDBACK_WORKFLOW_CHANGED_EVENT, changed)
  })
  return { openCount, error, refresh, setSummary }
}
