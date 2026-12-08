<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { apiGet, apiPut } from '../api'
import { confirmDiscardChanges } from '../utils/unsavedChanges'

const props = defineProps({ suspended: Boolean })
const emit = defineEmits(['saved', 'dirty-change', 'busy-change'])
const standardOptions = ['经济型商品', '普通商品', '推荐商品', '性价比王', '明星商品']
const partnerOptions = ['主推', '次推', '备选', '待评估']
const isPartner = row => row?.productDomain === '合作设备' || row?.representativeProduct?.productDomain === '合作设备'
const itemOptions = row => row?.commodityAttributeOptions || (isPartner(row) ? partnerOptions : standardOptions)
const options = computed(() => itemOptions(item.value))
const pendingRelease = computed(() => isPartner(item.value) && !item.value?.commodityAttributeOptions)
const visible = ref(false)
const item = ref(null)
const draft = ref('普通商品')
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const conflict = ref(false)
const form = ref(null)
let commodityId = 0
let requestId = 0
let trigger = null
let confirming = false
const dirty = computed(() => visible.value && Boolean(item.value) && draft.value !== item.value.commodityAttribute)
const busy = computed(() => visible.value && saving.value)
watch(dirty, value => emit('dirty-change', value), { immediate: true })
watch(busy, value => emit('busy-change', value), { immediate: true })

function focusChoice() {
  const choice = form.value?.querySelector('input:checked') || form.value?.querySelector('input')
  choice?.focus()
}
async function read() {
  const id = ++requestId
  loading.value = true
  error.value = ''
  item.value = null
  try {
    const response = await apiGet(`/api/product-archive/commodities/${commodityId}/`)
    if (id !== requestId || !visible.value) return
    const row = response.item
    if (!row?.revision) throw new Error('商品资料不完整，请重新加载')
    const attribute = isPartner(row) && row.commodityAttribute === '普通商品' ? '待评估' : row.commodityAttribute
    if (!itemOptions(row).includes(attribute)) throw new Error('商品资料不完整，请重新加载')
    item.value = { ...row, commodityAttribute: attribute }
    draft.value = attribute
    conflict.value = false
    await nextTick()
    focusChoice()
  } catch (cause) {
    if (id === requestId && visible.value) error.value = cause.message || '读取失败，请重试'
  } finally {
    if (id === requestId) loading.value = false
  }
}
function open(id, element) {
  if (visible.value) return
  commodityId = id
  trigger = element
  visible.value = true
  conflict.value = false
  void read()
}
function discard() {
  if (saving.value) return
  ++requestId
  visible.value = false
  item.value = null
  error.value = ''
}
async function confirmDiscard() {
  if (confirming || props.suspended) return false
  confirming = true
  try { return await confirmDiscardChanges({ title: '是否放弃修改' }) }
  finally { confirming = false }
}
async function beforeClose(done) {
  if (saving.value || confirming || props.suspended) return
  if (dirty.value && !(await confirmDiscard())) return
  ++requestId
  done()
}
function close() { void beforeClose(() => { visible.value = false }) }
async function reload() {
  if (saving.value || loading.value) return
  if (dirty.value && !(await confirmDiscard())) return
  await read()
}
async function save() {
  if (pendingRelease.value || !options.value.includes(draft.value) || !item.value || !dirty.value || saving.value || loading.value || conflict.value || props.suspended) return
  saving.value = true
  error.value = ''
  try {
    // PUT's optional fields stay omitted. PATCH merges a scoped full snapshot,
    // which can otherwise rewrite bindings or a restricted representative.
    const { revision, name, shortName, status } = item.value
    const response = await apiPut(`/api/product-archive/commodities/${commodityId}/`, {
      revision, name, shortName, status, commodityAttribute: draft.value,
    })
    if (!response.item?.revision) throw new Error('未收到保存结果，请重新加载核对')
    item.value = response.item
    draft.value = response.item.commodityAttribute
    emit('saved', response.item)
    visible.value = false
    ElMessage.success('商品属性已保存')
  } catch (cause) {
    conflict.value = cause.status === 409
    error.value = conflict.value ? '商品已发生变化，当前选择已保留。请重新加载后核对再保存。' : cause.message || '保存失败，请重试'
  } finally { saving.value = false }
}
function beforeUnload(event) {
  if (!dirty.value && !saving.value) return
  event.preventDefault()
  event.returnValue = ''
}
function restoreFocus() { if (trigger?.isConnected) trigger.focus() }
onMounted(() => window.addEventListener('beforeunload', beforeUnload))
onBeforeUnmount(() => { ++requestId; window.removeEventListener('beforeunload', beforeUnload) })
defineExpose({ open, discard })
</script>

<template>
  <el-dialog v-model="visible" title="设置商品属性" width="min(460px, 92vw)" append-to-body
    :z-index="170" :inert="suspended || undefined"
    class="modern-dialog" :before-close="beforeClose" :close-on-press-escape="!saving && !suspended"
    :close-on-click-modal="!saving && !suspended" :show-close="!saving"
    data-ai-dialog="mall.commodity-attribute" @opened="focusChoice" @closed="restoreFocus">
    <p v-if="loading" role="status">正在读取商品属性…</p>
    <form v-else-if="item" ref="form" @submit.prevent="save">
      <p class="commodity-name">{{ item.shortName || item.name }}</p>
      <fieldset :disabled="saving || suspended">
        <legend>商品属性</legend>
        <label v-for="option in options" :key="option">
          <input v-model="draft" type="radio" name="commodity-attribute" :value="option" />
          <span>{{ option }}</span>
        </label>
      </fieldset>
      <p v-if="pendingRelease" class="commodity-note" role="status">合作设备的新选项待发布后可保存，当前仅预览。</p>
      <p v-else class="commodity-note">保存后同步到产品档案的商品属性。</p>
    </form>
    <p v-if="error" role="alert" class="commodity-error">{{ error }}</p>
    <template #footer>
      <el-button v-if="error" :disabled="saving || loading || suspended" @click="reload">重新加载</el-button>
      <el-button :disabled="saving || suspended" @click="close">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="!dirty || loading || conflict || suspended || pendingRelease" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.commodity-name { margin: 0 0 16px; color: #0f172a; font-weight: 600; }
fieldset { display: grid; gap: 12px; border: 0; padding: 0; margin: 0; }
legend { margin-bottom: 12px; color: #475569; }
label { display: flex; align-items: center; gap: 8px; cursor: pointer; }
input { accent-color: #2563eb; width: 16px; height: 16px; margin: 0; }
.commodity-note { margin: 20px 0 0; color: #64748b; font-size: 13px; }
.commodity-error { color: #dc2626; margin: 12px 0 0; }
</style>
