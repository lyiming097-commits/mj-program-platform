import assert from 'node:assert/strict';
import { test } from 'node:test';
import { expenseRangeDays, expenseRangeError } from './expenseDateRange.js';

test('expense dates count inclusive calendar days across months, leap years and DST', () => {
  for (const [start, end, days] of [
    ['2026-11-17', '2026-11-17', 1], ['2026-12-31', '2027-01-02', 3],
    ['2028-02-28', '2028-03-01', 3], ['2026-02-28', '2026-03-01', 2],
    ['2026-03-07', '2026-03-09', 3],
  ]) assert.equal(expenseRangeDays(start, end), days);
});

test('empty, invalid and reversed dates cannot produce a misleading count', () => {
  for (const [start, end] of [['', ''], ['2026-11-17', ''], ['2026-02-30', '2026-03-03'], ['2026-11-18', '2026-11-17']]) {
    assert.equal(expenseRangeDays(start, end), null);
    assert.ok(expenseRangeError(start, end, true));
  }
  assert.equal(expenseRangeError('2026-11-17', ''), '', 'incomplete drafts are allowed');
});
