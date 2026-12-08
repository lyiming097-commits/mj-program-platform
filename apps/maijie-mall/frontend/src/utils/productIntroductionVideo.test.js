import assert from 'node:assert/strict'
import test from 'node:test'

import { productIntroductionVideoUrl } from './productIntroductionVideo.js'

test('video comes only from the selected archive product detail', () => {
  assert.equal(productIntroductionVideoUrl({ introductionVideoUrl: ' /api/maijie-mall/product-archive-products/12/video ' }), '/api/maijie-mall/product-archive-products/12/video')
  assert.equal(productIntroductionVideoUrl({ introductionVideoUrl: 'https://media.example.test/intro.mp4' }), 'https://media.example.test/intro.mp4')
  assert.equal(productIntroductionVideoUrl({ documentUrls: { video: 'https://example.test/other' } }), '')
  assert.equal(productIntroductionVideoUrl({ introductionVideoUrl: '' }), '')
  assert.equal(productIntroductionVideoUrl(null), '')
})

test('non-video and unsafe URL schemes cannot become a video source', () => {
  assert.equal(productIntroductionVideoUrl({ introductionVideoUrl: 'javascript:alert(1)' }), '')
  assert.equal(productIntroductionVideoUrl({ introductionVideoUrl: '//example.test/intro.mp4' }), '')
  assert.equal(productIntroductionVideoUrl({ introductionVideoUrl: { url: '/intro.mp4' } }), '')
})
