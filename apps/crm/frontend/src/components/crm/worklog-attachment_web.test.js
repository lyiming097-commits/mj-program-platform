import assert from 'node:assert/strict';
import test from 'node:test';
import { formatWorkLogAttachmentName, isWorkLogImage } from './worklog-attachment_web.js';

test('work log attachments recognize image types without accepting ordinary documents', () => {
  assert.equal(isWorkLogImage({ name: 'capture', type: 'image/png' }), true);
  assert.equal(isWorkLogImage({ name: 'capture.jpg', type: 'application/octet-stream' }), true);
  assert.equal(isWorkLogImage({ name: 'brief.pdf', type: 'application/pdf' }), false);
  assert.equal(isWorkLogImage({ name: 'brief.png', type: 'application/pdf' }), false);
});

test('long attachment names keep the beginning, ending, and full extension', () => {
  const formatted = formatWorkLogAttachmentName('2026年度浙江省智慧教育项目现场照片说明附件.png', 24);
  assert.match(formatted, /^2026年度/);
  assert.match(formatted, /照片说明附件\.png$/);
  assert.match(formatted, /\.\.\./);
});
