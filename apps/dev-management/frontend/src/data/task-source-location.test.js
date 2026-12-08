import assert from 'node:assert/strict';
import test from 'node:test';
import { installTaskSourceLocation } from './task-source-location.js';

function fixture(locate, ready = () => true) {
  let listener;
  const replies = [];
  const parent = { postMessage: (...args) => replies.push(args) };
  const win = { parent, location: { origin: 'https://platform.example' },
    addEventListener(type, callback) { listener = callback; },
    removeEventListener(type, callback) { if (listener === callback) listener = null; } };
  const stop = installTaskSourceLocation({ win, locate, ready });
  return { win, replies, stop, send: (data, extra = {}) => listener?.({ data,
    origin: win.location.origin, source: parent, ...extra }) };
}
const message = (requestId = 'one', locateId = 'project-task:21') => ({
  type: 'mj.task.locate', appId: 'dev-management', requestId, locateId,
});

test('source location authenticates its parent and validates opaque identity', async () => {
  const calls = [], f = fixture(async id => { calls.push(id); return true; });
  await f.send(message(), { origin: 'https://other.example' });
  await f.send(message(), { source: {} });
  await f.send({ ...message(), appId: 'another-app' });
  assert.deepEqual(calls, []);
  await f.send(message('bad', 'https://evil.example'));
  assert.equal(f.replies[0][0].ok, false);
  await f.send(message());
  assert.deepEqual(calls, ['21']);
  assert.equal(f.replies[1][0].ok, true);
  assert.equal(f.replies[1][1], f.win.location.origin);
  f.stop();
});

test('loading retries run once and acknowledgements replay without reopening', async () => {
  let ready = false, finish;
  const calls = [], f = fixture(id => { calls.push(id); return new Promise(resolve => { finish = resolve; }); }, () => ready);
  await f.send(message());
  assert.deepEqual(calls, []);
  ready = true;
  const pending = f.send(message());
  await f.send(message());
  assert.deepEqual(calls, ['21']);
  assert.equal(f.replies.length, 0);
  finish(true); await pending;
  await f.send(message());
  assert.equal(f.replies.length, 2);
  assert.deepEqual(calls, ['21']);
  f.stop();
});

test('cancellation, replacement and disposal invalidate delayed navigation', async () => {
  const waits = [], f = fixture((id, signal) => new Promise(resolve => waits.push({ id, signal, resolve })));
  const first = f.send(message('first'));
  const second = f.send(message('second'));
  assert.equal(waits[0].signal.aborted, true);
  await f.send({ type: 'mj.task.locate.cancel', requestId: 'second' });
  assert.equal(waits[1].signal.aborted, true);
  waits.forEach(value => value.resolve(true));
  await Promise.all([first, second]);
  assert.ok(f.replies.every(([data]) => !data.ok));
  const third = f.send(message('third'));
  f.stop();
  assert.equal(waits[2].signal.aborted, true);
  waits[2].resolve(true); await third;
  assert.equal(f.replies.length, 2);
});

test('failure remains failure when the host retries the same request', async () => {
  let calls = 0;
  const f = fixture(async () => { calls++; throw new Error('请先保存当前编辑'); });
  await f.send(message()); await f.send(message());
  assert.equal(calls, 1);
  assert.equal(f.replies.length, 2);
  assert.equal(f.replies[0][0].message, '请先保存当前编辑');
  f.stop();
});
