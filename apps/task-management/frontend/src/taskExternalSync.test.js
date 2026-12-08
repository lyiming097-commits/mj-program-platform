import assert from 'node:assert/strict';
import test from 'node:test';
import { createExternalTaskSync, externalTaskActions, externalTaskEditableFields } from './taskExternalSync.js';

test('external sources paginate independently and renew unchanged tasks even when sync is empty', async () => {
  const calls = [], errors = [];
  let refreshed = 0, pages = 0;
  const coordinator = createExternalTaskSync({ api: {
    getExternalSources: async () => ({ sources: [{ appId: 'good', name: '正常来源' }, { appId: 'offline', name: '离线来源' }] }),
    syncExternalSource: async app => {
      calls.push(['sync', app]); if (app === 'offline') throw new Error('网络故障');
      return { items: [], hasMore: ++pages === 1 };
    },
    renewExternalSource: async (app, after) => {
      calls.push(['renew', app, after]); return { hasMore: after === '0', nextAfter: after === '0' ? '100' : null };
    },
  }, onState: value => errors.push(...value), onRefresh: () => refreshed++ });
  await coordinator.run();
  assert.deepEqual(calls.filter(row => row[0] === 'renew'), [['renew', 'good', '0'], ['renew', 'good', '100']]);
  assert.equal(refreshed, 1); assert.equal(errors[0].appId, 'offline');
});

test('identity disposal prevents late results, renewal and state writes', async () => {
  let release; const pending = new Promise(resolve => { release = resolve; });
  const coordinator = createExternalTaskSync({ api: { getExternalSources: () => pending },
    onState: () => assert.fail('obsolete identity wrote state'), onRefresh: () => assert.fail('obsolete identity refreshed') });
  const run = coordinator.run(); coordinator.dispose(); release({ sources: [{ appId: 'old' }] }); await run;
});

test('source action capability expires independently of native role and never fabricates acceptance', () => {
  const task = { recordOrigin: 'external', canEdit: true, external: { accessExpiresAt: '2026-12-01T00:05:00Z',
    capabilities: { actions: ['complete', 'accepted', 'terminate'] } } };
  assert.deepEqual(externalTaskActions(task, Date.parse('2026-12-01T00:00:00Z')), ['complete', 'terminate']);
  assert.deepEqual(externalTaskActions(task, Date.parse('2026-12-01T00:05:00Z')), []);
  assert.deepEqual(externalTaskActions({ ...task, recordOrigin: 'local' }, 0), []);
});

test('disabling the last source still refreshes cached content, but an empty installation does not poll the view', async () => {
  let sources = [], refreshed = 0;
  const sync = createExternalTaskSync({ api: { getExternalSources: async () => ({ sources }),
    syncExternalSource: async () => ({ hasMore: false }), renewExternalSource: async () => ({ hasMore: false }) },
    onRefresh: () => refreshed++ });
  await sync.run(); assert.equal(refreshed, 0);
  sources = [{ appId: 'one' }]; await sync.run(); assert.equal(refreshed, 1);
  sources = []; await sync.run(); assert.equal(refreshed, 2);
  await sync.run(); assert.equal(refreshed, 2);
});

test('source fields are explicitly granted and expire separately from local editing rights', () => {
  const task = { recordOrigin: 'external', canEdit: true, external: { accessExpiresAt: '2026-12-01T00:05:00Z',
    capabilities: { editableFields: ['dueDate', 'title', 'workflowStage'] } } };
  assert.deepEqual(externalTaskEditableFields(task, Date.parse('2026-12-01T00:00:00Z')), ['title', 'dueDate']);
  assert.deepEqual(externalTaskEditableFields(task, Date.parse('2026-12-01T00:05:00Z')), []);
});

test('unchanged sources do not reload the UI, but visible lease renewal has a bounded deadline', async () => {
  let clock = Date.parse('2026-12-02T00:00:00Z'), refreshed = 0, changed = false;
  const receipt = () => ({ hasMore: false, refreshRequired: changed,
    accessExpiresAt: new Date(clock + 300_000).toISOString() });
  const sync = createExternalTaskSync({ api: {
    getExternalSources: async () => ({ sources: [{ appId: 'one' }] }),
    syncExternalSource: async () => receipt(), renewExternalSource: async () => receipt(),
  }, now: () => clock, onRefresh: () => refreshed++ });
  await sync.run(); assert.equal(refreshed, 1);
  for (let n = 0; n < 8; n++) { clock += 30_000; await sync.run(); }
  assert.equal(refreshed, 1, 'unchanged renewals do not trigger full reloads');
  clock += 30_000; await sync.run(); assert.equal(refreshed, 2, 'refresh the lease held by the UI before expiry');
  changed = true; clock += 30_000; await sync.run(); assert.equal(refreshed, 3);
});

test('removing one of several sources or failing after partial changes still invalidates UI', async () => {
  let sources = [{ appId: 'one' }, { appId: 'two' }], refreshed = 0, fail = false;
  const sync = createExternalTaskSync({ api: {
    getExternalSources: async () => ({ sources }),
    syncExternalSource: async () => { if (fail) throw new Error('来源撤权'); return { hasMore: false, refreshRequired: false }; },
    renewExternalSource: async () => ({ hasMore: false, refreshRequired: false }),
  }, onRefresh: () => refreshed++ });
  await sync.run(); await sync.run(); assert.equal(refreshed, 1);
  sources = [{ appId: 'two' }]; await sync.run(); assert.equal(refreshed, 2);
  fail = true; await sync.run(); assert.equal(refreshed, 3);
});
