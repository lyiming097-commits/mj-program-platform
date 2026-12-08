import assert from 'node:assert/strict'
import test from 'node:test'
import { normalizeWordAttachments, replaceWordAttachmentsForType, wordAttachmentsForType } from './solutionWordAttachments.js'
import { templateClassroom } from './classroomTemplate.js'

const application = { id: 'a'.repeat(32), name: '申报.docx', size: 10, content_type: '', document_type: 'application' }
const construction = { id: 'b'.repeat(32), name: '建设.docx', size: 20, content_type: '', document_type: 'construction' }

test('legacy files belong to the application entry; the two document lists remain separate', () => {
  const legacy = { ...application }
  delete legacy.document_type
  assert.deepEqual(normalizeWordAttachments([legacy, construction]), [application, construction])
  assert.deepEqual(wordAttachmentsForType([legacy, construction], 'application'), [application])
  assert.deepEqual(wordAttachmentsForType([legacy, construction], 'construction'), [construction])
})

test('updating or removing one document list preserves the other and the original source', () => {
  const source = [application, construction]
  assert.deepEqual(replaceWordAttachmentsForType(source, 'application', []), [construction])
  assert.deepEqual(replaceWordAttachmentsForType(source, 'construction', []), [application])
  const another = { ...construction, id: 'c'.repeat(32) }
  assert.deepEqual(replaceWordAttachmentsForType(source, 'construction', [construction, another]), [application, construction, another])
  assert.deepEqual(source, [application, construction])
})

test('copying a template classroom retains both document types without sharing lists', () => {
  const payload = { items: [], extraClassrooms: [{ name: '教室一' }], roomWordAttachments: { 教室一: [application, construction] } }
  const room = templateClassroom(payload)
  assert.deepEqual(room.wordAttachments, [application, construction])
  room.wordAttachments[1].document_type = 'application'
  room.wordAttachments.pop()
  assert.equal(payload.roomWordAttachments.教室一[1].document_type, 'construction')
  assert.equal(payload.roomWordAttachments.教室一.length, 2)
})
