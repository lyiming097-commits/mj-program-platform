import assert from 'node:assert/strict';
import test from 'node:test';
import { weeklyReportState, reportWeekOptions, nextWeeklySyncAt, weeklyAttachmentTypeAllowed } from './weekly-report-state.js';
const received = Date.parse('2026-11-27T09:29:59Z');
const summary = { required: true, serverNow: '2026-11-27T17:29:59+08:00', receivedAt: received, deadline: '2026-11-27T17:30:00+08:00', nextWeekAt: '2026-11-30T00:00:00+08:00' };
test('deadline changes at exactly Friday 17:30 using the server clock', () => {
  assert.equal(weeklyReportState(summary, received).status, 'pending');
  assert.equal(weeklyReportState(summary, received + 1000).status, 'overdue');
  assert.equal(weeklyReportState({ ...summary, required: false }, received + 2000).status, 'not_required');
});
test('submitted reports clear reminders and a new week waits for fresh server state', () => {
  assert.equal(weeklyReportState({ ...summary, submittedAt: '2026-11-27T17:31:00+08:00', late: true }, received + 120000).label, '已补交');
  assert.equal(weeklyReportState(summary, Date.parse(summary.nextWeekAt)).status, 'unknown');
  assert.equal(weeklyReportState(null).status, 'unknown');
});
test('week selection is descending, crosses years, and excludes future and pre-activation weeks', () => {
  const values = reportWeekOptions('2026-12-21', '2027-01-04').map(option => option.value);
  assert.deepEqual(values, ['2027-01-04', '2026-12-28', '2026-12-21']);
  assert.deepEqual(reportWeekOptions('', ''), []);
});
test('refresh runs at cutoff and week rollover even when the computer clock differs', () => {
  const shifted = { ...summary, receivedAt: 10000 };
  assert.equal(nextWeeklySyncAt(shifted, 10000), 11000);
  const rollover = { ...shifted, serverNow: '2026-11-29T23:59:59+08:00' };
  assert.equal(nextWeeklySyncAt(rollover, 10000), 11000);
  assert.equal(nextWeeklySyncAt(null, 10000), 70000);
});
test('weekly attachment type validation agrees with the upload input', () => {
  assert.equal(weeklyAttachmentTypeAllowed({ name: '周报.DOCX' }), true);
  assert.equal(weeklyAttachmentTypeAllowed({ name: '伪装.pdf.exe' }), false);
});
