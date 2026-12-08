import test from 'node:test'
import assert from 'node:assert/strict'
import { applyA1PriceUpdates } from './solutionA1Access.js'

test('server price updates retain quantity edits and distinguish missing from zero', () => {
  const sent = [{ id: 1, product_id: 2, quantity: 1, a1_unit_price: 99, cost_price: 99 }]
  const current = structuredClone(sent); current[0].quantity = 3
  applyA1PriceUpdates(current, sent, [{ id: 1, a1_unit_price: 0, cost_price: null }])
  assert.equal(current[0].quantity, 3)
  assert.equal(current[0].a1_unit_price, 0)
  assert.equal(current[0].cost_price, null)
})

test('late autosave response cannot overwrite a replaced or subsequently repriced product', () => {
  const sent = [{ id: 1, product_id: 2, a1_unit_price: 99, cost_price: 99 }]
  for (const mutation of [{ product_id: 3 }, { a1_unit_price: 100 }, { snapshot_json: { temp_product_id: 9 } }]) {
    const current = [{ ...sent[0], ...mutation }]
    const before = structuredClone(current)
    applyA1PriceUpdates(current, sent, [{ id: 1, a1_unit_price: 0, cost_price: null }])
    assert.deepEqual(current, before)
  }
})
