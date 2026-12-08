<script setup>
import { computed, onBeforeUnmount, ref, useId, watch, watchEffect } from 'vue'
import { LoaderCircle, Paperclip, Plus, Save, Upload, X } from 'lucide-vue-next'
import { apiGet, apiPost, apiUpload } from '../api'
import FileDropZone from './FileDropZone.vue'
import ProductProposalScopePicker from './ProductProposalScopePicker.vue'
import { mallSeriesProposalIdentity, mallSeriesProposalLabel, mallSeriesProposalParentLabel, mallSeriesProposalRecords } from '../utils/productSeriesFeedback'
import {
  buildMallProductFeedbackContext,
  MALL_PRODUCT_REQUIREMENT_CREATED_EVENT,
  MALL_PRODUCT_FEEDBACK_WORKFLOW_CHANGED_EVENT,
  mallProductRequirementDefaultArchiveId,
  mallProductRequirementOptions,
  mallProductRequirementImageUrl,
  mallProductRequirementTitle,
  mallProductRequirementTitlePrefix,
  mallProductResubmissionPayload,
  nextMallProductFeedbackFallbackTitleIdentity,
} from '../utils/productFeedback'

const props = defineProps({
  active: { type: Boolean, default: false },
  product: { type: Object, default: null },
  resubmitRecord: { type: Object, default: null },
  chooseScope: { type: Boolean, default: false },
  seriesScope: { type: Object, default: null },
})

const emit = defineEmits(['created', 'resubmitted', 'cancel', 'dirty-change', 'busy-change', 'preview-change'])

const instanceId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
const fieldId = name => `product-requirement-${instanceId}-${name}`
const feedbackContext = computed(() => props.seriesScope || (props.chooseScope ? { sourceId: 'proposal-overview' } : buildMallProductFeedbackContext(props.product)))
const contextIdentity = computed(() => props.seriesScope ? mallSeriesProposalIdentity(props.seriesScope) : feedbackContext.value.sourceId)
const productOptions = computed(() => mallProductRequirementOptions(props.product))
const isResubmission = computed(() => Boolean(props.resubmitRecord?.requirementId))
const needsProductChoice = computed(() => !isResubmission.value && productOptions.value.length > 1)
const selectedProduct = computed(() => productOptions.value.find(
  item => item.productArchiveId === Number(draft.value.productArchiveId),
) || (isResubmission.value ? { name: props.resubmitRecord?.product?.name || '原具体产品' } : null))
const canSubmit = computed(() => props.seriesScope
  ? (!isResubmission.value || mallSeriesProposalRecords([props.resubmitRecord], props.seriesScope).length > 0)
  : props.chooseScope || (isResubmission.value
  ? productOptions.value.some(item => item.productArchiveId === Number(draft.value.productArchiveId))
  : productOptions.value.length > 0))

const draft = ref(emptyDraft())
const files = ref([])
const existingAttachments = ref([])
const descriptionInputRef = ref(null)
const attachmentDragging = ref(false)
const initialLoading = ref(false)
const saving = ref(false)
const errorMessage = ref('')
const fieldErrors = ref(emptyErrors())
const initialDraftSnapshot = ref('')
const initializedSourceId = ref('')
const idempotencyKey = ref('')
const persistedRequirementId = ref(0)
const previewTitleIdentity = ref({})
const reservedTitleIdentity = ref(null)
const submittedPayload = ref(null)
const contentLocked = computed(() => saving.value || Boolean(submittedPayload.value))
const proposalScope = computed(() => {
  if (props.seriesScope) {
    const { sourceId, ...scope } = props.seriesScope
    return scope
  }
  if (!props.chooseScope) return { productArchiveId: Number(draft.value.productArchiveId) }
  const { sourceId, ...scope } = draft.value.scope || {}
  return scope
})
const scopeIdentity = computed(() => props.seriesScope ? contextIdentity.value : props.chooseScope ? JSON.stringify(draft.value.scope) : String(draft.value.productArchiveId))
const imagePreviewUrls = new Map()
let prepareSequence = 0
let titleLoadTimer = null

function emptyDraft() {
  return {
    productArchiveId: '',
    title: '',
    description: '',
    expectedOutcome: '',
    scope: null,
  }
}

function emptyErrors() {
  return { productArchiveId: '', title: '', description: '' }
}

function createIdempotencyKey() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID()
  return `mall-requirement-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function draftSnapshot() {
  return JSON.stringify({
    ...draft.value,
    attachmentIds: existingAttachments.value.map(item => item.id),
    files: files.value.map(file => `${file.name}:${file.size}:${file.lastModified}`),
  })
}

function hasUnsavedChanges() {
  return Boolean(initializedSourceId.value) && draftSnapshot() !== initialDraftSnapshot.value
}

function fileIdentity(file) {
  return `${file.name}:${file.size}:${file.lastModified}`
}

function isImageFile(file) {
  const type = String(file?.type || '').toLowerCase()
  return type.startsWith('image/') || /\.(png|jpe?g|gif|webp|bmp|svg)$/i.test(String(file?.name || ''))
}

function filePreviewUrl(file) {
  if (!isImageFile(file) || typeof URL === 'undefined' || typeof URL.createObjectURL !== 'function') return ''
  const key = fileIdentity(file)
  if (!imagePreviewUrls.has(key)) imagePreviewUrls.set(key, URL.createObjectURL(file))
  return imagePreviewUrls.get(key)
}

function releaseFilePreview(file) {
  const key = fileIdentity(file)
  const url = imagePreviewUrls.get(key)
  if (!url) return
  URL.revokeObjectURL(url)
  imagePreviewUrls.delete(key)
}

function releaseAllFilePreviews() {
  imagePreviewUrls.forEach(url => URL.revokeObjectURL(url))
  imagePreviewUrls.clear()
}

function resetForm() {
  clearTimeout(titleLoadTimer)
  titleLoadTimer = null
  prepareSequence += 1
  releaseAllFilePreviews()
  draft.value = emptyDraft()
  files.value = []
  existingAttachments.value = []
  attachmentDragging.value = false
  errorMessage.value = ''
  fieldErrors.value = emptyErrors()
  idempotencyKey.value = ''
  persistedRequirementId.value = 0
  previewTitleIdentity.value = {}
  reservedTitleIdentity.value = null
  submittedPayload.value = null
  initializedSourceId.value = ''
  initialDraftSnapshot.value = ''
}

async function loadTitle(productArchiveId, titlePrefix, sequence) {
  try {
    const response = await apiPost(
      '/api/maijie-mall/product-feedback/title-sequence',
      { ...proposalScope.value, titlePrefix },
      { timeoutMs: 1500 },
    )
    if (sequence !== prepareSequence || scopeIdentity.value !== productArchiveId
      || mallProductRequirementTitlePrefix(draft.value.description) !== titlePrefix) return
    const identity = response?.data || {}
    if (!identity.dateCode || !identity.sequence) return
    previewTitleIdentity.value = identity
    draft.value.title = mallProductRequirementTitle(draft.value.description, identity)
  } catch {
    // The local daily sequence keeps the form usable during a short outage.
  }
}

function updateGeneratedTitle() {
  clearTimeout(titleLoadTimer)
  titleLoadTimer = null
  const sequence = ++prepareSequence
  const productArchiveId = scopeIdentity.value
  previewTitleIdentity.value = nextMallProductFeedbackFallbackTitleIdentity(productArchiveId)
  reservedTitleIdentity.value = null
  draft.value.title = mallProductRequirementTitle(draft.value.description, previewTitleIdentity.value)
  const titlePrefix = mallProductRequirementTitlePrefix(draft.value.description)
  if ((draft.value.productArchiveId || draft.value.scope) && titlePrefix) {
    titleLoadTimer = setTimeout(() => loadTitle(productArchiveId, titlePrefix, sequence), 400)
  }
}

async function reserveTitleSequence() {
  if (reservedTitleIdentity.value) return reservedTitleIdentity.value
  clearTimeout(titleLoadTimer)
  titleLoadTimer = null
  prepareSequence += 1
  const response = await apiPost(
    '/api/maijie-mall/product-feedback/title-sequence',
    {
      ...proposalScope.value,
      titlePrefix: mallProductRequirementTitlePrefix(draft.value.description),
    },
    { timeoutMs: 3000 },
  )
  const identity = response?.data || {}
  if (!identity.dateCode || !identity.sequence) throw new Error('暂时无法生成提议编号')
  previewTitleIdentity.value = identity
  reservedTitleIdentity.value = identity
  draft.value.title = mallProductRequirementTitle(draft.value.description, identity)
  return identity
}

function prepareForm() {
  const sourceId = feedbackContext.value.sourceId
  const identity = `${contextIdentity.value}:${props.resubmitRecord?.requirementId || 'new'}`
  if (!props.active || !sourceId || initializedSourceId.value === identity) return
  resetForm()
  initializedSourceId.value = identity
  initialLoading.value = true
  if (isResubmission.value) {
    const record = props.resubmitRecord
    draft.value = {
      productArchiveId: record.productArchiveId,
      title: record.title || '',
      description: record.description || '',
      expectedOutcome: record.expectedOutcome || '',
    }
    existingAttachments.value = Array.isArray(record.attachments) ? [...record.attachments] : []
    initialDraftSnapshot.value = draftSnapshot()
    initialLoading.value = false
    return
  }
  draft.value.productArchiveId = mallProductRequirementDefaultArchiveId(props.product) || ''
  if (props.seriesScope) draft.value.scope = { ...props.seriesScope }
  previewTitleIdentity.value = nextMallProductFeedbackFallbackTitleIdentity(draft.value.productArchiveId)
  initialDraftSnapshot.value = draftSnapshot()
  initialLoading.value = false
}

function handleProductChoice(value) {
  const productArchiveId = Number(value)
  if (!productArchiveId) return
  updateGeneratedTitle()
}

function validate() {
  fieldErrors.value = {
    productArchiveId: props.seriesScope ? '' : props.chooseScope ? (draft.value.scope ? '' : '请选择本次提议对应的分类或具体产品') : (draft.value.productArchiveId ? '' : '请选择本次提议对应的具体产品'),
    title: draft.value.title.trim() ? '' : '请输入需求名称',
    description: !isResubmission.value && !draft.value.description.trim() ? '请输入需求描述' : '',
  }
  return !Object.values(fieldErrors.value).some(Boolean)
}

function addFiles(fileList) {
  if (saving.value) return
  const incoming = Array.from(fileList || [])
  const existing = new Set(files.value.map(fileIdentity))
  files.value = [
    ...files.value,
    ...incoming.filter(file => !existing.has(fileIdentity(file))),
  ]
}

function isFileDrag(event) {
  const types = Array.from(event?.dataTransfer?.types || [])
  return types.includes('Files') || types.includes('file')
}

function handleAttachmentDragEnter(event) {
  if (!saving.value && isFileDrag(event)) attachmentDragging.value = true
}

function handleAttachmentDragOver(event) {
  if (!saving.value && isFileDrag(event)) attachmentDragging.value = true
}

function handleAttachmentDragLeave(event) {
  if (!event.currentTarget?.contains?.(event.relatedTarget)) attachmentDragging.value = false
}

function handleAttachmentDrop(event) {
  attachmentDragging.value = false
  if (isFileDrag(event)) addFiles(event.dataTransfer?.files)
}

function clipboardFiles(event) {
  const clipboard = event?.clipboardData
  if (!clipboard) return []
  const directFiles = Array.from(clipboard.files || [])
  if (directFiles.length) return directFiles
  return Array.from(clipboard.items || [])
    .filter(item => item.kind === 'file')
    .map(item => item.getAsFile?.())
    .filter(Boolean)
}

function handleAttachmentPaste(event) {
  const pastedFiles = clipboardFiles(event)
  if (!pastedFiles.length) return
  event.preventDefault()
  addFiles(pastedFiles)
}

function removeFile(index) {
  const file = files.value[index]
  if (file) releaseFilePreview(file)
  files.value = files.value.filter((_, fileIndex) => fileIndex !== index)
}

function removeExistingAttachment(id) {
  existingAttachments.value = existingAttachments.value.filter(item => item.id !== id)
}

function formatFileSize(value) {
  const bytes = Math.max(0, Number(value) || 0)
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

async function uploadPendingFiles(requirementId) {
  while (files.value.length) {
    const file = files.value[0]
    const formData = new FormData()
    formData.append('file', file, file.name)
    await apiUpload(
      `/api/maijie-mall/product-requirements/${requirementId}/attachments`,
      formData,
      { timeoutMs: 120000 },
    )
    releaseFilePreview(file)
    files.value = files.value.slice(1)
  }
}

async function save() {
  if (saving.value || !validate()) return
  saving.value = true
  errorMessage.value = ''
  try {
    if (isResubmission.value) {
      const formData = new FormData()
      formData.append('payload', JSON.stringify(mallProductResubmissionPayload(draft.value, existingAttachments.value)))
      for (const file of files.value) formData.append('file', file, file.name)
      if (files.value.reduce((total, file) => total + file.size, 0) > 199 * 1024 * 1024) {
        throw new Error('新增附件总量不能超过 199 MiB')
      }
      const query = new URLSearchParams({
        sourceId: feedbackContext.value.sourceId,
        productArchiveIds: productOptions.value.map(item => item.productArchiveId).join(','),
      })
      const path = `/api/maijie-mall/product-requirements/${props.resubmitRecord.requirementId}/resubmit?${query}`
      try {
        await apiUpload(path, formData, { timeoutMs: 175000 })
      } catch (error) {
        if (!/超时|暂时不可用/.test(String(error?.message || ''))) throw error
        try {
          const latest = await apiGet(`/api/maijie-mall/product-requirements/${props.resubmitRecord.requirementId}`, {
            sourceId: feedbackContext.value.sourceId,
            productArchiveIds: query.get('productArchiveIds'),
          })
          if (latest?.data?.stage !== '待审核') throw error
        } catch (lookupError) {
          if (lookupError === error) throw error
          throw new Error('无法确认重提结果，请刷新提议列表后再操作')
        }
      }
      const result = { requirementId: props.resubmitRecord.requirementId, sourceId: feedbackContext.value.sourceId, stage: '待审核' }
      initialDraftSnapshot.value = draftSnapshot()
      window.dispatchEvent(new CustomEvent(MALL_PRODUCT_FEEDBACK_WORKFLOW_CHANGED_EVENT, { detail: result }))
      emit('resubmitted', result)
      resetForm()
      return
    }
    if (!persistedRequirementId.value) {
      if (!submittedPayload.value) {
        await reserveTitleSequence()
        if (!idempotencyKey.value) idempotencyKey.value = createIdempotencyKey()
        submittedPayload.value = {
        idempotencyKey: idempotencyKey.value,
        sourceId: props.chooseScope ? draft.value.scope.sourceId : feedbackContext.value.sourceId,
        ...proposalScope.value,
        title: draft.value.title.trim(),
        description: draft.value.description.trim(),
        expectedOutcome: draft.value.expectedOutcome.trim(),
        }
      }
      const response = await apiPost('/api/maijie-mall/product-requirements', submittedPayload.value, { timeoutMs: 20000 })
      const item = response?.data
      if (!item?.requirementId) throw new Error('需求创建结果格式错误')
      persistedRequirementId.value = Number(item.requirementId)
    }

    await uploadPendingFiles(persistedRequirementId.value)
    const created = {
      requirementId: persistedRequirementId.value,
      sourceId: submittedPayload.value.sourceId,
      stage: '待审核',
    }
    initialDraftSnapshot.value = draftSnapshot()
    window.dispatchEvent(new CustomEvent(MALL_PRODUCT_REQUIREMENT_CREATED_EVENT, { detail: created }))
    emit('created', created)
    resetForm()
  } catch (error) {
    if (!persistedRequirementId.value && [400, 403, 404, 409, 422].includes(Number(error?.status))
      && !String(error?.code || '').startsWith('IDEMPOTENCY_')) {
      submittedPayload.value = null
      idempotencyKey.value = ''
      reservedTitleIdentity.value = null
    }
    errorMessage.value = error instanceof Error ? error.message : '需求提交失败'
  } finally {
    saving.value = false
  }
}

watch(
  () => [props.active, contextIdentity.value, props.resubmitRecord?.requirementId],
  ([active]) => {
    if (active) prepareForm()
    else prepareSequence += 1
  },
  { immediate: true },
)

watch(() => draft.value.productArchiveId, (value) => {
  if (value) fieldErrors.value.productArchiveId = ''
})
watch(() => draft.value.scope, () => { fieldErrors.value.productArchiveId = ''; updateGeneratedTitle() })
watchEffect(() => { emit('dirty-change', hasUnsavedChanges()); emit('busy-change', saving.value) })
watch(() => draft.value.description, (value, previous) => {
  if (value.trim()) fieldErrors.value.description = ''
  if (isResubmission.value || !initializedSourceId.value || !props.active) return
  if (mallProductRequirementTitlePrefix(value) !== mallProductRequirementTitlePrefix(previous)) updateGeneratedTitle()
})
watch(() => draft.value.title, (value) => {
  if (value.trim()) fieldErrors.value.title = ''
})

onBeforeUnmount(() => {
  clearTimeout(titleLoadTimer)
  prepareSequence += 1
  releaseAllFilePreviews()
})

defineExpose({ hasUnsavedChanges, resetForm, isSaving: () => saving.value, focusFirst: () => descriptionInputRef.value?.focus() })
</script>

<template>
  <div v-if="initialLoading" class="requirement-create-state" role="status">
    <LoaderCircle :size="16" class="requirement-spin" aria-hidden="true" />
    正在准备提议...
  </div>

  <form
    v-else
    class="requirement-create-form"
    :class="{ 'is-attachment-dragging': attachmentDragging }"
    @submit.prevent="save"
    @dragenter.prevent="handleAttachmentDragEnter"
    @dragover.prevent="handleAttachmentDragOver"
    @dragleave.prevent="handleAttachmentDragLeave"
    @drop.prevent="handleAttachmentDrop"
    @paste="handleAttachmentPaste"
  >
    <div v-if="attachmentDragging" class="attachment-drop-overlay" aria-hidden="true">
      <Upload :size="30" />
      <strong>释放附件以上传</strong>
      <span>支持图片、视频及文件</span>
    </div>
    <div class="requirement-create-body">
      <div v-if="errorMessage" class="requirement-form-error" role="alert">{{ errorMessage }}</div>
      <p v-if="submittedPayload && errorMessage" class="requirement-field-hint">内容已锁定，请重试提交以确认结果并继续上传剩余附件。</p>
      <div v-if="seriesScope" class="selected-product-line">
        <span>{{ seriesScope.productScopeLevel === 'categoryB' ? '对应产品系列' : '对应分类' }}</span>
        <strong>{{ mallSeriesProposalLabel(seriesScope) }}</strong>
        <small v-if="mallSeriesProposalParentLabel(seriesScope)">{{ mallSeriesProposalParentLabel(seriesScope) }}</small>
      </div>
      <ProductProposalScopePicker v-else-if="chooseScope" :input-id="fieldId('scope')" :disabled="contentLocked" :error="fieldErrors.productArchiveId" @change="draft.scope = $event" />
      <fieldset v-else-if="needsProductChoice" class="product-choice-fieldset">
        <legend>选择具体产品 <span>*</span></legend>
        <p>请选择这条提议对应商品下的具体产品</p>
        <div class="product-choice-list" role="radiogroup" aria-label="选择具体产品">
          <label
            v-for="option in productOptions"
            :key="option.productArchiveId"
            class="product-choice-option"
            :class="{ 'is-selected': Number(draft.productArchiveId) === option.productArchiveId }"
          >
            <input
              v-model="draft.productArchiveId"
              type="radio"
              name="requirement-product"
              :value="option.productArchiveId"
              :disabled="contentLocked"
              @change="handleProductChoice(option.productArchiveId)"
            />
            <img v-if="option.imageUrl" :src="option.imageUrl" alt="" />
            <span v-else class="product-choice-placeholder" aria-hidden="true">产品</span>
            <span class="product-choice-copy">
              <strong>{{ option.name }}</strong>
              <small>{{ option.model || `档案产品 ${option.productArchiveId}` }}</small>
            </span>
          </label>
        </div>
        <p v-if="fieldErrors.productArchiveId" class="requirement-field-error">{{ fieldErrors.productArchiveId }}</p>
      </fieldset>

      <div v-else-if="selectedProduct" class="selected-product-line">
        <span>对应产品</span>
        <strong>{{ selectedProduct.name }}</strong>
        <small v-if="selectedProduct.model">{{ selectedProduct.model }}</small>
      </div>

      <div v-if="isResubmission && !canSubmit" class="requirement-form-error" role="alert">
        原具体产品已不属于当前商品，暂时无法重新提交。
      </div>

      <div v-else-if="!seriesScope && !chooseScope && !needsProductChoice && !selectedProduct" class="requirement-form-error" role="alert">
        当前商品没有关联有效的产品档案产品，暂时无法提交到产品开发管理系统。
      </div>

      <section class="requirement-section" :aria-labelledby="fieldId('basic-heading')">
        <h3 :id="fieldId('basic-heading')">基础信息</h3>
        <div class="requirement-field">
          <label :for="fieldId('title')">需求名称</label>
          <input
            :id="fieldId('title')"
            v-model="draft.title"
            type="text"
            maxlength="200"
            placeholder="填写需求描述后生成"
            :disabled="contentLocked"
            readonly
            :aria-invalid="Boolean(fieldErrors.title)"
            :aria-describedby="isResubmission ? fieldId('title-hint') : undefined"
          />
          <p v-if="isResubmission" :id="fieldId('title-hint')" class="requirement-field-hint">重提保留原需求名称</p>
          <p v-if="fieldErrors.title" class="requirement-field-error">{{ fieldErrors.title }}</p>
        </div>
      </section>

      <section class="requirement-section" :aria-labelledby="fieldId('content-heading')">
        <h3 :id="fieldId('content-heading')">需求内容</h3>
        <div class="requirement-field">
          <label :for="fieldId('description')">需求描述 <span v-if="!isResubmission">*</span></label>
          <textarea
            :id="fieldId('description')"
            ref="descriptionInputRef"
            v-model="draft.description"
            rows="4"
            placeholder="描述背景、使用场景和现状问题"
            :disabled="contentLocked"
            :aria-invalid="Boolean(fieldErrors.description)"
            :aria-describedby="fieldErrors.description ? fieldId('description-error') : undefined"
          />
          <p v-if="fieldErrors.description" :id="fieldId('description-error')" class="requirement-field-error">{{ fieldErrors.description }}</p>
        </div>

        <div class="requirement-field">
          <label :for="fieldId('outcome')">预期结果</label>
          <textarea
            :id="fieldId('outcome')"
            v-model="draft.expectedOutcome"
            rows="3"
            placeholder="描述希望达成的结果和验收方向"
            :disabled="contentLocked"
          />
        </div>
      </section>

      <div class="requirement-field attachment-field">
        <label>附件</label>
        <div v-if="existingAttachments.length" class="attachment-list" aria-label="现有附件">
          <div v-for="attachment in existingAttachments" :key="attachment.id">
            <el-image
              v-if="mallProductRequirementImageUrl(resubmitRecord, attachment, product)"
              class="attachment-preview"
              :src="mallProductRequirementImageUrl(resubmitRecord, attachment, product)"
              :preview-src-list="[mallProductRequirementImageUrl(resubmitRecord, attachment, product)]"
              fit="cover"
              preview-teleported
              :alt="`${attachment.name}预览`"
              @show="emit('preview-change', true)" @close="emit('preview-change', false)"
            >
              <template #error><span class="attachment-image-error">图片加载失败</span></template>
            </el-image>
            <span v-else class="attachment-file-icon" aria-hidden="true"><Paperclip :size="18" /></span>
            <span :title="attachment.name">{{ attachment.name }}</span>
            <small>{{ formatFileSize(attachment.size) }}</small>
            <button type="button" :aria-label="`移除 ${attachment.name}`" :disabled="saving" @click="removeExistingAttachment(attachment.id)">
              <X :size="14" aria-hidden="true" />
            </button>
          </div>
        </div>
        <FileDropZone
          multiple
          :disabled="saving"
          class="attachment-drop-card"
          aria-label="上传提议附件"
          @files="addFiles"
        >
          <span class="attachment-add-icon" aria-hidden="true"><Plus :size="25" /></span>
          <strong>上传附件</strong>
          <small>可点击、拖拽或粘贴</small>
          <small>支持图片、视频及文件</small>
        </FileDropZone>
        <div v-if="files.length" class="attachment-list" aria-label="待上传附件">
          <div v-for="(file, index) in files" :key="fileIdentity(file)">
            <el-image
              v-if="isImageFile(file)"
              class="attachment-preview"
              :src="filePreviewUrl(file)"
              :preview-src-list="[filePreviewUrl(file)]"
              fit="cover"
              preview-teleported
              :alt="`${file.name}预览`"
              @show="emit('preview-change', true)" @close="emit('preview-change', false)"
            />
            <span v-else class="attachment-file-icon" aria-hidden="true">
              <Paperclip :size="18" />
            </span>
            <span :title="file.name">{{ file.name }}</span>
            <small>{{ formatFileSize(file.size) }}</small>
            <button type="button" :aria-label="`移除 ${file.name}`" :disabled="saving" @click="removeFile(index)">
              <X :size="14" aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
    </div>

    <footer class="requirement-create-footer">
      <button
        type="submit"
        class="requirement-primary-button"
        data-ai-action="mall.product.requirement.submit"
        :disabled="saving || !canSubmit"
      >
        <LoaderCircle v-if="saving" :size="16" class="requirement-spin" aria-hidden="true" />
        <Save v-else :size="16" aria-hidden="true" />
        {{ saving ? '提交中...' : isResubmission ? '重新提交提议' : '提交提议' }}
      </button>
      <button type="button" class="requirement-secondary-button" :disabled="saving" @click="emit('cancel')">{{ isResubmission ? '取消修改' : '取消' }}</button>
    </footer>
  </form>
</template>

<style scoped>
.requirement-create-state,
.requirement-create-form {
  display: flex;
  min-height: 0;
  flex: 1 1 auto;
}

.requirement-create-state {
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #64748b;
  font-size: 13px;
}

.requirement-create-form {
  position: relative;
  isolation: isolate;
  flex-direction: column;
}

.attachment-drop-overlay {
  position: absolute;
  z-index: 20;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 7px;
  border: 2px solid #2563eb;
  border-radius: 8px;
  color: #1d4ed8;
  background: rgba(239, 246, 255, .94);
  pointer-events: none;
}

.attachment-drop-overlay strong { font-size: 16px; font-weight: 800; }
.attachment-drop-overlay span { color: #64748b; font-size: 12px; font-weight: 600; }

.requirement-create-body {
  display: flex;
  min-height: 0;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 14px;
  overflow-y: auto;
  padding: 16px 18px 20px;
  scrollbar-width: thin;
}

.requirement-form-error {
  padding: 9px 11px;
  border: 1px solid #fecaca;
  border-radius: 6px;
  color: #b91c1c;
  background: #fef2f2;
  font-size: 12px;
}

.selected-product-line {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;
  padding: 9px 11px;
  border-radius: 6px;
  color: #64748b;
  background: #f8fafc;
  font-size: 12px;
}

.selected-product-line strong {
  min-width: 0;
  overflow: hidden;
  color: #334155;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.selected-product-line small { margin-left: auto; color: #94a3b8; }

.product-choice-fieldset {
  min-width: 0;
  margin: 0;
  padding: 0;
  border: 0;
}

.product-choice-fieldset legend,
.requirement-field > label {
  color: #334155;
  font-size: 12px;
  font-weight: 650;
}

.product-choice-fieldset legend span,
.requirement-field > label span { color: #dc2626; }
.product-choice-fieldset > p { margin: 4px 0 8px; color: #64748b; font-size: 11px; }

.product-choice-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.product-choice-option {
  display: grid;
  min-width: 0;
  grid-template-columns: 16px 38px minmax(0, 1fr);
  align-items: center;
  gap: 8px;
  padding: 8px;
  border: 1px solid #dbe2ea;
  border-radius: 6px;
  background: #fff;
  cursor: pointer;
}

.product-choice-option:hover { border-color: #93c5fd; }
.product-choice-option.is-selected { border-color: #3b82f6; background: #eff6ff; }
.product-choice-option input { width: 15px; height: 15px; margin: 0; accent-color: #2563eb; }
.product-choice-option img,
.product-choice-placeholder { width: 38px; height: 38px; border-radius: 4px; object-fit: contain; background: #f8fafc; }
.product-choice-placeholder { display: grid; place-items: center; color: #94a3b8; font-size: 10px; }
.product-choice-copy { display: flex; min-width: 0; flex-direction: column; gap: 2px; }
.product-choice-copy strong { overflow: hidden; color: #1f2937; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.product-choice-copy small { overflow: hidden; color: #94a3b8; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }

.requirement-section {
  display: grid;
  min-width: 0;
  gap: 11px;
  padding-top: 2px;
}

.requirement-section + .requirement-section {
  padding-top: 13px;
  border-top: 1px solid #eef2f7;
}

.requirement-section > h3 {
  margin: 0;
  color: #1f2937;
  font-size: 13px;
  font-weight: 650;
  line-height: 1.4;
}

.requirement-field { display: flex; min-width: 0; flex-direction: column; gap: 6px; }
.requirement-field input,
.requirement-field textarea {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid #dbe2ea;
  border-radius: 6px;
  padding: 9px 10px;
  color: #1f2937;
  background: #fff;
  font: inherit;
  font-size: 13px;
  line-height: 1.55;
  outline: none;
  resize: vertical;
}
.requirement-field input { height: 36px; padding-block: 0; }
.requirement-field input:focus,
.requirement-field textarea:focus { border-color: #60a5fa; box-shadow: 0 0 0 3px #dbeafe; }
.requirement-field input:disabled,
.requirement-field textarea:disabled { cursor: not-allowed; background: #f8fafc; }
.requirement-field-hint,
.requirement-field-error { margin: 0; font-size: 11px; line-height: 1.45; }
.requirement-field-hint { color: #64748b; }
.requirement-field-error { color: #b91c1c; }

@media (min-width: 641px) {
  .requirement-field input[readonly] {
    border-color: #dbe2ea;
    color: #475569;
    background: #f1f5f9;
    cursor: default;
  }
  .requirement-field input[readonly]:focus {
    border-color: #cbd5e1;
    box-shadow: 0 0 0 2px #e2e8f0;
  }
}

.attachment-field {
  padding-top: 13px;
  border-top: 1px solid #eef2f7;
}

.attachment-drop-card {
  width: 142px;
  height: 142px;
  box-sizing: border-box;
  flex: 0 0 142px;
  flex-direction: column;
  gap: 6px;
  border-color: #93c5fd;
  border-radius: 10px;
  color: #1d4ed8;
  background: #f8fbff;
}
.attachment-drop-card:hover,
.attachment-drop-card:focus-visible { transform: translateY(-1px); }
.attachment-add-icon {
  display: inline-flex;
  width: 42px;
  height: 42px;
  align-items: center;
  justify-content: center;
  border-radius: 10px;
  color: #2563eb;
  background: #dbeafe;
}
.attachment-drop-card :deep(strong) { color: #1d4ed8; font-size: 13px; font-weight: 800; }
.attachment-drop-card :deep(small) { color: #64748b; font-size: 10px; line-height: 1.2; }
.attachment-list { display: grid; gap: 6px; }
.attachment-list > div {
  display: grid;
  min-width: 0;
  grid-template-columns: 48px minmax(0, 1fr) auto 26px;
  align-items: center;
  gap: 7px;
  min-height: 48px;
  padding: 6px 8px;
  border-radius: 5px;
  background: #f8fafc;
  color: #475569;
  font-size: 12px;
}
.attachment-preview {
  display: block;
  width: 48px;
  height: 48px;
  border: 1px solid #dbe2ea;
  border-radius: 4px;
  object-fit: cover;
  background: #fff;
}
.attachment-preview :deep(.el-image__inner) { width: 100%; height: 100%; object-fit: cover; }
.attachment-image-error { display: grid; height: 100%; place-items: center; color: #64748b; font-size: 11px; text-align: center; }
.attachment-file-icon {
  display: grid;
  width: 48px;
  height: 48px;
  place-items: center;
  color: #64748b;
}
.attachment-list > div > span:not(.attachment-file-icon) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.attachment-list small { color: #94a3b8; }
.attachment-list button { display: grid; width: 26px; height: 26px; place-items: center; border: 0; color: #64748b; background: transparent; cursor: pointer; }
.requirement-create-footer {
  display: flex;
  flex: 0 0 auto;
  justify-content: center;
  gap: 10px;
  padding: 12px 18px;
  border-top: 1px solid #e5e7eb;
  background: #fff;
}

.requirement-primary-button,
.requirement-secondary-button {
  display: inline-flex;
  min-width: 96px;
  min-height: 36px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border-radius: 6px;
  padding: 0 16px;
  cursor: pointer;
  font: inherit;
  font-size: 13px;
  font-weight: 650;
}
.requirement-primary-button { border: 1px solid #2563eb; color: #fff; background: #2563eb; }
.requirement-secondary-button { border: 1px solid #dbe2ea; color: #475569; background: #fff; }
.requirement-primary-button:disabled,
.requirement-secondary-button:disabled { cursor: not-allowed; opacity: .55; }
.requirement-spin { animation: requirement-spin 800ms linear infinite; }
@keyframes requirement-spin { to { transform: rotate(360deg); } }

@media (max-width: 640px) {
  .product-choice-list { grid-template-columns: minmax(0, 1fr); }
  .requirement-create-body { padding-inline: 14px; }
}
</style>
