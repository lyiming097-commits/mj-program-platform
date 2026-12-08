import { PRODUCT_LIFECYCLE_OPTIONS } from './tempProductArchiveFields.js'

function hasText(value) {
  const text = String(value ?? '').trim()
  return Boolean(text && !['[]', '{}', 'null'].includes(text))
}

function hasCompleteCategoryPath(product) {
  const path = Array.isArray(product?.category_path) ? product.category_path : []
  return [3, 4].includes(path.length) && path.every(item => hasText(item?.name ?? item))
}

export function missingTempProductReviewFields(product = {}) {
  // This mirrors the Product Archive create form. Draft-only commercial and
  // archive enrichment fields must not block a conversion request.
  const checks = [
    ['一二三级分类', hasCompleteCategoryPath(product)],
    ['产品简称', hasText(product.name)],
    ['产品名称', hasText(product.full_name)],
    ['金蝶代码', hasText(product.kingdee_code)],
    ['型号', hasText(product.model)],
    ['单位', hasText(product.unit)],
    ['品牌', hasText(product.brand)],
    ['生命周期', PRODUCT_LIFECYCLE_OPTIONS.includes(String(product.lifecycle || '').trim())],
  ]
  return checks.filter(([, complete]) => !complete).map(([label]) => label)
}
