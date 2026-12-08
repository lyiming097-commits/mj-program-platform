import assert from 'node:assert/strict'
import test from 'node:test'
import { copyTemplateClassroomItems, templateClassroom, uniqueClassroomName } from './classroomTemplate.js'
import { normalizeClassroomDesignDocuments } from './classroomDesignDocuments.js'
import { normalizeWordAttachments } from './solutionWordAttachments.js'

test('extracts the only project classroom and its products even when empty', () => {
  const payload = {
    items: [{ classroom_type: '智慧教室', snapshot_json: { name: '讲台' } }],
    extraClassrooms: [{ name: '智慧教室' }],
    roomDiscounts: { 智慧教室: 0.9 },
    roomCategoryConfigs: { 智慧教室: [{ key: 'equipment', name: '设备' }] },
    roomDeletedFixedItems: { 智慧教室: ['wiring-accessories'] },
  }
  assert.deepEqual(templateClassroom(payload), {
    sourceName: '智慧教室', items: payload.items, discount: 0.9,
    categories: payload.roomCategoryConfigs.智慧教室,
    deletedFixedItems: ['wiring-accessories'],
    wordAttachments: [],
    designDocuments: normalizeClassroomDesignDocuments({}),
  })
  assert.equal(templateClassroom({ items: [], extraClassrooms: [{ name: '空教室' }] }).sourceName, '空教室')
  assert.throws(() => templateClassroom({ items: [] }), /仅包含一间教室/)
  assert.throws(() => templateClassroom({ items: [{ classroom_type: '一' }, { classroom_type: '二' }] }), /仅包含一间教室/)
})

test('keeps price, parameter and customization snapshots without reusing the template row identity', () => {
  const source = [{ id: 8, lineage_key: 'source-key', product_id: 2, quantity: 3,
    actual_factory_unit_price: 32, bid_unit_price: 64, bid_adjustment: 1,
    snapshot_json: { parameters: ['参数'], quote_customization: { content: '定制' } } }]
  const copies = copyTemplateClassroomItems(source, '智慧教室（2）', 10, () => 'pending-1')
  assert.equal(copies[0].id, 'pending-1')
  assert.equal(copies[0].lineage_key, undefined)
  assert.equal(copies[0].classroom_type, '智慧教室（2）')
  assert.equal(copies[0].actual_factory_unit_price, 32)
  assert.equal(copies[0].bid_unit_price, 64)
  assert.equal(copies[0].bid_adjustment, 1)
  copies[0].snapshot_json.quote_customization.content = '修改'
  assert.equal(source[0].snapshot_json.quote_customization.content, '定制')
})

test('copies classroom drawing references without sharing editable template data', () => {
  const payload = {
    items: [{ classroom_type: '智慧教室' }],
    roomDesignDocuments: { 智慧教室: { rendering: [{ name: '效果.png', url: '/drawing.png' }] } },
  }
  const room = templateClassroom(payload)
  assert.deepEqual(room.designDocuments, normalizeClassroomDesignDocuments(payload.roomDesignDocuments.智慧教室))
  room.designDocuments.rendering.splice(0, 1)
  assert.equal(payload.roomDesignDocuments.智慧教室.rendering.length, 1)
})

test('copies Word attachment references into an independent classroom list', () => {
  const payload = {
    items: [{ classroom_type: '智慧教室' }],
    roomWordAttachments: { 智慧教室: [{ id: 'a'.repeat(32), name: '方案.docx', size: 1024 }] },
  }
  const room = templateClassroom(payload)
  assert.deepEqual(room.wordAttachments, normalizeWordAttachments(payload.roomWordAttachments.智慧教室))
  room.wordAttachments[0].name = '副本名称.docx'
  room.wordAttachments.push({ id: 'b'.repeat(32) })
  assert.equal(payload.roomWordAttachments.智慧教室.length, 1)
  assert.equal(payload.roomWordAttachments.智慧教室[0].name, '方案.docx')
})

test('suggests an available classroom name without exceeding the name limit', () => {
  const original = '智慧教室'
  assert.equal(uniqueClassroomName(original, []), original)
  assert.equal(uniqueClassroomName(original, [original, '智慧教室（2）']), '智慧教室（3）')
  assert.equal(uniqueClassroomName('甲'.repeat(100), ['甲'.repeat(100)]).length, 100)
})
