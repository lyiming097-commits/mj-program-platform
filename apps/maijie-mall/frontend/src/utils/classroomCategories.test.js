import assert from 'node:assert/strict'
import test from 'node:test'
import {
  cloneDefaultClassroomCategories, normalizeClassroomCategories, fallbackClassroomCategory,
  isUnassignedClassroomCategory,
} from './classroomCategories.js'

const equipment = cloneDefaultClassroomCategories().find(group => group.key === 'equipment')

test('treats equipment without a child category as unassigned', () => {
  assert.equal(isUnassignedClassroomCategory({
    snapshot_json: { name: '项目' },
  }, equipment), true)
})

test('does not duplicate equipment assigned to a configured child category', () => {
  assert.equal(isUnassignedClassroomCategory({
    snapshot_json: { name: '显示设备' },
  }, equipment), false)
})

test('surfaces stale child category assignments as unassigned', () => {
  assert.equal(isUnassignedClassroomCategory({
    snapshot_json: {
      classroom_category: {
        group_key: 'equipment',
        group_name: '设备',
        child_key: 'removed-category',
        child_name: '已删除分类',
      },
    },
  }, equipment), true)
})


test('legacy classroom configuration adopts the new skeleton without resurrecting retired categories', () => {
  const input = [{ key: 'equipment', name: '设备', children: [
    { key: 'computer', name: '电脑设备' }, { key: 'special-equipment', name: '专用设备（班牌、门禁等）' },
    { key: 'standardized-exam', name: '标考系统' }, { key: 'custom', name: '其他教学设备' },
  ] }, { key: 'custom-group', name: '项目自定义', children: [] }]
  const before = structuredClone(input)
  const groups = normalizeClassroomCategories(input)
  assert.deepEqual(groups.map(g => g.name), ['通用设备', '专用设备', '系统集成', '家具', '环境建设', '项目自定义'])
  assert.deepEqual(groups[0].children.map(c => c.name), ['显示设备', '集控设备', '扩声设备', '录播设备', '网络设备', '其他教学设备'])
  assert.deepEqual(groups[1].children.map(c => c.name), ['班牌设备', '门禁设备', '标考设备'])
  assert.deepEqual(normalizeClassroomCategories(groups), groups)
  assert.deepEqual(input, before)
})

test('saved legacy items map to the new categories without changing source snapshots', () => {
  for (const [name, child, expectedGroup, expectedChild] of [
    ['班牌', 'special-equipment', 'special-equipment', 'class-sign'],
    ['门禁', 'special-equipment', 'special-equipment', 'access-control'],
    ['标考终端', 'standardized-exam', 'special-equipment', 'standardized-exam'],
    ['专用设备', 'special-equipment', 'special-equipment', ''],
    ['电脑', 'computer', 'equipment', ''], ['讲台', 'console-control', 'equipment', 'console-control'],
  ]) {
    const item = { snapshot_json: { name, _solution_manual_order: 7,
      classroom_category: { group_key: 'equipment', group_name: '设备', child_key: child, child_name: '' } } }
    const before = structuredClone(item)
    const actual = fallbackClassroomCategory(item)
    assert.deepEqual([actual.group_key, actual.child_key], [expectedGroup, expectedChild])
    assert.deepEqual(item, before)
  }
})

test('new items infer network and specialist equipment and preserve explicit custom assignments', () => {
  for (const [name, expected] of [['交换机', 'network'], ['无线AP', 'network'], ['班牌显示屏', 'class-sign'], ['门禁控制器', 'access-control'], ['标考摄像机', 'standardized-exam']]) {
    assert.equal(fallbackClassroomCategory({ snapshot_json: { name } }).child_key, expected)
  }
  const custom = { group_key: 'custom', group_name: '其他', child_key: 'x', child_name: '自定义' }
  assert.deepEqual(fallbackClassroomCategory({ snapshot_json: { name: '班牌', classroom_category: custom } }), custom)
  assert.equal(fallbackClassroomCategory({ snapshot_json: { category_path: ['装修'] } }).group_name, '环境建设')
})
