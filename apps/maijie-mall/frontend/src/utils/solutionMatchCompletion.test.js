import assert from 'node:assert/strict'
import test from 'node:test'

import {
  unresolvedSolutionMatchCounts,
  unresolvedSolutionMatchMessage,
} from './solutionMatchCompletion.js'


test('counts unresolved product and parameter matches from solution snapshots', () => {
  const items = [
    { snapshot_json: { import_unmatched: true } },
    { snapshot_json: { import_parameter_unmatched: true } },
    { snapshot_json: { import_unmatched: true, import_parameter_unmatched: true } },
    { snapshot_json: { import_unmatched: false, import_parameter_unmatched: false } },
    { snapshot_json: null },
  ]

  assert.deepEqual(unresolvedSolutionMatchCounts(items), { product: 2, parameter: 2 })
  assert.equal(
    unresolvedSolutionMatchMessage(items),
    '请先完成全部匹配后再保存为新版本：2 项等待商品匹配，2 项等待参数匹配',
  )
})

test('resolved solutions have no save-blocking message', () => {
  assert.deepEqual(unresolvedSolutionMatchCounts(undefined), { product: 0, parameter: 0 })
  assert.equal(unresolvedSolutionMatchMessage([
    { snapshot_json: { import_unmatched: false } },
    { snapshot_json: { name: '已匹配商品' } },
  ]), '')
})
