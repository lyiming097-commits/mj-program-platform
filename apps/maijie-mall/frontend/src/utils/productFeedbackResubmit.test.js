import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const form = readFileSync(new URL('../components/ProductFeedbackCreateForm.vue', import.meta.url), 'utf8')
const records = readFileSync(new URL('../components/ProductFeedbackRecordsDialog.vue', import.meta.url), 'utf8')

test('only rejected own proposals expose the resubmission action', () => {
  assert.match(records, /v-if="activeSection === 'mine'" class="requirement-record-actions"/)
  assert.match(records, /v-if="record\.stage === MALL_PRODUCT_REQUIREMENT_REJECTED_STAGE"/)
  assert.match(records, /data-ai-action="mall\.product\.requirement\.resubmit\.edit"/)
  assert.match(records, /await apiGet\(`\/api\/maijie-mall\/product-requirements\/\$\{record\.requirementId\}`/)
  assert.match(records, /confirmDiscardIfNeeded\(\)/)
  assert.match(records, /editTrigger\.focus\(\)/)
})

test('resubmission reuses the form while keeping title and product immutable', () => {
  assert.match(form, /\sreadonly\s/)
  assert.match(form, /!isResubmission\.value && productOptions\.value\.length > 1/)
  assert.match(form, /existingAttachments\.value = Array\.isArray\(record\.attachments\)/)
  assert.match(form, /v-else-if="!chooseScope && !needsProductChoice && !selectedProduct" class="requirement-form-error"/)
  assert.match(form, /mallProductResubmissionPayload\(draft\.value, existingAttachments\.value\)/)
  assert.match(form, /await apiUpload\(path, formData, \{ timeoutMs: 175000 \}\)/)
  assert.match(form, /latest\?\.data\?\.stage !== '待审核'/)
  assert.match(form, /hasUnsavedChanges, resetForm, isSaving/)
})

test('new proposals derive a read-only title from the description and reserve its prefix', () => {
  assert.match(form, /watch\(\(\) => draft\.value\.description/)
  assert.match(form, /draft\.value\.title = mallProductRequirementTitle\(draft\.value\.description, previewTitleIdentity\.value\)/)
  assert.match(form, /titlePrefix: mallProductRequirementTitlePrefix\(draft\.value\.description\)/)
  assert.match(form, /description: !isResubmission\.value && !draft\.value\.description\.trim\(\)/)
})

test('only the mine tab exposes delete with confirmation and scope; counts refresh after deletion', () => {
  assert.match(records, /v-if="activeSection === 'mine'" class="requirement-record-actions"/)
  assert.match(records, /data-ai-action="mall\.product\.requirement\.delete"/)
  assert.match(records, /await ElMessageBox\.confirm\(/)
  assert.match(records, /await apiDelete\(`\/api\/maijie-mall\/product-requirements\/\$\{requirementId\}\?\$\{query\}`\)/)
  assert.match(records, /emit\('summary', \{ sourceId, openCount: openTotal\.value \}\)/)
  assert.match(records, /MALL_PRODUCT_FEEDBACK_WORKFLOW_CHANGED_EVENT/)
})

test('saved proposal images use the authenticated preview and native enlarged viewer', () => {
  assert.match(records, /:src="mallProductRequirementImageUrl\(record, attachment, product\)"/)
  assert.match(records, /:preview-src-list="\[mallProductRequirementImageUrl\(record, attachment, product\)\]"/)
  assert.match(form, /:src="mallProductRequirementImageUrl\(resubmitRecord, attachment, product\)"/)
  assert.match(records, /<template #error><span class="requirement-image-error">图片加载失败<\/span><\/template>/)
})

test('proposal attachments support click, full-form drag and clipboard upload', () => {
  assert.match(form, /import FileDropZone from '\.\/FileDropZone\.vue'/)
  assert.match(form, /@dragenter\.prevent="handleAttachmentDragEnter"/)
  assert.match(form, /@drop\.prevent="handleAttachmentDrop"/)
  assert.match(form, /@paste="handleAttachmentPaste"/)
  assert.match(form, /class="attachment-drop-card"/)
  assert.match(form, /@files="addFiles"/)
  assert.match(form, /v-if="attachmentDragging" class="attachment-drop-overlay"/)
})
