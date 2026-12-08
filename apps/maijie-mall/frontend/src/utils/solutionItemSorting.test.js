import assert from 'node:assert/strict'
import test from 'node:test'
import {
  SOLUTION_MANUAL_ORDER, sortSolutionItems, solutionManualOrder,
  preserveSolutionItemOrder, planSolutionItemMove, orderSolutionRoomItems, nextSolutionManualOrder,
} from './solutionItemSorting.js'
import { cloneDefaultClassroomCategories } from './classroomCategories.js'
import { copyTemplateClassroomItems } from './classroomTemplate.js'

const categories = cloneDefaultClassroomCategories()
const display = { group_key: 'equipment', group_name: '通用设备', child_key: 'display', child_name: '显示设备' }
const network = { ...display, child_key: 'network', child_name: '网络设备' }
const furniture = { group_key: 'furniture', group_name: '家具', child_key: '', child_name: '' }
const row = (id, category = display, extra = {}) => ({
  id, classroom_type: '教室一', quantity: 1, a1_unit_price: 100,
  snapshot_json: { name: `产品${id}`, model: `M${id}`, classroom_category: category, ...extra },
})
const ids = items => items.map(item => item.id)
const apply = move => move.ordered.map((item, index) => ({ ...item, snapshot_json: {
  ...item.snapshot_json, [SOLUTION_MANUAL_ORDER]: index,
  ...(move.moving.includes(item) && move.category ? { classroom_category: move.category } : {}),
} }))

test('old rows retain automatic ordering; manual ranks survive price changes and append new products', () => {
  const a = row(1), b = row(2), c = row(3)
  assert.deepEqual(ids(sortSolutionItems([c, a, b])), [1, 2, 3])
  const ordered = apply(planSolutionItemMove([a, b, c], c, a, { categories }))
  ordered[0].a1_unit_price = 0
  ordered[0].snapshot_json.name = '最后的名字'
  assert.deepEqual(ids(sortSolutionItems([...ordered, row(4)])), [3, 1, 2, 4])
})

test('hover planning is pure; no-op and cross-room moves do not mutate data', () => {
  const items = [row(1), row(2), row(3)]
  const before = structuredClone(items)
  assert.equal(planSolutionItemMove(items, items[0], items[1], { categories }), null)
  assert.equal(planSolutionItemMove(items, items[0], items[0], { categories }), null)
  assert.equal(planSolutionItemMove(items, items[0], { ...row(4), classroom_type: '教室二' }, { categories }), null)
  planSolutionItemMove(items, items[2], items[0], { categories })
  assert.deepEqual(items, before)
})

test('move to an empty category or parent unclassified section without changing catalog categories', () => {
  const a = row(1), b = row(2, network)
  a.snapshot_json.category_path = ['正式产品', '显示产品']
  const move = planSolutionItemMove([a, b], a, null, { category: furniture, categories })
  const moved = apply(move)
  assert.deepEqual(ids(moved), [2, 1])
  assert.deepEqual(moved[1].snapshot_json.category_path, ['正式产品', '显示产品'])
  assert.deepEqual(moved[1].snapshot_json.classroom_category, furniture)
  const parent = { ...display, child_key: '', child_name: '' }
  const unclassified = apply(planSolutionItemMove(moved, moved[1], null, { category: parent, categories }))
  assert.deepEqual(ids(orderSolutionRoomItems(unclassified, categories)), [1, 2])
})

test('parent and options move as one unit; fixed rows and components cannot be sources', () => {
  const parent = row(1, display, { option_parent: true, option_bundle_key: 'bundle-a' })
  const child = row(2, display, { option_component: true, option_bundle_key: 'bundle-a' })
  const target = row(3, network)
  const fixedA = row(4, furniture, { classroom_fixed_item: 'a' })
  const fixedB = row(5, furniture, { classroom_fixed_item: 'b' })
  const items = [parent, child, target, fixedA, fixedB]
  assert.equal(planSolutionItemMove(items, child, target, { categories }), null)
  assert.equal(planSolutionItemMove(items, fixedA, target, { categories }), null)
  const moved = apply(planSolutionItemMove(items, parent, target, { position: 'after', categories }))
  assert.deepEqual(ids(moved), [3, 1, 2, 4, 5])
  assert.deepEqual(moved[1].snapshot_json.classroom_category, network)
  assert.deepEqual(moved[2].snapshot_json.classroom_category, network)
  assert.deepEqual(ids(moved.filter(item => item.snapshot_json.classroom_fixed_item)), [4, 5])
})

test('product lists support legacy classroom names; room-specific ranks stay ordered when mixed', () => {
  const a = row(1), b = { ...row(2), classroom_type: '' }, c = { ...row(3), classroom_type: '默认教室' }
  const moved = apply(planSolutionItemMove([a, b, c], c, a, { productBusiness: true }))
  assert.deepEqual(ids(sortSolutionItems(moved)), [3, 1, 2])
  const x = row(4), y = row(5)
  const other = apply(planSolutionItemMove([x, y], y, x, { productBusiness: true }))
    .map(item => ({ ...item, classroom_type: '教室二' }))
  const mixed = sortSolutionItems([...moved, ...other])
  assert.deepEqual(ids(mixed.filter(item => item.classroom_type === '教室二')), [5, 4])
})

test('recreated options and new category products export in the same order as the table', () => {
  const parent = row(1, display, { option_parent: true, option_bundle_key: 'a', [SOLUTION_MANUAL_ORDER]: 0 })
  const old = row(2, network, { [SOLUTION_MANUAL_ORDER]: 1 })
  const child = row(3, display, { option_component: true, option_bundle_key: 'a' })
  assert.deepEqual(ids(orderSolutionRoomItems([parent, old, child, row(4)], categories)), [1, 3, 4, 2])
})

test('template classroom copy and replacement preserve manual order without reusing identities', () => {
  const a = row(1, display, { [SOLUTION_MANUAL_ORDER]: 1 }), b = row(2, display, { [SOLUTION_MANUAL_ORDER]: 0 })
  a.lineage_key = 'source-a'
  let id = 10
  const copied = copyTemplateClassroomItems([a, b], '教室二', 9, () => id++)
  assert.deepEqual(ids(sortSolutionItems(copied)), [11, 10])
  assert.equal(copied[0].lineage_key, undefined)
  assert.equal(solutionManualOrder({ snapshot_json: preserveSolutionItemOrder({ name: '新产品' }, b.snapshot_json) }), 0)
  assert.deepEqual(ids([a, b]), [1, 2])
})

test('new rows append in insertion order only after the classroom has manual order', () => {
  const items = [row(1)]
  assert.equal(nextSolutionManualOrder(items), null)
  items[0].snapshot_json[SOLUTION_MANUAL_ORDER] = 0
  for (const id of [9, 3]) {
    items.push(row(id, display, { [SOLUTION_MANUAL_ORDER]: nextSolutionManualOrder(items) }))
  }
  assert.deepEqual(ids(sortSolutionItems(items)), [1, 9, 3])
})
