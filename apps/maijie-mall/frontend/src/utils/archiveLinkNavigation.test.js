import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import { archiveLinkNavigation } from './archiveLinkNavigation.js'

const origin = 'https://oa.hzmaijie.com'

test('desktop product documents and manuals show only a name and open link', () => {
  const page = readFileSync(new URL('../pages/ProductDetail.vue', import.meta.url), 'utf8')
  assert.equal((page.match(/class="mall-archive-link-desktop"/g) || []).length, 2)
  assert.equal((page.match(/v-if="field\.assetRequestPath" type="button"/g) || []).length, 4)
  assert.equal((page.match(/v-else-if="field\.navigation" :href="field\.navigation\.href"/g) || []).length, 2)
  assert.equal((page.match(/class="mall-archive-link-mobile"/g) || []).length, 2)
  assert.equal((page.match(/\.map\(archiveDocumentField\)/g) || []).length, 2)
  assert.equal((page.match(/@click="copyArchiveUrl\(field\.url\)"/g) || []).length, 2)
})

test('DingTalk portal keeps Feishu direct and opens AliDocs through a new workbench page', () => {
  const options = { origin, platform: 'notInDingTalk', portalEmbedded: true, portalDingTalk: true }
  const feishu = 'https://tenant.feishu.cn/wiki/manual?x=1&y=2'
  const alidoc = 'https://alidocs.dingtalk.com/i/nodes/Mk5evdR04jBV596qanB3VQL3x2OlParn?utm_scene=team_space'
  const feishuNavigation = archiveLinkNavigation(feishu, options)
  const alidocNavigation = archiveLinkNavigation(alidoc, options)
  const feishuLink = new URL(feishuNavigation.href)
  const alidocLink = new URL(alidocNavigation.href)
  for (const link of [feishuLink, alidocLink]) {
    assert.equal(`${link.origin}${link.pathname}`, 'https://applink.dingtalk.com/page/link')
    assert.equal(link.searchParams.get('targetDesktop'), 'workbench')
  }
  assert.equal(feishuLink.searchParams.get('url'), feishu)
  const bridge = new URL(alidocLink.searchParams.get('url'))
  assert.equal(`${bridge.origin}${bridge.pathname}`, `${origin}/maijie-mall/open-alidoc.html`)
  assert.equal(decodeURIComponent(bridge.hash.slice(1)), alidoc)
  assert.equal(feishuNavigation.target, '_top')
  assert.equal(alidocNavigation.target, '_top')
  assert.equal(alidocNavigation.rel, undefined)
})

test('standalone desktop DingTalk and ordinary browsers use their respective navigation', () => {
  const url = 'https://example.com/product.pdf'
  const desktop = archiveLinkNavigation(url, { origin, userAgent: 'DingTalk Windows' })
  assert.equal(new URL(desktop.href).searchParams.get('url'), url)
  assert.equal(desktop.target, undefined)
  assert.deepEqual(archiveLinkNavigation(url, { origin }), {
    href: url, target: '_blank', rel: 'noopener noreferrer',
  })
  assert.deepEqual(archiveLinkNavigation(url, { origin, userAgent: 'iPhone DingTalk', portalEmbedded: true, portalDingTalk: true }), {
    href: url, target: '_blank', rel: 'noopener noreferrer',
  })
  const alidoc = 'https://alidocs.dingtalk.com/i/nodes/manual'
  assert.deepEqual(archiveLinkNavigation(alidoc, { origin }), {
    href: alidoc, target: '_blank', rel: 'noopener noreferrer',
  })
  assert.deepEqual(archiveLinkNavigation(alidoc, { origin, userAgent: 'iPhone DingTalk', portalDingTalk: true }), {
    href: alidoc, target: '_blank', rel: 'noopener noreferrer',
  })
})

test('AliDocs bridge redirects only valid document host over HTTPS', () => {
  const html = readFileSync(new URL('../../public/open-alidoc.html', import.meta.url), 'utf8')
  assert.match(html, /<script defer src="\/maijie-mall\/open-alidoc\.js"><\/script>/)
  assert.doesNotMatch(html, /<script\s*>/)
  const script = readFileSync(new URL('../../public/open-alidoc.js', import.meta.url), 'utf8')
  const run = (hash) => {
    const redirects = []
    const status = { textContent: '' }
    const retry = { hidden: true, href: '' }
    const timers = []
    runInNewContext(script, {
      URL, decodeURIComponent,
      location: { hash, replace: (url) => redirects.push(url) },
      document: { getElementById: (id) => id === 'status' ? status : retry },
      setTimeout: (callback) => timers.push(callback),
    })
    return { redirects, status, retry, timers }
  }
  const doc = 'https://alidocs.dingtalk.com/i/nodes/manual?utm_scene=team_space'
  const valid = run(`#${encodeURIComponent(doc)}`)
  assert.deepEqual(valid.redirects, [doc])
  assert.equal(valid.retry.href, doc)
  valid.timers[0]()
  assert.match(valid.status.textContent, /未能自动打开/)
  assert.equal(valid.retry.hidden, false)
  for (const invalid of ['https://evil.example/doc', 'https://alidocs.dingtalk.com.evil.example/doc', 'http://alidocs.dingtalk.com/doc', 'https://user@alidocs.dingtalk.com/doc', 'javascript:alert(1)']) {
    const result = run(`#${encodeURIComponent(invalid)}`)
    assert.deepEqual(result.redirects, [])
    assert.match(result.status.textContent, /链接无效/)
    assert.equal(result.retry.hidden, true)
  }
})

test('unsafe URLs cannot become clickable links', () => {
  for (const url of ['javascript:alert(1)', '//evil.example/link', 'http://evil.example/link', 'https://user:pass@example.com/doc', '']) {
    assert.equal(archiveLinkNavigation(url, { origin, portalDingTalk: true }), null)
  }
  assert.equal(new URL(archiveLinkNavigation('/docs/manual.pdf', { origin, platform: 'pc' }).href).searchParams.get('url'), `${origin}/docs/manual.pdf`)
})
