import assert from 'node:assert/strict'
import test from 'node:test'

import { missingTempProductReviewFields } from './tempProductReview.js'


const completeProduct = {
  name: '尊享款讲台',
  full_name: '尊享款智能讲台',
  kingdee_code: '9.1.12.9001',
  model: 'MJ-JT-01',
  unit: '台',
  brand: '迈杰',
  lifecycle: '新产品',
  category_path: [{ name: '自制设备' }, { name: '智能讲台' }, { name: '讲台系列' }],
}


test('promotion requires Kingdee code while complete data passes', () => {
  assert.deepEqual(missingTempProductReviewFields(completeProduct), [])
  assert.deepEqual(
    missingTempProductReviewFields({ ...completeProduct, kingdee_code: '' }),
    ['金蝶代码'],
  )
})
