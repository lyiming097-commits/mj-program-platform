import { classroomCategoryAssignment, fallbackClassroomCategory } from './classroomCategories.js'

export const SOLUTION_MANUAL_ORDER = '_solution_manual_order'

export function solutionManualOrder(item) {
  const value = item?.snapshot_json?.[SOLUTION_MANUAL_ORDER]
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null
}

export function preserveSolutionItemOrder(snapshot, previousSnapshot) {
  const order = solutionManualOrder({ snapshot_json: previousSnapshot })
  return order === null ? snapshot : { ...snapshot, [SOLUTION_MANUAL_ORDER]: order }
}

export function nextSolutionManualOrder(items) {
  const ranks = items.map(solutionManualOrder).filter(value => value !== null)
  return ranks.length ? Math.max(...ranks) + 1 : null
}

const collator = new Intl.Collator('zh-CN', {
  numeric: true,
  sensitivity: 'base',
})

function text(value) {
  return String(value ?? '').trim()
}

function nullableNumber(value) {
  if (value === null || value === undefined || text(value) === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function compareText(left, right) {
  const a = text(left)
  const b = text(right)
  if (!a && !b) return 0
  if (!a) return 1
  if (!b) return -1
  return collator.compare(a, b)
}

function compareTextDescending(left, right) {
  const a = text(left)
  const b = text(right)
  if (!a && !b) return 0
  if (!a) return 1
  if (!b) return -1
  return collator.compare(b, a)
}

function compareNumberDescending(left, right) {
  const a = nullableNumber(left)
  const b = nullableNumber(right)
  if (a === null && b === null) return 0
  if (a === null) return 1
  if (b === null) return -1
  return b - a
}

function compareNumberAscending(left, right) {
  const a = nullableNumber(left)
  const b = nullableNumber(right)
  if (a === null && b === null) return 0
  if (a === null) return 1
  if (b === null) return -1
  return a - b
}

function categoryPath(item) {
  const snapshot = item?.snapshot_json || {}
  const path = snapshot.category_path || snapshot.target_category_path
  if (Array.isArray(path) && path.length) return path.map(text)
  return [
    snapshot.primary_category_name || snapshot.category_a || snapshot.product_domain,
    snapshot.category_b || snapshot.second_category_name || snapshot.category_level2,
    snapshot.category_c || snapshot.third_category_name || snapshot.category_level3,
    snapshot.category_d || snapshot.levelFour || snapshot.fourth_category_name || snapshot.category_level4,
  ].map(text)
}

function categoryOrderPath(item) {
  const snapshot = item?.snapshot_json || {}
  const path = snapshot.category_order_path || snapshot.category_sort_orders
  return Array.isArray(path) ? path : []
}

function formalName(item) {
  const snapshot = item?.snapshot_json || {}
  return snapshot.full_name || item?.full_name || snapshot.name || item?.product_name
}

function aiPrice(item) {
  const snapshot = item?.snapshot_json || {}
  return item?.a1_unit_price
    ?? item?.a1_price
    ?? item?.cost_price
    ?? snapshot.a1_price
    ?? snapshot.cost_price
}

function model(item) {
  const snapshot = item?.snapshot_json || {}
  return snapshot.model || item?.model
}

/**
 * Shared display order for all solution lists. The input array is not mutated.
 */
export function sortSolutionItems(items) {
  const ordered = (Array.isArray(items) ? items : [])
    .map((item, index) => ({ item, index }))
    .sort((left, right) => {
      const leftPath = categoryPath(left.item)
      const rightPath = categoryPath(right.item)
      const leftOrder = categoryOrderPath(left.item)
      const rightOrder = categoryOrderPath(right.item)
      return compareNumberAscending(solutionManualOrder(left.item), solutionManualOrder(right.item))
        || compareNumberAscending(leftOrder[1], rightOrder[1])
        || compareNumberAscending(leftOrder[2], rightOrder[2])
        || compareText(leftPath[1], rightPath[1])
        || compareText(leftPath[2], rightPath[2])
        || compareNumberAscending(leftOrder[3], rightOrder[3])
        || compareText(leftPath[3], rightPath[3])
        || compareText(formalName(left.item), formalName(right.item))
        || compareNumberDescending(aiPrice(left.item), aiPrice(right.item))
        || compareTextDescending(model(left.item), model(right.item))
        || left.index - right.index
    })
    .map(({ item }) => item)

  // Ranks are local to a room; ties between rooms retain the legacy ordering.
  // Always comparing ranks also supports product lists with legacy room names
  // without introducing a non-transitive, conditional room comparator.
  return ordered
}

export function orderOptionBundleItems(sourceItems) {
  const children = new Map()
  for (const item of sourceItems) {
    const snapshot = item.snapshot_json || {}
    if (!snapshot.option_component || !snapshot.option_bundle_key) continue
    if (!children.has(snapshot.option_bundle_key)) children.set(snapshot.option_bundle_key, [])
    children.get(snapshot.option_bundle_key).push(item)
  }
  const ordered = []
  for (const item of sourceItems) {
    if (item.snapshot_json?.option_component) continue
    ordered.push(item)
    const key = item.snapshot_json?.option_bundle_key
    if (children.has(key)) {
      ordered.push(...children.get(key))
      children.delete(key)
    }
  }
  for (const remaining of children.values()) ordered.push(...remaining)
  // Keep legacy orphan components visible instead of losing rows.
  const included = new Set(ordered)
  for (const item of sourceItems) if (!included.has(item)) ordered.push(item)
  return ordered
}

export function canReorderSolutionItem(item) {
  return Boolean(item && !item.__row_type
    && !item.snapshot_json?.option_component && !item.snapshot_json?.classroom_fixed_item)
}

export function effectiveSolutionCategory(item, categories) {
  const saved = fallbackClassroomCategory(item)
  const group = categories.find(value => value.key === saved.group_key)
  if (!group) return saved
  return classroomCategoryAssignment(group, group.children.find(child => child.key === saved.child_key))
}

const categoryKey = category => JSON.stringify([category?.group_key || '', category?.child_key || ''])

/** Canonical order for saving and export, including newly generated options. */
export function orderSolutionRoomItems(items, categories = []) {
  const ordered = sortSolutionItems(items)
  if (!categories.length) return orderOptionBundleItems(ordered)
  const buckets = new Map()
  for (const group of categories) {
    buckets.set(categoryKey(classroomCategoryAssignment(group)), [])
    for (const child of group.children) buckets.set(categoryKey(classroomCategoryAssignment(group, child)), [])
  }
  for (const item of ordered) {
    const key = categoryKey(effectiveSolutionCategory(item, categories))
    if (!buckets.has(key)) buckets.set(key, [])
    buckets.get(key).push(item)
  }
  return [...buckets.values()].flatMap(orderOptionBundleItems)
}

/** Plan a move without changing row data. The caller commits only on drop. */
export function planSolutionItemMove(roomItems, source, target, {
  position = 'before', category = null, categories = [], productBusiness = false,
} = {}) {
  if (!canReorderSolutionItem(source) || !roomItems.includes(source)) return null
  const room = source.classroom_type || ''
  if (roomItems.some(item => (item.classroom_type || '') !== room) && !productBusiness) return null
  if (target && (!roomItems.includes(target) || (!productBusiness && (target.classroom_type || '') !== room))) return null
  if (!target && !category && !productBusiness) return null
  const bundleKey = source.snapshot_json?.option_bundle_key
  const moving = roomItems.filter(item => item === source || (bundleKey
    && item.snapshot_json?.option_component && item.snapshot_json?.option_bundle_key === bundleKey))
  if (moving.includes(target)) return null
  const destination = productBusiness ? null : (category || effectiveSolutionCategory(target, categories))
  const keyOf = item => productBusiness ? '' : categoryKey(effectiveSolutionCategory(item, categories))
  const destinationKey = productBusiness ? '' : categoryKey(destination)
  const buckets = new Map()
  if (productBusiness) buckets.set('', [])
  else for (const group of categories) {
    buckets.set(categoryKey(classroomCategoryAssignment(group)), [])
    for (const child of group.children) buckets.set(categoryKey(classroomCategoryAssignment(group, child)), [])
  }
  for (const item of roomItems) {
    if (moving.includes(item)) continue
    const key = keyOf(item)
    if (!buckets.has(key)) buckets.set(key, [])
    buckets.get(key).push(item)
  }
  if (!buckets.has(destinationKey)) buckets.set(destinationKey, [])
  const bucket = buckets.get(destinationKey)
  let index = bucket.length
  if (target) {
    const targetKey = target.snapshot_json?.option_bundle_key
    const targets = targetKey ? bucket.filter(item => item.snapshot_json?.option_bundle_key === targetKey) : [target]
    const positions = targets.map(item => bucket.indexOf(item)).filter(value => value >= 0)
    if (!positions.length) return null
    index = position === 'after' ? Math.max(...positions) + 1 : Math.min(...positions)
  }
  bucket.splice(index, 0, ...moving)
  const ordered = [...buckets.values()].flat()
  const sameCategory = productBusiness || moving.every(item => categoryKey(fallbackClassroomCategory(item)) === destinationKey)
  if (sameCategory && ordered.every((item, i) => item === roomItems[i])) return null
  return { ordered, moving, category: destination }
}
