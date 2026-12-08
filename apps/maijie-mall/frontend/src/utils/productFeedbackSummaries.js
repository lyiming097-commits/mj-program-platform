import { computed, onBeforeUnmount, onMounted, shallowRef, unref, watch } from 'vue'
import { apiPost } from '../api'
import {
  indexMallProductFeedbackOpenCounts,
  MALL_PRODUCT_FEEDBACK_WORKFLOW_CHANGED_EVENT,
  MALL_PRODUCT_REQUIREMENT_CREATED_EVENT,
  mallProductFeedbackSourceId,
  mallProductFeedbackSourceIds,
  mallProductRequirementScopes,
} from './productFeedback'

const SUMMARY_REFRESH_INTERVAL_MS = 60_000

function enabledValue(enabled) {
  return typeof enabled === 'function' ? Boolean(enabled()) : Boolean(unref(enabled))
}

export function useProductFeedbackSummaries(products, { enabled = true } = {}) {
  const openCounts = shallowRef({})
  const sourceIds = computed(() => mallProductFeedbackSourceIds(unref(products)))
  let requestSequence = 0
  let refreshTimer = null

  function openCountFor(product) {
    const sourceId = mallProductFeedbackSourceId(product)
    return Math.max(0, Number(openCounts.value[sourceId]) || 0)
  }

  function setOpenCount({ sourceId, openCount } = {}) {
    const normalizedSourceId = String(sourceId || '').trim()
    if (!normalizedSourceId) return
    openCounts.value = {
      ...openCounts.value,
      [normalizedSourceId]: Math.max(0, Number(openCount) || 0),
    }
  }

  async function refresh() {
    const requestedSourceIds = sourceIds.value
    if (!enabledValue(enabled) || !requestedSourceIds.length) {
      requestSequence += 1
      return
    }
    const sequence = ++requestSequence
    try {
      const response = await apiPost('/api/maijie-mall/product-requirements/status-records', {
        sourceIds: requestedSourceIds,
        sources: mallProductRequirementScopes(unref(products)),
      })
      if (sequence !== requestSequence) return
      const nextCounts = { ...openCounts.value }
      for (const sourceId of requestedSourceIds) nextCounts[sourceId] = 0
      Object.assign(nextCounts, indexMallProductFeedbackOpenCounts(response?.data?.items))
      openCounts.value = nextCounts
    } catch {
      // Requirement counts are supplementary and must never block the catalog.
    }
  }

  function handleRequirementChanged(event) {
    const sourceId = String(event?.detail?.sourceId || '').trim()
    if (sourceId && !sourceIds.value.includes(sourceId)) return
    refresh()
  }

  watch(
    [sourceIds, () => enabledValue(enabled)],
    ([, isEnabled]) => {
      if (isEnabled) refresh()
      else requestSequence += 1
    },
    { immediate: true },
  )

  onMounted(() => {
    window.addEventListener('focus', refresh)
    window.addEventListener(MALL_PRODUCT_REQUIREMENT_CREATED_EVENT, handleRequirementChanged)
    window.addEventListener(MALL_PRODUCT_FEEDBACK_WORKFLOW_CHANGED_EVENT, handleRequirementChanged)
    refreshTimer = window.setInterval(refresh, SUMMARY_REFRESH_INTERVAL_MS)
  })

  onBeforeUnmount(() => {
    requestSequence += 1
    window.clearInterval(refreshTimer)
    window.removeEventListener('focus', refresh)
    window.removeEventListener(MALL_PRODUCT_REQUIREMENT_CREATED_EVENT, handleRequirementChanged)
    window.removeEventListener(MALL_PRODUCT_FEEDBACK_WORKFLOW_CHANGED_EVENT, handleRequirementChanged)
  })

  return { openCountFor, refresh, setOpenCount }
}
