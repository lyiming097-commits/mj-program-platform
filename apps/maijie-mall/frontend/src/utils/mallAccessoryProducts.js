export const LECTERN_ACCESSORY_CATEGORY_NAME = '讲台附件系列产品'

function categoryName(value) {
  return String(value || '').trim()
}

export function isLecternAccessoryCategory(category) {
  return categoryName(category?.name) === LECTERN_ACCESSORY_CATEGORY_NAME
}

export function isLecternAccessoryProduct(product) {
  const path = Array.isArray(product?.category_path) ? product.category_path : []
  return path.some(name => categoryName(name) === LECTERN_ACCESSORY_CATEGORY_NAME)
    || categoryName(product?.category_name) === LECTERN_ACCESSORY_CATEGORY_NAME
}

export function moveLecternAccessoryCategoryLast(categories) {
  const normalized = (Array.isArray(categories) ? categories : []).map(category => ({
    ...category,
    children: moveLecternAccessoryCategoryLast(category?.children),
  }))

  return normalized
    .map((category, index) => ({ category, index }))
    .sort((left, right) => {
      const leftAccessory = isLecternAccessoryCategory(left.category)
      const rightAccessory = isLecternAccessoryCategory(right.category)
      if (leftAccessory === rightAccessory) return left.index - right.index
      return leftAccessory ? 1 : -1
    })
    .map(item => item.category)
}
