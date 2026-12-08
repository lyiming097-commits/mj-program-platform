import assert from 'node:assert/strict'
import test from 'node:test'
import { commodityDisplayPrice, productDisplayPrice } from './priceDisplay.js'

test('commodity cards ignore the old API zero aggregate and take the lowest positive member', () => {
  for (const aggregate of [0, null, 9000]) {
    assert.equal(commodityDisplayPrice({
      display_price: aggregate,
      guide_price: 0,
      commodity_products: [
        { display_price: '7500.00' },
        { display_price: 0 },
        { display_price: 8200 },
        { display_price: null },
        { display_price: -1 },
      ],
    }), 7500)
  }
})

test('commodity minimum uses the effective member tier rather than guide prices', () => {
  assert.equal(commodityDisplayPrice({
    display_price: 0,
    commodity_products: [
      { display_price: 2800, guide_price: 7500 },
      { display_price: 3100, guide_price: 6800 },
      { display_price: 0, guide_price: 1000 },
    ],
  }), 2800)
})

test('unpriced tiers and all-zero commodities stay unpriced despite stale aggregate or guide prices', () => {
  assert.equal(commodityDisplayPrice({
    display_price: 7500,
    commodity_products: [
      { display_price: 0, guide_price: 7500 },
      { display_price: null, guide_price: 8200 },
      { display_price: undefined, guide_price: 9000 },
    ],
  }), null)
})

test('legacy members without display_price use their positive guide price', () => {
  assert.equal(commodityDisplayPrice({
    guide_price: 0,
    commodity_products: [{ guide_price: 0 }, { guide_price: 7500 }, { guide_price: 8200 }],
  }), 7500)
})

test('standalone cards and concrete product selections keep their own price', () => {
  assert.equal(commodityDisplayPrice({ display_price: 420 }), 420)
  assert.equal(commodityDisplayPrice({ guide_price: 420, commodity_products: [] }), 420)
  const concrete = { display_price: 8200, commodity_products: [{ display_price: 7500 }] }
  assert.equal(productDisplayPrice(concrete), 8200)
  assert.equal(productDisplayPrice({ ...concrete, display_price: 0 }), null)
  assert.equal(productDisplayPrice({ ...concrete, display_price: null, guide_price: 8200 }), null)
  assert.equal(commodityDisplayPrice(null), null)
})
