import test from 'node:test'
import assert from 'node:assert/strict'

import {
  hasCategoryIntroductionVideo,
  hasProductIntroductionSwitch,
} from './introductionMediaVisibility.js'

test('category video entries follow the archive media', () => {
  const category = { name: '演讲台系列产品', introduction_video_url: '', introduction_files: [] }
  assert.equal(hasCategoryIntroductionVideo(category), false)

  category.introduction_video_url = '/api/product-archive/categories/7/media/video/'
  assert.equal(hasCategoryIntroductionVideo(category), true)

  category.introduction_video_url = ''
  category.introduction_files = [{ name: '介绍.pdf', url: '/api/product-archive/categories/7/media/files/1/' }]
  assert.equal(hasCategoryIntroductionVideo(category), false)
  category.introduction_videos = [{ title: '系列功能', body: '功能介绍', url: '/series-video.mp4' }]
  assert.equal(hasCategoryIntroductionVideo(category), true)
})

test('only the two designated categories keep preview video entries', () => {
  for (const name of ['讲台系列产品', '讲台显示器系列产品']) {
    assert.equal(hasCategoryIntroductionVideo({ name }), true)
  }
  assert.equal(hasCategoryIntroductionVideo({ name: '讲台附件系列产品' }), false)
})

test('product media switch belongs to the currently selected archive product', () => {
  assert.equal(hasProductIntroductionSwitch({ name: '普通讲台' }, {}, ''), false)
  assert.equal(hasProductIntroductionSwitch({ name: '普通讲台' }, {}, '/api/maijie-mall/product-archive-products/7/video'), true)
  assert.equal(hasProductIntroductionSwitch({ name: '尊享款讲台-001' }, { shortName: '尊享款讲台-002' }, ''), false)
  assert.equal(hasProductIntroductionSwitch({ name: '尊享款讲台-001' }, { shortName: '尊享款讲台-001' }, ''), true)
  assert.equal(hasProductIntroductionSwitch({ name: '尊享款讲台-001' }, {}, ''), true)
})
