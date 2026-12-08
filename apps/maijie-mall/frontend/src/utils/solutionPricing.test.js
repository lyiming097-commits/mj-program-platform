import assert from 'node:assert/strict'
import test from 'node:test'

import { productOwnership } from './solutionPricing.js'


test('product ownership includes all own-brand keywords', () => {
  for (const brand of ['迈杰', '迈杰教育', '优学', '优学时代', '宝诺', '宝诺科技', '定制', '定制品牌']) {
    assert.equal(productOwnership({ snapshot_json: { brand } }), '自有')
  }
})

test('product ownership keeps unrelated and empty brands outsourced', () => {
  for (const brand of ['', '英特尔', '艾迪拜特']) {
    assert.equal(productOwnership({ snapshot_json: { brand } }), '外购')
  }
})
