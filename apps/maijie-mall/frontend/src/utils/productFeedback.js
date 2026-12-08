const FEEDBACK_TITLE_MAX_LENGTH = 200
const FEEDBACK_TITLE_OPTIONAL_TEXT_RESERVE = 40

export const MALL_PRODUCT_FEEDBACK_APP_ID = 'maijie-mall'
export const MALL_PRODUCT_REQUIREMENT_CREATED_EVENT = 'mall-product-requirement-created'
export const MALL_PRODUCT_FEEDBACK_WORKFLOW_CHANGED_EVENT = 'mall-product-requirement-changed'
export const MALL_PRODUCT_REQUIREMENT_STAGES = Object.freeze([
  '待审核',
  '未排期',
  '排期中',
  '待讨论',
  '开发中',
  '暂停',
  '已完成',
])
export const MALL_PRODUCT_REQUIREMENT_REJECTED_STAGE = '已驳回'

// Older商城数据可能仍带有历史“已归档”阶段；开发管理已统一使用“已完成”。
export function mallProductRequirementStage(value) {
  const stage = normalizedText(value)
  return stage === '已归档' ? '已完成' : stage
}
export function mallProductResubmissionPayload(draft, attachments) {
  return {
    description: String(draft?.description || '').trim(),
    expectedOutcome: String(draft?.expectedOutcome || '').trim(),
    keepAttachmentIds: attachments.map(item => item.id),
  }
}
export const MALL_PRODUCT_REQUIREMENT_OPEN_STAGES = Object.freeze(
  ['待审核', '未排期', '排期中', '待讨论', '开发中', '暂停'],
)

export function mallProductRequirementStages(scope) {
  return scope === 'mine'
    ? [...MALL_PRODUCT_REQUIREMENT_STAGES, MALL_PRODUCT_REQUIREMENT_REJECTED_STAGE]
    : [...MALL_PRODUCT_REQUIREMENT_STAGES]
}

export function mallProductRequirementVisibleRecords(items, scope) {
  const rows = Array.isArray(items) ? items : []
  return scope === 'mine'
    ? rows
    : rows.filter(item => item?.stage !== MALL_PRODUCT_REQUIREMENT_REJECTED_STAGE)
}

export const MALL_PRODUCT_FEEDBACK_BUCKET_WAITING = 'waiting'
export const MALL_PRODUCT_FEEDBACK_BUCKET_PROCESSING = 'processing'
export const MALL_PRODUCT_FEEDBACK_BUCKET_COMPLETED = 'completed'

function normalizedText(value) {
  return String(value ?? '').trim()
}

function commodityId(product) {
  const commodity = product?.commodity || product?.commodity_info || {}
  return normalizedText(commodity.id)
}

function normalizedArchiveId(product) {
  const value = Number(product?.product_archive_id ?? product?.productArchiveId ?? 0)
  return Number.isSafeInteger(value) && value > 0 ? value : 0
}

export function mallProductFeedbackLabel(product) {
  return normalizedText(
    product?.name
      || product?.short_name
      || product?.full_name
      || '未命名商品',
  )
}

export function mallProductFeedbackSourceId(product) {
  const linkedCommodityId = commodityId(product)
  if (linkedCommodityId) return `product-card:commodity:${linkedCommodityId}`

  const archiveProductId = normalizedArchiveId(product)
  if (archiveProductId) return `product-card:archive-product:${archiveProductId}`

  const localProductId = normalizedText(product?.id)
  if (!localProductId) return ''
  if (product?.is_discount) return `product-card:discount-product:${localProductId}`
  if (product?.is_custom_product) return `product-card:custom-product:${localProductId}`
  return `product-card:mall-product:${localProductId}`
}

export function mallProductRequirementOptions(product) {
  const members = Array.isArray(product?.commodity_products) && product.commodity_products.length
    ? product.commodity_products
    : [product]
  const result = []
  const seen = new Set()
  for (const member of members) {
    const productArchiveId = normalizedArchiveId(member)
    if (!productArchiveId || seen.has(productArchiveId)) continue
    seen.add(productArchiveId)
    result.push({
      productArchiveId,
      name: normalizedText(
        member?.short_name || member?.name || member?.full_name || `产品 ${productArchiveId}`,
      ),
      model: normalizedText(member?.model || member?.sku),
      imageUrl: normalizedText(member?.image_url || member?.image_preview_url),
    })
  }
  return result
}

export function mallProductRequirementDefaultArchiveId(product) {
  const options = mallProductRequirementOptions(product)
  if (!options.length) return 0

  const optionIds = new Set(options.map(item => item.productArchiveId))
  const members = Array.isArray(product?.commodity_products) && product.commodity_products.length
    ? product.commodity_products
    : [product]

  const explicitlyRepresentative = members.find((member) => {
    const commodity = member?.commodity || member?.commodity_info || {}
    return commodity.isRepresentative === true || commodity.is_representative === true
  })
  const explicitArchiveId = normalizedArchiveId(explicitlyRepresentative)
  if (optionIds.has(explicitArchiveId)) return explicitArchiveId

  const commodity = product?.commodity || product?.commodity_info || {}
  const configuredArchiveId = Number(
    commodity.representativeProductId
      ?? commodity.representative_product_id
      ?? commodity.representativeProduct?.id,
  )
  if (optionIds.has(configuredArchiveId)) return configuredArchiveId

  // Commodity cards are serialized from their representative product.
  const cardArchiveId = normalizedArchiveId(product)
  if (optionIds.has(cardArchiveId)) return cardArchiveId

  return options[0].productArchiveId
}

export function mallProductRequirementArchiveIds(product) {
  return mallProductRequirementOptions(product).map(item => item.productArchiveId)
}

const REQUIREMENT_IMAGE_TYPES = new Set(['image/jpeg', 'image/png', 'image/gif', 'image/webp', 'image/avif', 'image/bmp'])

export function isMallRequirementImageAttachment(attachment) {
  const type = String(attachment?.contentType || '').split(';')[0].trim().toLowerCase()
  if (REQUIREMENT_IMAGE_TYPES.has(type)) return true
  if (type && type !== 'application/octet-stream') return false
  return /\.(jpe?g|png|gif|webp|avif|bmp)$/i.test(String(attachment?.name || ''))
}

export function mallProductRequirementImageUrl(record, attachment, product) {
  const requirementId = Number(record?.requirementId)
  const attachmentId = Number(attachment?.id)
  if (!Number.isSafeInteger(requirementId) || requirementId <= 0
    || !Number.isSafeInteger(attachmentId) || attachmentId <= 0
    || !isMallRequirementImageAttachment(attachment)) return ''
  const sourceId = record?.sourceId === 'product-category-proposals'
    ? record.sourceId : mallProductFeedbackSourceId(product)
  if (!sourceId) return ''
  const query = new URLSearchParams({
    sourceId,
    productArchiveIds: mallProductRequirementArchiveIds(product).join(','),
  })
  return `/api/maijie-mall/product-requirements/${requirementId}/attachments/${attachmentId}/image?${query}`
}

export function buildMallProductRequirementTitleContext(product, productArchiveId, titleIdentity = {}) {
  const normalizedProductArchiveId = Number(productArchiveId)
  const selectedProduct = mallProductRequirementOptions(product).find(
    item => item.productArchiveId === normalizedProductArchiveId,
  )
  return buildMallProductFeedbackContext(selectedProduct || product, titleIdentity)
}

export function mallProductRequirementScopes(products) {
  const result = []
  const seen = new Set()
  for (const product of Array.isArray(products) ? products : []) {
    const sourceId = mallProductFeedbackSourceId(product)
    if (!sourceId || seen.has(sourceId)) continue
    seen.add(sourceId)
    result.push({
      sourceId,
      productArchiveIds: mallProductRequirementArchiveIds(product),
    })
  }
  return result
}

export function mallProductFeedbackSourceIds(products) {
  return [...new Set(
    (Array.isArray(products) ? products : [])
      .map(mallProductFeedbackSourceId)
      .filter(Boolean),
  )]
}

export function isMallProductRequirementOpen(record) {
  return MALL_PRODUCT_REQUIREMENT_OPEN_STAGES.includes(mallProductRequirementStage(record?.stage))
}

export function indexMallProductFeedbackOpenCounts(items) {
  const result = {}
  for (const item of Array.isArray(items) ? items : []) {
    const sourceId = normalizedText(item?.sourceId ?? item?.source_id)
    if (!sourceId) continue
    if (Object.hasOwn(item, 'openCount') || Object.hasOwn(item, 'open_count')) {
      result[sourceId] = Math.max(0, Number(item?.openCount ?? item?.open_count) || 0)
      continue
    }
    if (!Object.hasOwn(result, sourceId)) result[sourceId] = 0
    if (isMallProductRequirementOpen(item)) result[sourceId] += 1
  }
  return result
}

export function isMallProductFeedbackFinished(record) {
  return !isMallProductRequirementOpen(record)
}

export function mallProductFeedbackBucket(record) {
  const stage = mallProductRequirementStage(record?.stage)
  if (stage === '待审核') return MALL_PRODUCT_FEEDBACK_BUCKET_WAITING
  if (stage === '已完成') return MALL_PRODUCT_FEEDBACK_BUCKET_COMPLETED
  return MALL_PRODUCT_FEEDBACK_BUCKET_PROCESSING
}

export function mallProductFeedbackDateCode(value = new Date()) {
  const date = value instanceof Date ? value : new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return [
    String(date.getFullYear()).slice(-2),
    String(date.getMonth() + 1).padStart(2, '0'),
    String(date.getDate()).padStart(2, '0'),
  ].join('')
}

export function mallProductFeedbackTitleIdentity({ dateCode, sequence } = {}) {
  const normalizedDateCode = normalizedText(dateCode)
  const normalizedSequence = Math.max(0, Math.trunc(Number(sequence) || 0))
  if (!/^\d{6}$/.test(normalizedDateCode) || !normalizedSequence) return ''
  return `${normalizedDateCode}-${String(normalizedSequence).padStart(2, '0')}`
}

export function mallProductRequirementTitlePrefix(description) {
  const characters = Array.from(normalizedText(description).replace(/\s+/g, ' '))
  return characters.slice(0, 12).join('') + (characters.length > 12 ? '…' : '')
}

export function mallProductRequirementTitle(description, identity) {
  const prefix = mallProductRequirementTitlePrefix(description)
  const suffix = mallProductFeedbackTitleIdentity(identity)
  return prefix ? `${prefix}${suffix ? `-${suffix}` : ''}` : ''
}

export function mallProductRequirementDisplayTitle(record) {
  const title = normalizedText(record?.title)
  const preview = mallProductRequirementTitlePrefix(record?.description)
  if (!preview) return title || '未命名提议'
  const suffix = title.match(/-\d{6}-\d{2,}(?:-.*)?$/)?.[0] || ''
  return `${preview}${suffix}`
}

export function nextMallProductFeedbackFallbackTitleIdentity(productArchiveId, value = new Date()) {
  const normalizedProductArchiveId = normalizedText(productArchiveId)
  const dateCode = mallProductFeedbackDateCode(value)
  if (!normalizedProductArchiveId || !dateCode) return {}
  return { dateCode, sequence: 1 }
}

export function buildMallProductFeedbackContext(product, titleIdentity = {}) {
  const sourceLabel = mallProductFeedbackLabel(product)
  const titlePrefix = '关于「'
  const titleSuffix = '」的问题'
  const identity = mallProductFeedbackTitleIdentity(titleIdentity)
  const identitySuffix = identity ? `-${identity}` : ''
  const optionalTextReserve = identity ? FEEDBACK_TITLE_OPTIONAL_TEXT_RESERVE : 0
  const availableLabelLength = Math.max(
    0,
    FEEDBACK_TITLE_MAX_LENGTH
      - titlePrefix.length
      - titleSuffix.length
      - identitySuffix.length
      - optionalTextReserve,
  )
  const titleLabel = sourceLabel.slice(0, availableLabelLength)

  return {
    sourceId: mallProductFeedbackSourceId(product),
    sourceTypeLabel: '关联商品',
    sourceLabel,
    initialTitle: `${titlePrefix}${titleLabel}${titleSuffix}${identitySuffix}`,
    titleHint: '如需补充简述，请在编号后按“-问题简述”格式继续填写，例如：-桌面有划痕',
  }
}
