import assert from 'node:assert/strict'
import test from 'node:test'

import {
  buildMallProductFeedbackContext,
  buildMallProductRequirementTitleContext,
  indexMallProductFeedbackOpenCounts,
  isMallRequirementImageAttachment,
  isMallProductFeedbackFinished,
  mallProductFeedbackBucket,
  mallProductFeedbackDateCode,
  mallProductFeedbackSourceId,
  mallProductFeedbackSourceIds,
  mallProductFeedbackTitleIdentity,
  MALL_PRODUCT_REQUIREMENT_REJECTED_STAGE,
  mallProductRequirementDefaultArchiveId,
  mallProductRequirementDisplayTitle,
  mallProductRequirementImageUrl,
  mallProductRequirementOptions,
  mallProductRequirementStage,
  mallProductRequirementTitle,
  mallProductRequirementTitlePrefix,
  mallProductRequirementScopes,
  mallProductRequirementStages,
  mallProductRequirementVisibleRecords,
  mallProductResubmissionPayload,
  nextMallProductFeedbackFallbackTitleIdentity,
} from './productFeedback.js'

test('image previews are scoped to a requirement and exclude non-image or active content', () => {
  const product = { id: 12, commodity: { id: '123' }, commodity_products: [{ product_archive_id: 456 }] }
  const image = { id: 23, name: '截图.png', contentType: 'image/png' }
  const url = mallProductRequirementImageUrl({ requirementId: 42 }, image, product)
  assert.equal(url, '/api/maijie-mall/product-requirements/42/attachments/23/image?sourceId=product-card%3Acommodity%3A123&productArchiveIds=456')
  assert.equal(isMallRequirementImageAttachment({ name: 'legacy.jpg', contentType: 'application/octet-stream' }), true)
  assert.equal(isMallRequirementImageAttachment({ name: 'payload.svg', contentType: 'image/svg+xml' }), false)
  assert.equal(mallProductRequirementImageUrl({ requirementId: 42 }, { id: 23, name: 'notes.pdf', contentType: 'application/pdf' }, product), '')
  assert.equal(mallProductRequirementImageUrl({ requirementId: 0 }, image, product), '')
})

test('resubmission sends only mutable text and retained attachment ids', () => {
  assert.deepEqual(mallProductResubmissionPayload({
    title: '原需求名称', productArchiveId: 123, description: '  新描述  ', expectedOutcome: ' 新结果 ',
  }, [{ id: 17 }, { id: 21 }]), {
    description: '新描述', expectedOutcome: '新结果', keepAttachmentIds: [17, 21],
  })
  assert.deepEqual(mallProductResubmissionPayload({}, []), {
    description: '', expectedOutcome: '', keepAttachmentIds: [],
  })
})

test('commodity cards use the product-archive commodity identity', () => {
  const product = {
    id: 7,
    product_archive_id: 70,
    name: '尊享款讲台',
    is_commodity: true,
    commodity: { id: 'commodity-12' },
  }

  assert.equal(mallProductFeedbackSourceId(product), 'product-card:commodity:commodity-12')
  assert.deepEqual(buildMallProductFeedbackContext(product), {
    sourceId: 'product-card:commodity:commodity-12',
    sourceTypeLabel: '关联商品',
    sourceLabel: '尊享款讲台',
    initialTitle: '关于「尊享款讲台」的问题',
    titleHint: '如需补充简述，请在编号后按“-问题简述”格式继续填写，例如：-桌面有划痕',
  })
})

test('archive, discount, custom and local product cards keep separate identities', () => {
  assert.equal(
    mallProductFeedbackSourceId({ id: 8, product_archive_id: 80 }),
    'product-card:archive-product:80',
  )
  assert.equal(
    mallProductFeedbackSourceId({ id: 9, is_discount: true }),
    'product-card:discount-product:9',
  )
  assert.equal(
    mallProductFeedbackSourceId({ id: 11, is_custom_product: true }),
    'product-card:custom-product:11',
  )
  assert.equal(
    mallProductFeedbackSourceId({ id: 10 }),
    'product-card:mall-product:10',
  )
})

test('prefilled feedback titles stay within the feedback title limit', () => {
  const context = buildMallProductFeedbackContext({ id: 11, name: '商'.repeat(240) })
  assert.equal(context.initialTitle.length, 200)
})

test('product feedback title adds the local date and a padded daily sequence', () => {
  assert.equal(mallProductFeedbackDateCode(new Date(2026, 8, 15, 9, 30)), '260915')
  assert.equal(mallProductFeedbackTitleIdentity({ dateCode: '260915', sequence: 1 }), '260915-01')
  assert.equal(mallProductFeedbackTitleIdentity({ dateCode: '20260915', sequence: 1 }), '')
  assert.equal(
    buildMallProductFeedbackContext(
      { id: 12, name: '电子演讲桌-003' },
      { dateCode: '260915', sequence: 1 },
    ).initialTitle,
    '关于「电子演讲桌-003」的问题-260915-01',
  )
})

test('proposal list previews the description while retaining the original date and suffix', () => {
  assert.equal(mallProductRequirementDisplayTitle({
    title: '关于「尊享款讲台-001」的问题-260918-01',
    description: '这个讲台的桌面边缘存在明显划痕',
  }), '这个讲台的桌面边缘存在明…-260918-01')
  assert.equal(mallProductRequirementDisplayTitle({
    title: '关于「尊享款讲台-001」的问题-260918-02-请检查',
    description: '颜色不对',
  }), '颜色不对-260918-02-请检查')
  assert.equal(mallProductRequirementDisplayTitle({
    title: '旧需求名称',
    description: '第一行\n第二行',
  }), '第一行 第二行')
  assert.equal(mallProductRequirementDisplayTitle({ title: '旧需求名称', description: '' }), '旧需求名称')
  assert.equal(mallProductRequirementDisplayTitle({}), '未命名提议')
})

test('new proposal names track description text and keep the date and sequence', () => {
  const identity = { dateCode: '260921', sequence: 2 }
  assert.equal(mallProductRequirementTitlePrefix('  第一行\n第二行 '), '第一行 第二行')
  assert.equal(mallProductRequirementTitle('  第一行\n第二行 ', identity), '第一行 第二行-260921-02')
  assert.equal(mallProductRequirementTitle('这个讲台的桌面边缘存在明显划痕', identity), '这个讲台的桌面边缘存在明…-260921-02')
  assert.equal(mallProductRequirementTitle('', identity), '')
  assert.equal(mallProductRequirementTitlePrefix('😀'.repeat(13)), `${'😀'.repeat(12)}…`)
})

test('fallback title numbering stays at 01 until the backend confirms a real requirement', () => {
  const date = new Date(2026, 8, 15, 9, 30)
  assert.deepEqual(nextMallProductFeedbackFallbackTitleIdentity('commodity:first', date), {
    dateCode: '260915',
    sequence: 1,
  })
  assert.deepEqual(nextMallProductFeedbackFallbackTitleIdentity('commodity:first', date), {
    dateCode: '260915',
    sequence: 1,
  })
  assert.deepEqual(nextMallProductFeedbackFallbackTitleIdentity('commodity:second', date), {
    dateCode: '260915',
    sequence: 1,
  })
})

test('requirement product choices use the concrete archive products under a commodity', () => {
  assert.deepEqual(mallProductRequirementOptions({
    is_commodity: true,
    commodity_products: [
      { product_archive_id: 101, short_name: '单屏讲台', model: 'A-1' },
      { product_archive_id: 102, name: '双屏讲台', sku: 'A-2' },
      { product_archive_id: 101, name: '重复产品' },
      { id: 99, name: '没有档案编号' },
    ],
  }), [
    { productArchiveId: 101, name: '单屏讲台', model: 'A-1', imageUrl: '' },
    { productArchiveId: 102, name: '双屏讲台', model: 'A-2', imageUrl: '' },
  ])
})

test('requirement title follows the selected concrete product under a commodity', () => {
  const commodity = {
    name: '单板书写板',
    commodity: { id: 'board-series' },
    commodity_products: [
      { product_archive_id: 101, short_name: '86寸互联绿板', model: 'IWB-C86G' },
      { product_archive_id: 102, short_name: '92寸常规绿板', model: 'WB-C92G' },
    ],
  }
  assert.equal(
    buildMallProductRequirementTitleContext(
      commodity,
      102,
      { dateCode: '260918', sequence: 1 },
    ).initialTitle,
    '关于「92寸常规绿板」的问题-260918-01',
  )
})

test('requirement product choice defaults to the representative product without reordering choices', () => {
  const commodity = {
    product_archive_id: 102,
    commodity: { id: 'board-series', representativeProductId: 102 },
    commodity_products: [
      {
        product_archive_id: 101,
        short_name: '86寸互联绿板',
        commodity: { isRepresentative: false, representativeProductId: 102 },
      },
      {
        product_archive_id: 102,
        short_name: '92寸常规绿板',
        commodity: { isRepresentative: true, representativeProductId: 102 },
      },
    ],
  }

  assert.equal(mallProductRequirementDefaultArchiveId(commodity), 102)
  assert.deepEqual(
    mallProductRequirementOptions(commodity).map(item => item.productArchiveId),
    [101, 102],
  )
})

test('requirement product choice falls back to the first valid product when no representative is configured', () => {
  assert.equal(mallProductRequirementDefaultArchiveId({
    commodity_products: [
      { product_archive_id: 201, name: '产品一' },
      { product_archive_id: 202, name: '产品二' },
    ],
  }), 201)
})

test('requirement scopes retain the card identity and concrete product ids', () => {
  assert.deepEqual(mallProductRequirementScopes([
    {
      commodity: { id: 'commodity-1' },
      commodity_products: [
        { product_archive_id: 130, name: '乐享款讲台-006' },
        { product_archive_id: 131, name: '乐享款讲台-007' },
      ],
    },
  ]), [{
    sourceId: 'product-card:commodity:commodity-1',
    productArchiveIds: [130, 131],
  }])
})

test('rejected proposals are visible only in my proposals and do not count as open', () => {
  const records = [{ stage: '待审核' }, { stage: '已驳回', rejectionReason: '请补充细节' }]
  assert.equal(MALL_PRODUCT_REQUIREMENT_REJECTED_STAGE, '已驳回')
  assert.equal(mallProductRequirementStages('mine').at(-1), '已驳回')
  assert.ok(!mallProductRequirementStages('all').includes('已驳回'))
  assert.deepEqual(mallProductRequirementVisibleRecords(records, 'mine'), records)
  assert.deepEqual(mallProductRequirementVisibleRecords(records, 'all'), [records[0]])
  assert.equal(isMallProductFeedbackFinished(records[1]), true)
})

test('dated product feedback titles reserve room for optional user text', () => {
  const context = buildMallProductFeedbackContext(
    { id: 13, name: '商'.repeat(240) },
    { dateCode: '260915', sequence: 12 },
  )
  assert.equal(context.initialTitle.length, 160)
})

test('visible product feedback sources are unique and keep their card order', () => {
  assert.deepEqual(mallProductFeedbackSourceIds([
    { id: 1, product_archive_id: 80 },
    { id: 2, product_archive_id: 81 },
    { id: 3, product_archive_id: 80 },
    {},
  ]), [
    'product-card:archive-product:80',
    'product-card:archive-product:81',
  ])
})

test('feedback summary indexing uses unfinished counts and normalizes invalid values', () => {
  assert.deepEqual(indexMallProductFeedbackOpenCounts([
    { sourceId: 'product-card:archive-product:80', stage: '待审核' },
    { sourceId: 'product-card:archive-product:80', stage: '开发中' },
    { sourceId: 'product-card:archive-product:80', stage: '已完成' },
    { source_id: 'product-card:archive-product:81', stage: '已归档' },
    { sourceId: 'product-card:archive-product:82', openCount: '4' },
  ]), {
    'product-card:archive-product:80': 2,
    'product-card:archive-product:81': 0,
    'product-card:archive-product:82': 4,
  })
})

test('feedback record completion follows the backend unfinished-count definition', () => {
  for (const stage of ['待审核', '未排期', '待讨论', '排期中', '开发中', '暂停']) {
    assert.equal(isMallProductFeedbackFinished({ stage }), false)
  }
  assert.equal(isMallProductFeedbackFinished({ stage: '已完成' }), true)
  assert.equal(isMallProductFeedbackFinished({ stage: '已归档' }), true)
})

test('feedback records are grouped by the actual workflow stage', () => {
  assert.equal(mallProductFeedbackBucket({ stage: '待审核' }), 'waiting')
  for (const stage of ['未排期', '待讨论', '排期中', '开发中', '暂停']) {
    assert.equal(mallProductFeedbackBucket({ stage }), 'processing')
  }
  assert.equal(mallProductFeedbackBucket({ stage: '已完成' }), 'completed')
  assert.equal(mallProductFeedbackBucket({ stage: '已归档' }), 'completed')
})

test('requirement stage tabs match product development order and hide legacy archive stage', () => {
  assert.deepEqual(mallProductRequirementStages('all'), [
    '待审核', '未排期', '排期中', '待讨论', '开发中', '暂停', '已完成',
  ])
  assert.deepEqual(mallProductRequirementStages('mine'), [
    '待审核', '未排期', '排期中', '待讨论', '开发中', '暂停', '已完成', '已驳回',
  ])
  assert.equal(mallProductRequirementStage('已归档'), '已完成')
  assert.deepEqual(indexMallProductFeedbackOpenCounts([
    { sourceId: 'product-card:archive-product:80', stage: '待讨论' },
    { sourceId: 'product-card:archive-product:80', stage: '暂停' },
    { sourceId: 'product-card:archive-product:80', stage: '已完成' },
  ]), { 'product-card:archive-product:80': 2 })
  assert.equal(mallProductFeedbackBucket({ stage: '待讨论' }), 'processing')
})


test('category proposal images retain their source without a product ID', () => {
  const url = mallProductRequirementImageUrl(
    { requirementId: 123, sourceId: 'product-category-proposals' },
    { id: 5, name: 'problem.png', contentType: 'image/png' }, {},
  )
  assert.ok(url.includes('sourceId=product-category-proposals'))
  assert.ok(url.includes('productArchiveIds='))
})
