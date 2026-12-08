function videoUrl(value) {
  if (typeof value !== 'string') return ''
  const url = value.trim()
  if (!/^(?:https?:\/\/|\/(?!\/))/i.test(url)) return ''
  try {
    const parsed = new URL(url, 'https://mall.local')
    return ['http:', 'https:'].includes(parsed.protocol) && !parsed.username && !parsed.password ? url : ''
  } catch {
    return ''
  }
}

export function categoryIntroductionVideos(category) {
  if (Array.isArray(category?.introduction_videos) && category.introduction_videos.length) {
    return category.introduction_videos.flatMap((video, index) => {
      const url = videoUrl(video?.url)
      return url ? [{
        title: String(video.title || '').trim() || `介绍视频 ${index + 1}`,
        body: String(video.body || '').trim(),
        url,
      }] : []
    })
  }
  // Older mall records have only the single URL. The sync service clears that
  // URL too when the archive supplies an explicitly empty video list.
  const url = videoUrl(category?.introduction_video_url)
  if (url) return [{ title: '系列介绍视频', body: '', url }]
  return String(category?.name || '').trim() === '讲台系列产品'
    ? lecternDemoVideos.map(item => ({ ...item })) : []
}
const lecternDemoVideos = [
  {
    title: '演示｜讲台系列概览',
    body: '这是用于预览效果的示例内容。\n讲台外观、功能区域和适用场景的正式介绍可放在这里；右侧展示演示动画。',
    url: '/maijie-mall/series-demo/lectern-overview.webm',
  },
  {
    title: '演示｜教学使用流程',
    body: '示例正文：介绍课前准备、教学操作和课后收纳。\n可以点击任意标题点播，也可以等待当前视频结束，自动播放下一条。',
    url: '/maijie-mall/series-demo/lectern-operation.webm',
  },
  {
    title: '演示｜维护与保养',
    body: '示例正文：展示清洁、检查和维护说明。\n这三条是演示视频，不代表实际产品功能；上传真实资料后会优先展示真实内容。',
    url: '/maijie-mall/series-demo/lectern-maintenance.webm',
  },
]
