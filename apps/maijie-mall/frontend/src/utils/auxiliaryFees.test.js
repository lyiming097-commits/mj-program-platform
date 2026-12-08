import assert from 'node:assert/strict'
import test from 'node:test'
import { auxiliaryFeeTotal, auxiliaryFeeValidationMessage, emptyAuxiliaryFees, normalizeAuxiliaryFees, toManualAuxiliaryFees, withAutomaticAuxiliaryAmounts } from './auxiliaryFees.js'

test('new fees start empty and sum standard/custom rows without automatic pricing', () => {
  assert.deepEqual(emptyAuxiliaryFees(), { mode: 'manual', items: [] })
  const value = { mode: 'manual', items: [
    { id: 'a', key: 'freight', amount: 0.1 },
    { id: 'b', key: 'other', name: '保险费', amount: 0.2 },
    { id: 'c', key: 'other', name: '保管费', amount: null },
    { id: 'd', key: 'installation', amount: 0 },
  ] }
  const products = [{ quantity: 100, snapshot_json: { weight_kg: 50, volume_m3: 20, installation_fee: 500 } }]
  const result = withAutomaticAuxiliaryAmounts(value, products)
  assert.equal(auxiliaryFeeTotal(result), 0.3)
  assert.equal(auxiliaryFeeTotal(result, 'customer'), 0)
  assert.deepEqual(result.items.map(row => row.name), ['运费', '保险费', '保管费', '安装费'])
  assert.equal(result.items[2].amount, null)
  assert.equal(withAutomaticAuxiliaryAmounts(result, [{ ...products[0], quantity: 200 }]).items[3].amount, 0)
  assert.equal(auxiliaryFeeTotal({ ...result, items: result.items.slice(1) }), 0.2)
})

test('scheme fees stay fixed for fractional, zero and empty product quantities', () => {
  const value = { mode: 'manual', items: [{ key: 'other', name: '其它费用', amount: 100 }] }
  for (const products of [[], [{ quantity: 0 }], [{ quantity: 0.5 }, { quantity: 2.5 }]]) {
    const before = structuredClone(products)
    assert.equal(auxiliaryFeeTotal(withAutomaticAuxiliaryAmounts(value, products)), 100)
    assert.deepEqual(products, before)
  }
})

test('legacy conversion freezes only existing scheme-borne amounts', () => {
  const items = [{ quantity: 2, snapshot_json: { volume_m3: 2, installation_fee: 10, debugging_fee: 20 } }]
  const value = {
    distanceKm: 10, freightUnitPrice: 2,
    items: [{ key: 'freight', responsibility: 'solution' }, { key: 'installation', responsibility: 'solution' }, { key: 'debugging', responsibility: 'customer' }],
  }
  const converted = toManualAuxiliaryFees(value, items)
  assert.equal(converted.mode, 'manual')
  assert.equal(auxiliaryFeeTotal(converted), 100)
  assert.deepEqual(converted.items.map(row => row.key), ['freight', 'installation'])
  assert.equal(auxiliaryFeeTotal(withAutomaticAuxiliaryAmounts(converted, [{ ...items[0], quantity: 99 }])), 100)
})

test('fee rows keep distinct identities and require a name for other', () => {
  const value = normalizeAuxiliaryFees({ mode: 'manual', items: [
    { id: 'x', key: 'other', name: '', amount: 10 },
    { id: 'x', key: 'freight', amount: 20 },
    { id: 'fee-3-1', key: 'freight', amount: 30 },
    { id: 'fee-3-1', key: 'freight', amount: 40 },
  ] })
  assert.equal(new Set(value.items.map(row => row.id)).size, 4)
  assert.match(auxiliaryFeeValidationMessage(value), /第 1 项/)
  assert.deepEqual(normalizeAuxiliaryFees(JSON.parse(JSON.stringify(value))), value)
})
