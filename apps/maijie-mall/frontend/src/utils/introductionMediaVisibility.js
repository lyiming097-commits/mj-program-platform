import { categoryIntroductionVideos } from './categoryIntroductionVideos.js'

const previewCategoryNames = new Set(['讲台系列产品', '讲台显示器系列产品'])

export function isCategoryMediaPreview(category) {
  return previewCategoryNames.has(String(category?.name || '').trim())
}

export function hasCategoryIntroductionVideo(category) {
  return categoryIntroductionVideos(category).length > 0 || isCategoryMediaPreview(category)
}

export function hasProductIntroductionSwitch(product, archiveProduct, videoUrl) {
  const shortName = String(archiveProduct?.shortName || product?.name || '').trim()
  return Boolean(videoUrl) || shortName === '尊享款讲台-001'
}
