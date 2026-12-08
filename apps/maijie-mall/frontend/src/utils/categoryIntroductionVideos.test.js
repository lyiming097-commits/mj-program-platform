import test from 'node:test'
import assert from 'node:assert/strict'
import { categoryIntroductionVideos } from './categoryIntroductionVideos.js'

test('playlist preserves archive order and text while excluding unsafe URLs', () => {
  assert.deepEqual(categoryIntroductionVideos({ introduction_videos: [
    { title: ' 系列概览 ', body: '第一行\n第二行', url: '/videos/2.mp4' },
    { title: '不安全视频', url: 'javascript:alert(1)' },
    { title: '无地址' },
    { title: '产品操作', body: '<b>按原文显示</b>', url: 'https://example.test/videos/1.webm' },
    { title: '含凭据地址', url: 'https://user:password@example.test/video.mp4' },
  ] }), [
    { title: '系列概览', body: '第一行\n第二行', url: '/videos/2.mp4' },
    { title: '产品操作', body: '<b>按原文显示</b>', url: 'https://example.test/videos/1.webm' },
  ])
})

test('old categories work before their first playlist sync', () => {
  assert.deepEqual(categoryIntroductionVideos({ introduction_videos: [], introduction_video_url: '/legacy.mp4' }), [
    { title: '系列介绍视频', body: '', url: '/legacy.mp4' },
  ])
  assert.deepEqual(categoryIntroductionVideos(null), [])
  assert.deepEqual(categoryIntroductionVideos({ introduction_video_url: '//unsafe.test/video.mp4' }), [])
})

test('new playlist replaces the legacy URL and an invalid nonempty list stays empty', () => {
  assert.deepEqual(categoryIntroductionVideos({ introduction_video_url: '/legacy.mp4', introduction_videos: [
    { title: '新视频', url: '/new.mp4' },
  ] }), [{ title: '新视频', body: '', url: '/new.mp4' }])
  assert.deepEqual(categoryIntroductionVideos({ introduction_video_url: '/legacy.mp4', introduction_videos: [
    { url: 'javascript:alert(1)' },
  ] }), [])
})
