import assert from 'node:assert/strict'
import test from 'node:test'

import {
  isPreviewableArchiveAsset,
  productArchiveAssetRequestPath,
} from './archiveAssetRequest.js'

const origin = 'https://oa.hzmaijie.com:4433'

test('recognizes only same-origin mall product archive assets', () => {
  assert.equal(
    productArchiveAssetRequestPath(
      '/api/maijie-mall/product-archive-products/47/asset?path=certificate_attachments%2Fmanual.pdf',
      origin,
    ),
    '/api/maijie-mall/product-archive-products/47/asset?path=certificate_attachments%2Fmanual.pdf',
  )
  assert.equal(
    productArchiveAssetRequestPath(
      `${origin}/api/maijie-mall/product-archive-products/47/asset?path=product_documents%2Fmanual.pdf`,
      origin,
    ),
    '/api/maijie-mall/product-archive-products/47/asset?path=product_documents%2Fmanual.pdf',
  )
  for (const value of [
    'https://example.com/api/maijie-mall/product-archive-products/47/asset?path=a.pdf',
    '/api/maijie-mall/product-archive-products/not-a-number/asset?path=a.pdf',
    '/api/maijie-mall/products/47',
    '//example.com/file.pdf',
  ]) {
    assert.equal(productArchiveAssetRequestPath(value, origin), '')
  }
})

test('detects browser-previewable archive files by response type or filename', () => {
  assert.equal(isPreviewableArchiveAsset('application/pdf', 'unknown'), true)
  assert.equal(isPreviewableArchiveAsset('application/octet-stream', 'certificate.PDF'), true)
  assert.equal(isPreviewableArchiveAsset('image/png', 'unknown'), true)
  assert.equal(isPreviewableArchiveAsset('application/octet-stream', 'manual.docx'), false)
})
