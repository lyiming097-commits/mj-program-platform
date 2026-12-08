import assert from 'node:assert/strict'
import test from 'node:test'
import { groupTemplateVariants, templateEquipmentChoices, templateForEquipmentChoice } from './templateVariants.js'

const versions = [
  { id: 1, name: '版本1', scope: 'company', category_id: 2, business_type: 'project', variant_group_id: 'a', main_equipment: '黑板\n讲台1\n摄像机\n音响1' },
  { id: 2, name: '版本2', scope: 'company', category_id: 2, business_type: 'project', variant_group_id: 'a', main_equipment: '黑板\n讲台2\n摄像机\n音响2' },
]

test('group rows retain actual versions and selection, with scope/category isolation', () => {
  const groups = groupTemplateVariants([...versions, { ...versions[0], id: 3, category_id: 5 }])
  assert.equal(groups.length, 2)
  assert.equal(groups[0].variants.length, 2)
  const selected = groupTemplateVariants(versions, { [groups[0].variant_key]: 2 })[0]
  assert.equal(selected.id, 2)
  assert.equal(selected.main_equipment, versions[1].main_equipment)
  assert.equal(groupTemplateVariants([versions[0]], { [groups[0].variant_key]: 2 })[0].id, 1)
})

test('only differing equipment becomes choices, all controls select real whole versions', () => {
  const rows = templateEquipmentChoices(versions)
  assert.deepEqual(rows.map(row => row.options.length), [1, 2, 1, 2])
  const id = templateForEquipmentChoice(rows[1], '讲台2', 1)
  assert.equal(id, 2)
  assert.equal(rows[3].values[id], '音响2')
  assert.equal(templateForEquipmentChoice(rows[1], '不存在', 1), null)
})

test('extra/missing equipment aligns after common anchors and supports blank option', () => {
  const rows = templateEquipmentChoices([
    { id: 1, main_equipment: '显示屏\n讲台\n摄像机' },
    { id: 2, main_equipment: '显示屏\n摄像机\n音响' },
  ])
  assert.deepEqual(rows.map(row => row.values[1]), ['显示屏', '讲台', '摄像机', ''])
  assert.deepEqual(rows.map(row => row.values[2]), ['显示屏', '', '摄像机', '音响'])
  assert.equal(rows[1].options[1].label, '不配置此设备')
})

test('identical or empty intros can still use the version selector', () => {
  assert.equal(templateEquipmentChoices([{ id: 1 }, { id: 2 }]).length, 0)
  const rows = templateEquipmentChoices([{ id: 1, main_equipment: '设备' }, { id: 2, main_equipment: '设备' }])
  assert.equal(rows[0].options.length, 1)
  assert.equal(templateForEquipmentChoice(rows[0], '设备', 2), 2)
})

test('group name stays fixed while selected actual version and its content change', () => {
  const named = versions.map(row => ({ ...row, variant_group_name: '合并后的单班教室' }))
  const first = groupTemplateVariants(named)[0]
  const selected = groupTemplateVariants(named, { [first.variant_key]: 2 })[0]
  assert.equal(first.variant_display_name, '合并后的单班教室')
  assert.equal(selected.variant_display_name, first.variant_display_name)
  assert.equal(selected.name, '版本2')
  assert.equal(selected.main_equipment, versions[1].main_equipment)
  assert.equal(groupTemplateVariants([named[0]])[0].variant_display_name, '版本1')
})
