import assert from 'node:assert/strict'
import test from 'node:test'

import {
  formatProductQuantity,
  normalizeProductQuantity,
  normalizeSolutionQuantity,
  PRODUCT_QUANTITY_MIN,
  SOLUTION_QUANTITY_MIN,
  SOLUTION_QUANTITY_STEP,
} from './productQuantity.js'

test('keeps decimal product quantities to three places', () => {
  assert.equal(normalizeProductQuantity(13.5), 13.5)
  assert.equal(normalizeProductQuantity('1.2344'), 1.234)
  assert.equal(normalizeProductQuantity('1.2346'), 1.235)
})

test('uses a positive fallback and minimum quantity', () => {
  assert.equal(normalizeProductQuantity('', 2.5), 2.5)
  assert.equal(normalizeProductQuantity(0), 1)
  assert.equal(normalizeProductQuantity(PRODUCT_QUANTITY_MIN), PRODUCT_QUANTITY_MIN)
})

test('solution quantities keep integers, decimals and zero', () => {
  assert.equal(normalizeSolutionQuantity(1), 1)
  assert.equal(normalizeSolutionQuantity('1.25'), 1.25)
  assert.equal(normalizeSolutionQuantity(0), 0)
  assert.equal(normalizeSolutionQuantity('0'), 0)
  assert.equal(normalizeSolutionQuantity('', 2), 2)
  assert.equal(normalizeSolutionQuantity(-1), 1)
  assert.equal(SOLUTION_QUANTITY_MIN, 0)
  assert.equal(SOLUTION_QUANTITY_STEP, 1)
})

test('formats quantities without discarding the third decimal place', () => {
  assert.equal(formatProductQuantity(13.5), '13.5')
  assert.equal(formatProductQuantity(1.234), '1.234')
})
