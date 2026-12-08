import assert from 'node:assert/strict';
import test from 'node:test';
import { accessMemberIds, memberSummary } from './material-permission-members.js';

test('读取包含写入，名单按稳定人员 ID 去重，重叠名单不重复计数', () => {
  const item = { readers: ['a', 'a', 'b'], writers: ['b', 'c', 'c'] };
  assert.deepEqual(accessMemberIds(item, 'readers'), ['a', 'b', 'c']);
  assert.deepEqual(accessMemberIds(item, 'writers'), ['b', 'c']);
});
test('摘要保留无法解析的 ID、完整人数和最多两个姓名', () => {
  const employees = [{ userId: 'a', name: '一个很长很长的姓名' }, { id: 'b', name: '乙' }];
  assert.equal(memberSummary([], employees), '未配置');
  assert.equal(memberSummary(['a', 'a'], employees), '一个很长很长的姓名（1 人）');
  assert.equal(memberSummary(['a', 'unknown'], employees), '一个很长很长的姓名、unknown（2 人）');
  assert.equal(memberSummary(['a', 'b', 'unknown', 'unknown'], employees), '一个很长很长的姓名、乙 等 3 人');
});
