import assert from 'node:assert/strict'
import test from 'node:test'
import {
  mallSeriesProposalIdentity,
  mallSeriesProposalLabel,
  mallSeriesProposalParentLabel,
  mallSeriesProposalRecords,
  mallSeriesProposalScope,
} from './productSeriesFeedback.js'

const path = ['自制设备', '智能讲台系列产品', '讲台系列产品', '移动式'].map(name => ({ name, is_source: true }))

test('each selected category owns its scope, name and ancestor path', () => {
  const scopes = path.map((_, index) => mallSeriesProposalScope(path.slice(0, index + 1)))
  assert.deepEqual(scopes.map(scope => scope.productScopeLevel), ['productDomain', 'categoryA', 'categoryB', 'levelFour'])
  assert.deepEqual(scopes.map(mallSeriesProposalLabel), path.map(node => node.name))
  assert.deepEqual(scopes.map(mallSeriesProposalParentLabel), [
    '', '自制设备', '自制设备 / 智能讲台系列产品', '自制设备 / 智能讲台系列产品 / 讲台系列产品',
  ])
  assert.equal(new Set(scopes.map(mallSeriesProposalIdentity)).size, 4)
  assert.equal(Object.hasOwn(scopes[0], 'categoryA'), false)
  assert.equal(Object.hasOwn(scopes[1], 'categoryB'), false)
})

test('category statistics exclude parents, descendants, same names on other paths and concrete products', () => {
  const scopes = path.map((_, index) => mallSeriesProposalScope(path.slice(0, index + 1)))
  const records = scopes.map((scope, index) => ({
    requirementId: index + 1, productScopeLevel: scope.productScopeLevel,
    product: { ...scope }, productArchiveId: null,
  }))
  for (const [index, scope] of scopes.entries()) {
    const otherDomain = { ...records[index], requirementId: 50, product: { ...records[index].product, productDomain: '合作设备' } }
    const concreteProduct = { ...records[index], requirementId: 51, productArchiveId: 1001 }
    assert.deepEqual(mallSeriesProposalRecords([...records, otherDomain, concreteProduct], scope), [records[index]])
  }
  const sibling = { ...records[2], requirementId: 52, product: { ...records[2].product, categoryA: '另一个系列分组' } }
  assert.deepEqual(mallSeriesProposalRecords([records[2], sibling], scopes[2]), [records[2]])
})

test('an invalid or local category never silently targets its parent', () => {
  for (const value of [null, [], [...path, { name: '第五级' }], [{ name: '  ' }], [...path.slice(0, 3), { name: '本地分类', is_source: false }]]) {
    assert.equal(mallSeriesProposalScope(value), null)
  }
  assert.equal(mallSeriesProposalParentLabel(null), '')
  assert.equal(mallSeriesProposalScope([{ name: ' 自制设备 ' }]).productDomain, '自制设备')
})
