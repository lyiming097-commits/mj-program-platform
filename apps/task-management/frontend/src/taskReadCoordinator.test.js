import assert from 'node:assert/strict';
import test from 'node:test';
import { createTaskReadCoordinator } from './taskReadCoordinator.js';

function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}

test('overlapping same-query reads share a request, completed results are not cached', async () => {
  const reads = createTaskReadCoordinator(), wait = deferred();
  let count = 0;
  const read = () => { count++; return wait.promise; };
  const a = reads.run('viewer/section', read), b = reads.run('viewer/section', read);
  assert.equal(a, b); await Promise.resolve(); assert.equal(count, 1);
  wait.resolve('first'); assert.equal(await a, 'first');
  assert.equal(await reads.run('viewer/section', async () => 'latest'), 'latest');
});

test('writes queue one fresh read after an older read, repeated invalidations share it', async () => {
  const reads = createTaskReadCoordinator(), wait = deferred();
  const old = reads.run('query', () => wait.promise); await Promise.resolve();
  let count = 0;
  const fresh = reads.run('query', () => { count++; return 'new'; }, { fresh: true });
  const again = reads.run('query', () => assert.fail('duplicate refresh'), { fresh: true });
  assert.equal(fresh, again); assert.equal(count, 0);
  wait.resolve('old'); assert.equal(await old, 'old'); assert.equal(await fresh, 'new'); assert.equal(count, 1);
});

test('failure allows a queued revalidation, and different queries are independent', async () => {
  const reads = createTaskReadCoordinator(), wait = deferred();
  const old = reads.run('one', () => wait.promise); await Promise.resolve();
  const failed = assert.rejects(old, /network/);
  const next = reads.run('one', async () => 'retry', { fresh: true });
  assert.equal(await reads.run('two', async () => 'other'), 'other');
  wait.reject(new Error('network')); await failed; assert.equal(await next, 'retry');
});

test('identity reset prevents a queued stale request from starting', async () => {
  const reads = createTaskReadCoordinator(), wait = deferred();
  const old = reads.run('query', () => wait.promise); await Promise.resolve();
  const next = reads.run('query', () => assert.fail('obsolete user made request'), { fresh: true });
  const cancelled = assert.rejects(next, { name: 'AbortError' }); reads.clear();
  assert.equal(await reads.run('query', async () => 'new-user'), 'new-user');
  wait.resolve('old'); await old; await cancelled;
});
