import assert from "node:assert/strict";
import test from "node:test";
import { loadTaskViewExitState, saveTaskViewExitState } from "./taskViewExitState.js";

test("last leaving pane replaces the view memory, isolated by user and projection", t => {
  const values = new Map();
  const previous = globalThis.window;
  globalThis.window = { localStorage: { getItem: key => values.get(key), setItem: (key, value) => values.set(key, value) } };
  t.after(() => { if (previous) globalThis.window = previous; else delete globalThis.window; });
  const state = mode => ({ collapse: { expandedNodeIds: ['root'], collapsedNodeIds: ['branch'] },
    pane: { viewModes: { 'scope-root:company': mode }, collapsedIds: ['branch'], selectedTreeNodeIds: [],
      zoom: .7, viewport: { centerX: 300, centerY: 450 } } });
  saveTaskViewExitState('me', 'company', state('list'));
  saveTaskViewExitState('me', 'company', state('mindmap'));
  assert.equal(loadTaskViewExitState('me', 'company').pane.viewModes['scope-root:company'], 'mindmap');
  assert.equal(loadTaskViewExitState('other', 'company'), null);
  assert.equal(loadTaskViewExitState('me', 'custom:1:me'), null);
  values.set([...values.keys()][0], '{bad json');
  assert.equal(loadTaskViewExitState('me', 'company'), null);
  saveTaskViewExitState('me', 'company', { ...state('list'), pane: { zoom: 100 } });
  assert.equal(loadTaskViewExitState('me', 'company'), null);
  globalThis.window.localStorage.getItem = () => { throw new Error('storage unavailable'); };
  globalThis.window.localStorage.setItem = globalThis.window.localStorage.getItem;
  assert.equal(saveTaskViewExitState('me', 'company', state('list')), false);
  assert.equal(loadTaskViewExitState('me', 'company'), null);
});
