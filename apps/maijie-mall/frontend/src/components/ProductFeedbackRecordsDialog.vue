<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch, watchEffect } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ChevronDown, LoaderCircle, Pencil, Trash2 } from 'lucide-vue-next'
import { apiDelete, apiGet } from '../api'
import { confirmDiscardChanges } from '../utils/unsavedChanges'
import {
  buildMallProductFeedbackContext,
  isMallProductRequirementOpen,
  MALL_PRODUCT_REQUIREMENT_REJECTED_STAGE,
  MALL_PRODUCT_FEEDBACK_WORKFLOW_CHANGED_EVENT,
  mallProductRequirementArchiveIds,
  mallProductRequirementDisplayTitle,
  mallProductRequirementImageUrl,
  mallProductRequirementStage,
  mallProductRequirementStages,
  mallProductRequirementVisibleRecords,
} from '../utils/productFeedback'
import ProductFeedbackCreateForm from './ProductFeedbackCreateForm.vue'
import { mallSeriesProposalIdentity, mallSeriesProposalLabel, mallSeriesProposalRecords } from '../utils/productSeriesFeedback'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  product: { type: Object, default: null },
  initialTab: { type: String, default: 'create' },
  seriesScope: { type: Object, default: null },
  suspended: { type: Boolean, default: false },
})

const emit = defineEmits(['update:modelValue', 'summary', 'dirty-change', 'busy-change'])

const feedbackContext = computed(() => props.seriesScope
  ? { ...props.seriesScope, sourceLabel: mallSeriesProposalLabel(props.seriesScope) }
  : buildMallProductFeedbackContext(props.product))
const contextIdentity = computed(() => props.seriesScope ? mallSeriesProposalIdentity(props.seriesScope) : feedbackContext.value.sourceId)
const productName = computed(() => feedbackContext.value.sourceLabel || '当前商品')
const activeSection = ref('create')
const activeStage = ref('全部阶段')
const createFormRef = ref(null)
const resubmitFormRef = ref(null)
const resubmitRecord = ref(null)
const loadingEditId = ref(0)
const editError = ref('')
const editErrorId = ref(0)
const deletingId = ref(0)
const deleteError = ref('')
const deleteErrorId = ref(0)
let editTrigger = null
const expandedRequirementId = ref(0)
const records = reactive({ mine: [], all: [] })
const loading = reactive({ mine: false, all: false })
const errors = reactive({ mine: '', all: '' })
const formState = reactive({ createDirty: false, createBusy: false, resubmitDirty: false, resubmitBusy: false })
let requestSequence = 0

const currentScope = computed(() => activeSection.value === 'mine' ? 'mine' : 'all')
const currentRecords = computed(() => mallProductRequirementVisibleRecords(
  records[currentScope.value], currentScope.value,
))
const currentLoading = computed(() => loading[currentScope.value])
const currentError = computed(() => errors[currentScope.value])
const visibleRecords = computed(() => (
  activeStage.value === '全部阶段'
    ? currentRecords.value
    : currentRecords.value.filter(item => mallProductRequirementStage(item.stage) === activeStage.value)
))
const openTotal = computed(() => records.all.filter(isMallProductRequirementOpen).length)
const stageTabs = computed(() => ['全部阶段', ...mallProductRequirementStages(currentScope.value)].map(stage => ({
  stage,
  count: stage === '全部阶段'
    ? currentRecords.value.length
    : currentRecords.value.filter(item => mallProductRequirementStage(item.stage) === stage).length,
})))

function normalizedSection(value) {
  if (value === 'open') return 'all'
  return ['create', 'mine', 'all'].includes(value) ? value : 'create'
}

async function confirmDiscardIfNeeded() {
  if (props.suspended) return false
  if (props.seriesScope && (deletingId.value || loadingEditId.value)) return false
  if (props.seriesScope && !['create', 'resubmit'].includes(activeSection.value)) return true
  const form = activeSection.value === 'resubmit' ? resubmitFormRef.value : createFormRef.value
  if (form?.isSaving?.()) return false
  if (!form?.hasUnsavedChanges?.()) return true
  return confirmDiscardChanges({
    message: '当前填写的提议尚未提交，退出后将不会保留。',
  })
}

async function requestClose() {
  if (await confirmDiscardIfNeeded()) {
    createFormRef.value?.resetForm?.()
    emit('update:modelValue', false)
  }
}

async function beforeClose(done) {
  if (await confirmDiscardIfNeeded()) {
    createFormRef.value?.resetForm?.()
    done()
  }
}

function discard() {
  createFormRef.value?.resetForm?.()
  resubmitFormRef.value?.resetForm?.()
  emit('update:modelValue', false)
  emit('dirty-change', false)
}

function beforeUnload(event) {
  if (!props.modelValue || !props.seriesScope) return
  const form = activeSection.value === 'resubmit' ? resubmitFormRef.value : createFormRef.value
  if (form?.isSaving?.() || form?.hasUnsavedChanges?.()) {
    event.preventDefault()
    event.returnValue = ''
  }
}
// Host navigation receives the same dirty/busy state as the active series form.
watchEffect(() => {
  if (!props.seriesScope) return
  const prefix = activeSection.value === 'resubmit' ? 'resubmit' : activeSection.value === 'create' ? 'create' : ''
  emit('dirty-change', Boolean(props.modelValue && prefix && formState[`${prefix}Dirty`]))
  emit('busy-change', Boolean(props.modelValue && (formState.createBusy || formState.resubmitBusy || deletingId.value)))
})
onMounted(() => window.addEventListener('beforeunload', beforeUnload))
onBeforeUnmount(() => { window.removeEventListener('beforeunload', beforeUnload) })
defineExpose({ discard })

function formatDate(value) {
  if (!value) return '--'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '--'
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

function stageTone(stage) {
  return {
    待审核: 'pending',
    未排期: 'queued',
    待讨论: 'queued',
    排期中: 'scheduled',
    开发中: 'developing',
    暂停: 'paused',
    已完成: 'completed',
    已驳回: 'rejected',
  }[stage] || 'pending'
}

function toggleDetail(record) {
  editError.value = ''
  editErrorId.value = 0
  deleteError.value = ''
  deleteErrorId.value = 0
  const id = Number(record?.requirementId || 0)
  expandedRequirementId.value = expandedRequirementId.value === id ? 0 : id
}

async function loadScope(scope, sequence) {
  loading[scope] = true
  errors[scope] = ''
  try {
    const response = await apiGet('/api/maijie-mall/product-requirements', {
      sourceId: feedbackContext.value.sourceId,
      productArchiveIds: mallProductRequirementArchiveIds(props.product).join(','),
      ...(props.seriesScope || {}),
      scope,
    })
    if (sequence !== requestSequence) return
    if (!Array.isArray(response?.data?.items)) throw new Error('提议返回格式错误，请重试')
    records[scope] = props.seriesScope ? mallSeriesProposalRecords(response.data.items, props.seriesScope) : response.data.items
  } catch (error) {
    if (sequence !== requestSequence) return
    records[scope] = []
    errors[scope] = error instanceof Error ? error.message : '提议加载失败'
  } finally {
    if (sequence === requestSequence) loading[scope] = false
  }
}

async function loadRecords() {
  const sourceId = feedbackContext.value.sourceId
  if (!props.modelValue || !sourceId) return
  const sequence = ++requestSequence
  await Promise.all([loadScope('mine', sequence), loadScope('all', sequence)])
  if (sequence !== requestSequence) return
  if (!errors.all) emit('summary', { sourceId, openCount: openTotal.value, seriesScope: props.seriesScope })
}

async function handleCreated() {
  resubmitRecord.value = null
  activeSection.value = 'mine'
  activeStage.value = '待审核'
  expandedRequirementId.value = 0
  await loadRecords()
  await nextTick()
  document.querySelector('[data-ai-tab="mall.product.requirement.mine"]')?.focus()
}

async function selectSection(section) {
  if (section === activeSection.value || !(await confirmDiscardIfNeeded())) return
  const wasResubmitting = activeSection.value === 'resubmit'
  if (activeSection.value === 'create') createFormRef.value?.resetForm?.()
  if (activeSection.value === 'resubmit') resubmitRecord.value = null
  activeSection.value = section
  activeStage.value = '全部阶段'
  if (!(wasResubmitting && section === 'mine')) expandedRequirementId.value = 0
  if (editTrigger && section === 'mine') {
    await nextTick()
    editTrigger.focus()
    editTrigger = null
  }
}

async function startResubmit(record, event) {
  if (loadingEditId.value || deletingId.value) return
  editTrigger = event.currentTarget
  editError.value = ''
  editErrorId.value = 0
  loadingEditId.value = Number(record.requirementId)
  const sequence = requestSequence
  try {
    const response = await apiGet(`/api/maijie-mall/product-requirements/${record.requirementId}`, {
      sourceId: feedbackContext.value.sourceId,
      productArchiveIds: mallProductRequirementArchiveIds(props.product).join(','),
    })
    if (sequence !== requestSequence || !props.modelValue) return
    const item = response?.data
    if (item?.stage !== MALL_PRODUCT_REQUIREMENT_REJECTED_STAGE) throw new Error('提议状态已变化，请刷新后重试')
    resubmitRecord.value = item
    activeSection.value = 'resubmit'
    await nextTick()
    resubmitFormRef.value?.focusFirst?.()
  } catch (error) {
    if (sequence === requestSequence) {
      editError.value = error instanceof Error ? error.message : '提议加载失败'
      editErrorId.value = Number(record.requirementId)
    }
  } finally {
    loadingEditId.value = 0
  }
}

async function deleteRequirement(record) {
  const requirementId = Number(record.requirementId)
  if (activeSection.value !== 'mine' || deletingId.value || loadingEditId.value || !requirementId) return
  deletingId.value = requirementId
  deleteError.value = ''
  deleteErrorId.value = 0
  const sourceId = feedbackContext.value.sourceId
  const requestedContextIdentity = contextIdentity.value
  const productArchiveIds = mallProductRequirementArchiveIds(props.product).join(',')
  try {
    await ElMessageBox.confirm(
      `确定删除提议「${record.title || record.requirementNo || requirementId}」吗？删除后商城和产品开发管理系统都不再展示。`,
      '删除提议',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    deletingId.value = 0
    return
  }
  try {
    const query = new URLSearchParams({ sourceId, productArchiveIds })
    await apiDelete(`/api/maijie-mall/product-requirements/${requirementId}?${query}`)
    window.dispatchEvent(new CustomEvent(MALL_PRODUCT_FEEDBACK_WORKFLOW_CHANGED_EVENT, { detail: { sourceId } }))
    if (props.modelValue && contextIdentity.value === requestedContextIdentity) {
      records.mine = records.mine.filter(item => Number(item.requirementId) !== requirementId)
      records.all = records.all.filter(item => Number(item.requirementId) !== requirementId)
      expandedRequirementId.value = 0
      emit('summary', { sourceId, openCount: openTotal.value, seriesScope: props.seriesScope })
      await loadRecords()
    }
    ElMessage.success('提议已删除')
  } catch (error) {
    if (props.modelValue && contextIdentity.value === requestedContextIdentity) {
      deleteError.value = error instanceof Error ? error.message : '删除失败，请稍后重试'
      deleteErrorId.value = requirementId
    }
  } finally {
    deletingId.value = 0
  }
}

watch(
  () => [props.modelValue, contextIdentity.value, props.initialTab],
  ([visible, , initialTab]) => {
    if (visible) {
      activeSection.value = normalizedSection(initialTab)
      activeStage.value = '全部阶段'
      expandedRequirementId.value = 0
      loadRecords()
    } else {
      requestSequence += 1
      resubmitRecord.value = null
    }
  },
  { immediate: true },
)
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    width="min(780px, calc(100vw - 32px))"
    class="product-feedback-records-dialog"
    :z-index="seriesScope ? 170 : undefined"
    append-to-body
    destroy-on-close
    :before-close="beforeClose"
    :inert="suspended || undefined"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template #header>
      <div class="requirement-dialog-header">
        <div>
          <h2 :title="productName">关于「{{ productName }}」的问题</h2>
        </div>
      </div>
    </template>

    <nav class="requirement-primary-tabs" role="tablist" :aria-label="seriesScope ? '产品分类提议范围' : '商品提议范围'">
      <button
        type="button"
        role="tab"
        :aria-selected="activeSection === 'create'"
        :class="{ 'is-active': activeSection === 'create' }"
        data-ai-tab="mall.product.requirement.create"
        @click="selectSection('create')"
      >我要提议</button>
      <button
        type="button"
        role="tab"
        :aria-selected="activeSection === 'mine' || activeSection === 'resubmit'"
        :class="{ 'is-active': activeSection === 'mine' || activeSection === 'resubmit' }"
        data-ai-tab="mall.product.requirement.mine"
        @click="selectSection('mine')"
      >我的提议 <span>{{ records.mine.length }}</span></button>
      <button
        type="button"
        role="tab"
        :aria-selected="activeSection === 'all'"
        :class="{ 'is-active': activeSection === 'all' }"
        data-ai-tab="mall.product.requirement.all"
        @click="selectSection('all')"
      >全部提议 <span>{{ mallProductRequirementVisibleRecords(records.all, 'all').length }}</span></button>
    </nav>

    <section v-show="activeSection === 'create'" class="requirement-panel" role="tabpanel" aria-label="我要提议">
      <ProductFeedbackCreateForm
        ref="createFormRef"
        :active="modelValue && activeSection === 'create'"
        :product="product"
        :series-scope="seriesScope"
        @dirty-change="formState.createDirty = $event"
        @busy-change="formState.createBusy = $event"
        @created="handleCreated"
        @cancel="requestClose"
      />
    </section>

    <section v-if="activeSection === 'resubmit'" class="requirement-panel" role="tabpanel" aria-label="修改已驳回提议">
      <ProductFeedbackCreateForm
        ref="resubmitFormRef"
        :active="modelValue"
        :product="product"
        :series-scope="seriesScope"
        @dirty-change="formState.resubmitDirty = $event"
        @busy-change="formState.resubmitBusy = $event"
        :resubmit-record="resubmitRecord"
        @resubmitted="handleCreated"
        @cancel="selectSection('mine')"
      />
    </section>

    <section
      v-show="activeSection === 'mine' || activeSection === 'all'"
      class="requirement-panel requirement-list-panel"
      role="tabpanel"
      :aria-label="activeSection === 'mine' ? '我的提议' : '全部提议'"
    >
      <nav class="requirement-stage-tabs" role="tablist" aria-label="需求状态">
        <button
          v-for="tab in stageTabs"
          :key="tab.stage"
          type="button"
          role="tab"
          :aria-selected="activeStage === tab.stage"
          :class="{ 'is-active': activeStage === tab.stage }"
          @click="activeStage = tab.stage"
        >{{ tab.stage }} <span>{{ tab.count }}</span></button>
      </nav>

      <div v-if="currentLoading" class="requirement-list-state" role="status">
        <LoaderCircle :size="16" class="requirement-spin" aria-hidden="true" />
        正在加载提议...
      </div>
      <div v-else-if="currentError" class="requirement-list-state is-error" role="alert">
        <span>{{ currentError }}</span>
        <button type="button" @click="loadRecords">重新加载</button>
      </div>
      <div v-else-if="!visibleRecords.length" class="requirement-list-state">
        当前筛选下暂无提议
      </div>
      <div v-else class="requirement-records" role="list">
        <article v-for="record in visibleRecords" :key="record.requirementId" class="requirement-record" role="listitem">
          <button
            type="button"
            class="requirement-record-summary"
            :class="{ 'is-expanded': expandedRequirementId === Number(record.requirementId) }"
            :aria-expanded="expandedRequirementId === Number(record.requirementId)"
            @click="toggleDetail(record)"
          >
            <span class="requirement-record-main">
              <span class="requirement-record-title">
                <strong :title="record.description || record.title">{{ mallProductRequirementDisplayTitle(record) }}</strong>
                <em :class="`is-${stageTone(mallProductRequirementStage(record.stage))}`">{{ mallProductRequirementStage(record.stage) || '待审核' }}</em>
              </span>
              <span class="requirement-record-meta">
                <span>{{ record.requirementNo || `需求 ${record.requirementId}` }}</span>
                <span>{{ record.product?.name || (seriesScope ? productName : '--') }}</span>
                <span>{{ record.createdByName || '--' }}</span>
                <time :datetime="record.updatedAt">{{ formatDate(record.updatedAt) }}</time>
              </span>
              <span v-if="record.stage === MALL_PRODUCT_REQUIREMENT_REJECTED_STAGE" class="requirement-rejection-preview">
                驳回原因：{{ record.rejectionReason || '未填写原因' }}
              </span>
            </span>
            <ChevronDown
              :size="17"
              aria-hidden="true"
              :class="{ 'is-expanded': expandedRequirementId === Number(record.requirementId) }"
            />
          </button>

          <div v-if="expandedRequirementId === Number(record.requirementId)" class="requirement-record-detail">
            <div v-if="editError && editErrorId === Number(record.requirementId)" class="requirement-list-state is-error" role="alert">{{ editError }}</div>
            <div v-if="deleteError && deleteErrorId === Number(record.requirementId)" class="requirement-list-state is-error" role="alert">{{ deleteError }}</div>
            <div v-if="record.stage === MALL_PRODUCT_REQUIREMENT_REJECTED_STAGE" class="requirement-rejection-reason">
              <strong>驳回原因</strong>
              <p>{{ record.rejectionReason || '未填写原因' }}</p>
            </div>
            <div class="requirement-record-body">
              <section class="requirement-record-field">
                <h3>需求描述</h3>
                <p>{{ record.description || '--' }}</p>
              </section>
              <section class="requirement-record-field">
                <h3>预期结果</h3>
                <p>{{ record.expectedOutcome || '--' }}</p>
              </section>
            </div>
            <div v-if="record.attachments?.length" class="requirement-attachment-summary">
              <strong>附件</strong>
              <div class="requirement-attachment-files">
                <div
                  v-for="attachment in record.attachments"
                  :key="attachment.id"
                  class="requirement-attachment-item"
                  :class="{ 'is-image': mallProductRequirementImageUrl(record, attachment, product) }"
                >
                  <el-image
                    v-if="mallProductRequirementImageUrl(record, attachment, product)"
                    class="requirement-attachment-image"
                    :src="mallProductRequirementImageUrl(record, attachment, product)"
                    :preview-src-list="[mallProductRequirementImageUrl(record, attachment, product)]"
                    :alt="attachment.name || '提议图片'"
                    fit="cover"
                    preview-teleported
                    hide-on-click-modal
                  >
                    <template #error><span class="requirement-image-error">图片加载失败</span></template>
                  </el-image>
                  <span class="requirement-attachment-name" :title="attachment.name">{{ attachment.name }}</span>
                </div>
              </div>
            </div>
            <div v-if="activeSection === 'mine'" class="requirement-record-actions">
              <button
                v-if="record.stage === MALL_PRODUCT_REQUIREMENT_REJECTED_STAGE"
                type="button"
                class="requirement-secondary-button requirement-edit-button"
                data-ai-action="mall.product.requirement.resubmit.edit"
                :disabled="Boolean(loadingEditId || deletingId)"
                @click="startResubmit(record, $event)"
              >
                <LoaderCircle v-if="loadingEditId === Number(record.requirementId)" :size="15" class="requirement-spin" aria-hidden="true" />
                <Pencil v-else :size="15" aria-hidden="true" />
                {{ loadingEditId === Number(record.requirementId) ? '正在加载...' : '修改并重新提交' }}
              </button>
              <button
                type="button"
                class="requirement-secondary-button requirement-edit-button requirement-delete-button"
                data-ai-action="mall.product.requirement.delete"
                :disabled="Boolean(deletingId || loadingEditId)"
                @click="deleteRequirement(record)"
              >
                <LoaderCircle v-if="deletingId === Number(record.requirementId)" :size="15" class="requirement-spin" aria-hidden="true" />
                <Trash2 v-else :size="15" aria-hidden="true" />
                {{ deletingId === Number(record.requirementId) ? '正在删除...' : '删除' }}
              </button>
            </div>
          </div>
        </article>
      </div>
    </section>
  </el-dialog>
</template>

<style scoped>
.requirement-dialog-header { display: flex; min-width: 0; align-items: center; padding-right: 28px; }
.requirement-dialog-header > div { min-width: 0; }
.requirement-dialog-header h2 { margin: 0; color: #172033; font-size: 17px; font-weight: 700; line-height: 1.35; overflow-wrap: anywhere; }

.requirement-primary-tabs {
  display: flex;
  min-height: 46px;
  flex: 0 0 auto;
  align-items: end;
  gap: 6px;
  padding: 7px 18px 0;
  border-bottom: 1px solid #e5e7eb;
  background: #fff;
}

.requirement-primary-tabs button {
  position: relative;
  display: inline-flex;
  min-height: 38px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 0 15px;
  border: 0;
  color: #64748b;
  background: transparent;
  cursor: pointer;
  font: inherit;
  font-size: 13px;
  font-weight: 650;
}
.requirement-primary-tabs button::after { position: absolute; right: 12px; bottom: -1px; left: 12px; height: 2px; background: transparent; content: ''; }
.requirement-primary-tabs button:hover,
.requirement-primary-tabs button:focus-visible,
.requirement-primary-tabs button.is-active { color: #1d4ed8; outline: 0; }
.requirement-primary-tabs button.is-active::after { background: #2563eb; }
.requirement-primary-tabs button span,
.requirement-stage-tabs button span { font-variant-numeric: tabular-nums; }
.requirement-primary-tabs button span { min-width: 18px; padding: 2px 5px; border-radius: 9px; background: #f1f5f9; font-size: 10px; }
.requirement-primary-tabs button.is-active span { background: #dbeafe; }

.requirement-panel { display: flex; min-height: 0; flex: 1 1 auto; flex-direction: column; overflow: hidden; }
.requirement-stage-tabs {
  display: flex;
  flex: 0 0 auto;
  flex-wrap: wrap;
  gap: 6px;
  padding: 10px 14px;
  border-bottom: 1px solid #eef2f7;
  background: #f8fafc;
}
.requirement-stage-tabs button {
  display: inline-flex;
  min-height: 28px;
  align-items: center;
  gap: 5px;
  padding: 0 9px;
  border: 1px solid #dbe2ea;
  border-radius: 5px;
  color: #64748b;
  background: #fff;
  cursor: pointer;
  font: inherit;
  font-size: 11px;
}
.requirement-stage-tabs button.is-active { border-color: #93c5fd; color: #1d4ed8; background: #eff6ff; }
.requirement-stage-tabs button span { color: #94a3b8; font-size: 10px; }

.requirement-list-state { display: flex; min-height: 0; flex: 1 1 auto; align-items: center; justify-content: center; gap: 8px; color: #64748b; font-size: 13px; }
.requirement-list-state.is-error { color: #b91c1c; }
.requirement-list-state button { border: 0; color: #2563eb; background: transparent; cursor: pointer; font: inherit; }
.requirement-records { min-height: 0; flex: 1 1 auto; overflow-y: auto; scrollbar-width: thin; }
.requirement-record { border-bottom: 1px solid #eef2f7; }
.requirement-record-summary { display: flex; width: 100%; align-items: center; gap: 12px; padding: 12px 18px; border: 0; color: inherit; background: #fff; cursor: pointer; text-align: left; }
.requirement-record-summary:hover,
.requirement-record-summary:focus-visible { background: #f8fafc; outline: 0; }
.requirement-record-summary:focus-visible { outline: 2px solid #93c5fd; outline-offset: -2px; }
.requirement-record-summary.is-expanded { background: #f8fafc; }
.requirement-record-summary > svg { flex: 0 0 auto; color: #94a3b8; transition: transform 150ms ease; }
.requirement-record-summary > svg.is-expanded { transform: rotate(180deg); }
.requirement-record-main { display: flex; min-width: 0; flex: 1 1 auto; flex-direction: column; gap: 5px; }
.requirement-record-title { display: flex; min-width: 0; align-items: flex-start; gap: 12px; }
.requirement-record-title strong { min-width: 0; flex: 1 1 auto; color: #0f172a; font-size: 13px; font-weight: 650; line-height: 1.5; overflow-wrap: anywhere; }
.requirement-record-title em { flex: 0 0 auto; padding: 2px 7px; border-radius: 999px; color: #92400e; background: #fef3c7; font-size: 11px; font-style: normal; }
.requirement-record-title em.is-queued { color: #475569; background: #e2e8f0; }
.requirement-record-title em.is-scheduled { color: #075985; background: #e0f2fe; }
.requirement-record-title em.is-developing { color: #1d4ed8; background: #dbeafe; }
.requirement-record-title em.is-paused { color: #9a3412; background: #ffedd5; }
.requirement-record-title em.is-completed { color: #047857; background: #d1fae5; }
.requirement-record-title em.is-archived { color: #64748b; background: #f1f5f9; }
.requirement-record-title em.is-rejected { color: #b42318; background: #fff1f0; }
.requirement-record-meta { display: flex; flex-wrap: wrap; gap: 3px 14px; color: #64748b; font-size: 12px; font-variant-numeric: tabular-nums; }
.requirement-rejection-preview { overflow: hidden; color: #b42318; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.requirement-record-detail { display: grid; gap: 14px; padding: 16px 18px 14px; background: #fff; }
.requirement-record-detail strong,
.requirement-record-field h3 { margin: 0; color: #475569; font-size: 12px; font-weight: 650; }
.requirement-record-body { display: grid; min-width: 0; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.requirement-record-field { min-width: 0; }
.requirement-record-field + .requirement-record-field { padding-left: 16px; border-left: 1px solid #e5edf6; }
.requirement-record-detail p { margin: 7px 0 0; color: #334155; font-size: 13px; line-height: 1.65; overflow-wrap: anywhere; white-space: pre-wrap; }
.requirement-record-actions { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px; padding-top: 12px; border-top: 1px solid #eef2f7; }
.requirement-edit-button { display: inline-flex; min-height: 36px; align-items: center; justify-self: start; gap: 6px; padding: 0 12px; border: 1px solid #dbe2ea; border-radius: 6px; color: #475569; background: #fff; cursor: pointer; font: inherit; font-size: 12px; font-weight: 650; }
.requirement-edit-button:hover, .requirement-edit-button:focus-visible { border-color: #93c5fd; color: #1d4ed8; }
.requirement-delete-button { color: #b42318; }
.requirement-delete-button:hover, .requirement-delete-button:focus-visible { border-color: #fca5a5; color: #b42318; }
.requirement-edit-button:disabled { cursor: not-allowed; opacity: .55; }
.requirement-rejection-reason { padding: 9px 12px; border-left: 2px solid #f5b5b2; background: #fff8f7; }
.requirement-attachment-summary { display: grid; gap: 9px; }
.requirement-attachment-files { display: flex; flex-wrap: wrap; gap: 8px; }
.requirement-attachment-item { min-width: 0; max-width: 100%; padding: 5px 9px; border-radius: 4px; background: #f1f5f9; }
.requirement-attachment-item.is-image { display: grid; width: 104px; gap: 5px; padding: 0; background: transparent; }
.requirement-attachment-image { width: 104px; height: 84px; border: 1px solid #e5edf6; border-radius: 4px; background: #f8fafc; cursor: zoom-in; }
.requirement-image-error { display: flex; height: 100%; align-items: center; justify-content: center; color: #64748b; font-size: 12px; }
.requirement-attachment-name { overflow: hidden; color: #475569; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.requirement-spin { animation: requirement-spin 800ms linear infinite; }
@keyframes requirement-spin { to { transform: rotate(360deg); } }

:global(.product-feedback-records-dialog .el-dialog__header) { margin: 0; padding: 15px 18px 12px; border-bottom: 1px solid #e5e7eb; }
:global(.product-feedback-records-dialog.el-dialog) { width: min(780px, calc(100vw - 32px)); height: min(840px, calc(100vh - 32px)); height: min(840px, calc(100dvh - 32px)); }
:global(.product-feedback-records-dialog.el-dialog > .el-dialog__body) { display: flex; min-height: 0; flex: 1 1 auto; flex-direction: column; overflow: hidden; padding: 0; }

@media (max-width: 640px) {
  .requirement-primary-tabs { padding-inline: 8px; }
  .requirement-primary-tabs button { min-width: 0; flex: 1 1 0; padding-inline: 7px; font-size: 12px; }
  .requirement-stage-tabs { gap: 5px; padding: 8px 10px; }
  .requirement-stage-tabs button { flex: 1 1 calc(25% - 5px); justify-content: center; padding-inline: 5px; }
  .requirement-record-summary { padding: 12px; }
  .requirement-record-detail { padding: 14px 12px; }
  .requirement-record-meta { gap: 3px 10px; }
  .requirement-record-body { grid-template-columns: 1fr; gap: 14px; }
  .requirement-record-field + .requirement-record-field { padding: 12px 0 0; border-top: 1px solid #e5edf6; border-left: 0; }
}
</style>
