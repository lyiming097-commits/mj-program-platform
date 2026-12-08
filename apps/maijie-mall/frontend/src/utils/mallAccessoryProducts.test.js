import assert from 'node:assert/strict'
import test from 'node:test'

import {
  isLecternAccessoryProduct,
  moveLecternAccessoryCategoryLast,
} from './mallAccessoryProducts.js'

test('moves the lectern accessory category to the end without changing other category order', () => {
  const tree = [{
    id: 1,
    name: '智能讲台系列产品',
    children: [
      { id: 11, name: '讲台系列产品', children: [] },
      { id: 12, name: '讲台附件系列产品', children: [] },
      { id: 13, name: '智慧中控系列产品', children: [] },
    ],
  }]

  const result = moveLecternAccessoryCategoryLast(tree)

  assert.deepEqual(result[0].children.map(item => item.name), [
    '讲台系列产品',
    '智慧中控系列产品',
    '讲台附件系列产品',
  ])
})

test('recognizes accessory commodities from category path or category name', () => {
  assert.equal(isLecternAccessoryProduct({
    category_path: ['自制设备', '智能讲台系列产品', '讲台附件系列产品'],
  }), true)
  assert.equal(isLecternAccessoryProduct({ category_name: '讲台附件系列产品' }), true)
  assert.equal(isLecternAccessoryProduct({
    category_path: ['自制设备', '智能讲台系列产品', '讲台系列产品'],
  }), false)
})
