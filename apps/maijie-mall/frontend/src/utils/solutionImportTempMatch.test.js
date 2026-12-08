import assert from 'node:assert/strict'
import test from 'node:test'

import {
  importedSalespersonQuote,
  matchedTemporaryImportMetadata,
  resolveTemporaryMatchPrices,
} from './solutionImportTempMatch.js'

function importedRow(actual, providedFields = ['actual']) {
  return {
    actual_factory_unit_price: actual,
    snapshot_json: {
      import_source: 'excel',
      import_unmatched: true,
      import_match_status: 'unmatched',
      _excel_import: {
        matched: false,
        source_sheet: '产品清单',
        source_row: 3,
        provided_fields: providedFields,
        catalogue_price_source: 'excel',
      },
    },
  }
}

test('temporary matching keeps the product-sales quote and leaves missing A1 empty', () => {
  const row = importedRow(4545)
  const prices = resolveTemporaryMatchPrices(row, { id: 50, guide_price: 4545, cost_price: null })

  assert.deepEqual(prices, {
    guidePrice: 4545,
    a1Price: null,
    costPrice: null,
    dealerPrice: 4545,
    actualPrice: 4545,
    preservesImportedQuote: true,
  })
})

test('an explicitly imported zero quote remains an explicit quote', () => {
  const row = importedRow(0)
  assert.equal(importedSalespersonQuote(row), 0)
  assert.equal(resolveTemporaryMatchPrices(row, { guide_price: 1200 }).actualPrice, 0)
})

test('the imported quote also initializes a missing temporary-product recommendation', () => {
  const prices = resolveTemporaryMatchPrices(importedRow(4545), {})
  assert.equal(prices.guidePrice, 4545)
  assert.equal(prices.dealerPrice, 4545)
  assert.equal(prices.actualPrice, 4545)
  assert.equal(prices.a1Price, null)
})

test('a missing Excel quote stays empty when the temporary product has no price anchor', () => {
  const row = importedRow(null, [])
  assert.equal(importedSalespersonQuote(row), null)
  assert.deepEqual(resolveTemporaryMatchPrices(row, {}), {
    guidePrice: null,
    a1Price: null,
    costPrice: null,
    dealerPrice: null,
    actualPrice: null,
    preservesImportedQuote: false,
  })
})

test('matched temporary products retain import provenance without remaining unmatched', () => {
  const row = importedRow(4545)
  assert.deepEqual(matchedTemporaryImportMetadata(row, { id: 50 }, true), {
    import_source: 'excel',
    import_match_status: 'matched',
    import_unmatched: false,
    _excel_import: {
      matched: true,
      source_sheet: '产品清单',
      source_row: 3,
      provided_fields: ['actual'],
      catalogue_price_source: 'temp_product',
    },
    manual_match_resolution: {
      version: 1,
      temp_product_id: 50,
      retained_fields: ['actual'],
    },
  })
})
