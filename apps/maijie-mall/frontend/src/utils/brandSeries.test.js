import test from 'node:test'
import assert from 'node:assert/strict'
import { brandSeriesIdentity, groupBrandSeries, brandSeriesSelections, loadBrandSeriesListing } from './brandSeries.js'

const categories = [{ id: 1, name: '合作设备', children: [
  { id: 2, name: '音频类', children: [{ id: 3, name: '阶梯教室' }, { id: 4, name: '合班教室' }] },
  { id: 5, name: '录播类', children: [{ id: 6, name: '精品' }] },
] }]
const product = (id, extra = {}) => ({ id, product_archive_id: id + 1000, name: `设备${id}`, brand: 'ITC', model: '相同型号',
  category_id: 3, category_name: '阶梯教室', category_path: ['合作设备', '音频类', '阶梯教室'],
  guide_price: 200, display_price: 100, bom_price: 30, ...extra })
function mockApi(rows) {
  const calls = []
  return { calls, async get(path, { params }) {
    calls.push({ ...params }); assert.equal(path, '/products')
    const filtered = rows.filter(row => (!params.category_id || [1, 2, row.category_id].includes(Number(params.category_id)))
      && (!params.keyword || `${row.name} ${row.model} ${row.brand}`.toLowerCase().includes(params.keyword.toLowerCase())))
    const start = (params.page - 1) * params.page_size
    return { data: { items: filtered.slice(start, start + params.page_size), total: filtered.length } }
  } }
}
test('brand and scene grouping retains distinct IDs and original prices', () => {
  const rows = [product(1), product(2, { display_price: null }), product(3, { category_id: 4 }), product(4, { brand: '远丰' }),
    product(5, { category_path: ['显示类产品', '音频类产品'] })]
  const result = groupBrandSeries(rows)
  assert.equal(result.length, 4)
  assert.equal(result[0].name, 'itc系列')
  assert.deepEqual(result[0].series_products.map(p => p.id), [1, 2])
  assert.equal(result[0].display_price, 100)
  assert.equal(result[0].product_archive_id, null)
  assert.equal(rows[1].bom_price, 30)
  assert.equal(brandSeriesIdentity(rows[4]), '')
  assert.deepEqual(brandSeriesSelections(result[0], [2]).map(row => [row.product.id, row.quantity, row.unitPrice]), [[2, 1, 200]])
  assert.equal(brandSeriesSelections(result[0], [2])[0].snapshot.brand_series.key, result[0].id)
  assert.deepEqual(brandSeriesSelections(result[0], []), [])
})
test('complete result is grouped before local pagination and price sorting', async () => {
  const api = mockApi(Array.from({ length: 205 }, (_, i) => product(i + 1)))
  const result = await loadBrandSeriesListing(api, { category_id: 2, page: 1, page_size: 24 }, { enabled: true, categories })
  assert.equal(api.calls.length, 3)
  assert.equal(result.data.total, 1)
  assert.equal(result.data.items[0].series_products.length, 205)
})
test('member keyword and series name both expose complete series', async () => {
  for (const keyword of ['设备1', 'itc系列']) {
    const api = mockApi([product(1), product(2), product(3, { brand: '远丰' })])
    const result = await loadBrandSeriesListing(api, { category_id: 3, keyword, page: 1, page_size: 24 }, { enabled: true, categories })
    assert.equal(result.data.total, 1)
    assert.deepEqual(result.data.items[0].series_products.map(p => p.id), [1, 2])
  }
})
test('mobile, unrelated category and special cards retain original request', async () => {
  for (const [enabled, extra] of [[false, {}], [true, { category_id: 99 }], [true, { discount: '1' }], [true, { commodity_only: '1' }]]) {
    const api = mockApi([product(1)])
    const params = { page: 1, page_size: 24, ...extra }
    await loadBrandSeriesListing(api, params, { enabled, categories })
    assert.deepEqual(api.calls, [params])
  }
})
test('stale requests stop and incomplete pages fail visibly', async () => {
  const api = mockApi([product(1)])
  const stale = await loadBrandSeriesListing(api, { page: 1 }, { enabled: true, categories, isCurrent: () => false })
  assert.equal(stale.data.total, 0)
  assert.equal(api.calls.length, 0)
  await assert.rejects(loadBrandSeriesListing({ get: async () => ({ data: { total: 2, items: [] } }) }, {}, { enabled: true, categories }), /完整加载/)
})
