import assert from 'node:assert/strict'
import test from 'node:test'
import { sharedTemplateDesignDocuments, sharedTemplateWordAttachments } from './templateAttachments.js'
import { templateClassroom } from './classroomTemplate.js'

const word = (id, document_type = 'application') => ({ id: id.repeat(32), name: '同名.docx', document_type })
const drawing = url => ({ name: '同名.png', url, size: 1 })

test('legacy company files merge in first-seen order, deduplicating by ID or type and URL', () => {
  const payload = {
    roomWordAttachments: { 甲: [word('a')], 乙: [word('a'), word('b', 'construction')] },
    roomDesignDocuments: { 甲: { rendering: [drawing('/a')], topology: [drawing('/a')] },
      乙: { rendering: [drawing('/a'), drawing('/b')] } },
  }
  const original = structuredClone(payload)
  assert.deepEqual(sharedTemplateWordAttachments(payload).map(file => file.id), ['a'.repeat(32), 'b'.repeat(32)])
  const images = sharedTemplateDesignDocuments(payload)
  assert.deepEqual(images.rendering.map(file => file.url), ['/a', '/b'])
  assert.deepEqual(images.topology.map(file => file.url), ['/a'])
  images.rendering[0].name = '修改'
  assert.deepEqual(payload, original)
})

test('explicitly empty shared fields override stale legacy classroom files', () => {
  const payload = { templateWordAttachments: [], templateDesignDocuments: {},
    roomWordAttachments: { 甲: [word('a')] }, roomDesignDocuments: { 甲: { rendering: [drawing('/a')] } } }
  assert.deepEqual(sharedTemplateWordAttachments(payload), [])
  assert.equal(Object.values(sharedTemplateDesignDocuments(payload)).flat().length, 0)
})

test('single classroom imports receive shared files independently of the old source room', () => {
  const payload = { items: [], extraClassrooms: [{ name: '新教室' }], templateWordAttachments: [word('a')],
    templateDesignDocuments: { rendering: [drawing('/shared')] }, roomWordAttachments: { 旧教室: [word('b')] } }
  const copied = templateClassroom(payload)
  assert.equal(copied.wordAttachments[0].id, 'a'.repeat(32))
  assert.equal(copied.designDocuments.rendering[0].url, '/shared')
  copied.wordAttachments.splice(0)
  copied.designDocuments.rendering.splice(0)
  assert.equal(payload.templateWordAttachments.length, 1)
  assert.equal(payload.templateDesignDocuments.rendering.length, 1)
})
