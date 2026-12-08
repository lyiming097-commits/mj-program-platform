import test from 'node:test'
import assert from 'node:assert/strict'

import { visibleArchiveParameterRows } from './archiveParameterRows.js'

test('keeps product parameter order and excludes shared originals with product copies', () => {
  const rows = [
    { id: 'PARA-1', scheme: '原始内容' },
    { id: 'PARA-2', scheme: '另一个原件' },
    { id: 'SPP-1', parameterStorage: 'product', scheme: '第一项' },
    { id: 'PARA-1__53', sourceParameterId: 'PARA-1', parameterStorage: 'product', scheme: '产品修改后的内容' },
    { id: 'SPP-2', parameterStorage: 'product', scheme: '第二项' },
    { id: 'PARA-2__53', sourceParameterId: 'PARA-2', parameterStorage: 'product', scheme: '另一个原件' },
  ]

  assert.deepEqual(visibleArchiveParameterRows(rows).map(row => row.id), [
    'SPP-1', 'PARA-1__53', 'SPP-2', 'PARA-2__53',
  ])
})

test('does not remove equal-text independent rows or unpaired shared rows', () => {
  const rows = [
    { id: 'shared-only', scheme: '相同内容' },
    { id: 'product-only', scheme: '相同内容' },
  ]
  assert.deepEqual(visibleArchiveParameterRows(rows), rows)
  assert.deepEqual(visibleArchiveParameterRows(null), [])
})
