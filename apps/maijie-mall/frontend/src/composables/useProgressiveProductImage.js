import { computed, ref, shallowRef, toValue, watch } from 'vue'

const LOADED_IMAGE_HISTORY_LIMIT = 32

// Only the active picture is upgraded. Keep the thumbnail visible while the
// clear image or original downloads and decodes, including on slower devices.
export function useProgressiveProductImage(thumbnail, preferred, enabled = () => true) {
  // Retain only successful URLs, never full-resolution Image objects. Revisiting
  // a decoded picture must not first downgrade it to its small fallback.
  const loaded = shallowRef(new Set())
  const loading = ref(false)
  const key = computed(() => toValue(preferred) || toValue(thumbnail) || '')
  const url = computed(() => loaded.value.has(key.value)
    ? key.value : toValue(thumbnail) || '')

  watch([key, () => toValue(enabled)],
    ([requestKey, active], _, onCleanup) => {
      const fallback = toValue(thumbnail)
      const target = toValue(preferred)
      loading.value = false
      if (!active || !target || target === fallback || loaded.value.has(requestKey)) return
      const image = new Image()
      let cancelled = false
      loading.value = true
      image.decoding = 'async'
      image.onload = async () => {
        try { await image.decode() } catch { /* onload already established a usable image */ }
        if (cancelled || requestKey !== key.value || !image.naturalWidth) return
        const history = new Set([...loaded.value].slice(-(LOADED_IMAGE_HISTORY_LIMIT - 1)))
        history.add(requestKey)
        loaded.value = history
        loading.value = false
      }
      image.onerror = () => {
        if (!cancelled) loading.value = false
      }
      onCleanup(() => {
        cancelled = true
        image.onload = null
        image.onerror = null
        image.removeAttribute('src')
      })
      image.src = target
    }, { immediate: true })

  return { url, loading }
}
