// Generate clearly labelled, local sample videos. No archive/production data is written.
import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const directory = fileURLToPath(new URL('../public/series-demo/', import.meta.url))
await mkdir(directory, { recursive: true })
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
try {
  const page = await browser.newPage()
  const scenes = [
    { file: 'lectern-overview.webm', title: '讲台系列概览', caption: '外观与功能区域 · 示例动画' },
    { file: 'lectern-operation.webm', title: '教学使用流程', caption: '课前准备 → 教学操作 → 课后收纳' },
    { file: 'lectern-maintenance.webm', title: '维护与保养', caption: '清洁 · 检查 · 维护' },
  ]
  const recordings = await page.evaluate(async scenes => Promise.all(scenes.map(async (scene, index) => {
    const canvas = document.createElement('canvas')
    canvas.width = 960; canvas.height = 540
    const ctx = canvas.getContext('2d')
    const stream = canvas.captureStream(15)
    const recorder = new MediaRecorder(stream, { mimeType: 'video/webm;codecs=vp8', videoBitsPerSecond: 600000 })
    const chunks = []
    recorder.ondataavailable = event => chunks.push(event.data)
    const stopped = new Promise(resolve => { recorder.onstop = resolve })
    const started = performance.now()
    const draw = () => {
      const progress = Math.min(1, (performance.now() - started) / 8000)
      ctx.fillStyle = '#f1f5f9'; ctx.fillRect(0, 0, 960, 540)
      ctx.fillStyle = '#2563eb'; ctx.fillRect(48, 42, 72, 30)
      ctx.font = '16px sans-serif'; ctx.fillStyle = '#fff'; ctx.fillText('演示', 67, 63)
      ctx.fillStyle = '#0f172a'; ctx.font = '32px sans-serif'; ctx.fillText(scene.title, 48, 124)
      ctx.font = '18px sans-serif'; ctx.fillStyle = '#64748b'; ctx.fillText(scene.caption, 48, 160)
      // An illustrative lectern, intentionally independent of real product images.
      const offset = Math.sin(progress * Math.PI * 2) * (index === 0 ? 12 : 3)
      ctx.save(); ctx.translate(offset, 0)
      ctx.fillStyle = '#cbd5e1'; ctx.fillRect(357, 295, 256, 144)
      ctx.fillStyle = '#e2e8f0'; ctx.fillRect(333, 276, 304, 24)
      ctx.fillStyle = '#94a3b8'; ctx.fillRect(372, 311, 97, 111)
      ctx.fillStyle = '#f8fafc'; ctx.fillRect(488, 311, 109, 111)
      ctx.fillStyle = '#0f172a'; ctx.fillRect(386, 218, 156, 63)
      ctx.fillStyle = '#2563eb'; ctx.fillRect(393, 225, 142, 49)
      ctx.fillStyle = '#fff'; ctx.font = '16px sans-serif'; ctx.fillText(index === 1 ? '教学演示' : '迈杰讲台', 429, 255)
      ctx.strokeStyle = '#475569'; ctx.lineWidth = 5; ctx.beginPath(); ctx.moveTo(580, 276); ctx.lineTo(577, 222); ctx.lineTo(556, 205); ctx.stroke()
      ctx.fillStyle = '#475569'; ctx.fillRect(374, 439, 22, 8); ctx.fillRect(574, 439, 22, 8)
      const x = index === 1 ? 465 : index === 2 ? 598 : 344
      const y = index === 1 ? 247 : index === 2 ? 378 : 292
      ctx.strokeStyle = '#2563eb'; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(x, y, 18 + Math.sin(progress * Math.PI * 6) * 5, 0, Math.PI * 2); ctx.stroke()
      ctx.restore()
      ctx.fillStyle = '#64748b'; ctx.font = '14px sans-serif'; ctx.fillText('示例画面，不代表实际产品功能', 48, 484)
      ctx.fillStyle = '#cbd5e1'; ctx.fillRect(48, 510, 864, 3)
      ctx.fillStyle = '#2563eb'; ctx.fillRect(48, 510, 864 * progress, 3)
    }
    draw(); recorder.start()
    const timer = setInterval(draw, 1000 / 15)
    await new Promise(resolve => setTimeout(resolve, 8000))
    recorder.stop(); await stopped
    clearInterval(timer); stream.getTracks().forEach(track => track.stop())
    return await new Promise(resolve => {
      const reader = new FileReader()
      reader.onload = () => resolve({ file: scene.file, base64: String(reader.result).split(',')[1] })
      reader.readAsDataURL(new Blob(chunks, { type: 'video/webm' }))
    })
  })), scenes)
  for (const recording of recordings) await writeFile(join(directory, recording.file), Buffer.from(recording.base64, 'base64'))
  console.log(`Generated ${recordings.length} demonstration videos in ${directory}`)
} finally { await browser.close() }
