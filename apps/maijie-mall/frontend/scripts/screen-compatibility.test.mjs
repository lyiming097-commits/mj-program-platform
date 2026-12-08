import assert from 'node:assert/strict'
import { test } from 'node:test'
import { isScreenCompatible, selectedBracketScreenCounts, pruneIncompatibleScreens } from '../src/utils/screenCompatibility.js'

const groups = [
  { key: 'brackets', options: [
    { key: 'manual-single', screenRole: 'bracket', screenCount: 1 },
    { key: 'electric-single', screenRole: 'bracket', screenCount: 1 },
    { key: 'double', screenRole: 'bracket', screenCount: 2 },
  ] },
  { key: 'screens', options: [
    { key: 'single', screenRole: 'display', screenCount: 1 },
    { key: 'combo', screenRole: 'display', screenCount: 2 },
    { key: 'unknown', screenRole: 'display', screenCount: null },
    { key: 'other' },
  ] },
]
const visible = selections => groups[1].options.filter(option => isScreenCompatible(option,
  selectedBracketScreenCounts(groups, selections))).map(option => option.key)

test('only compatible displays remain; unrelated accessories are unaffected', () => {
  assert.deepEqual(visible({}), ['single', 'combo', 'unknown', 'other'])
  assert.deepEqual(visible({ brackets: 'manual-single' }), ['single', 'other'])
  assert.deepEqual(visible({ brackets: 'double' }), ['combo', 'other'])
})

test('switching screen counts removes old single/multiple selections without choosing a replacement', () => {
  for (const screens of ['single', ['single', 'other']]) {
    const selections = { brackets: 'double', screens }
    pruneIncompatibleScreens(groups, selections)
    assert.deepEqual(selections.screens, Array.isArray(screens) ? ['other'] : '')
  }
  const selections = { brackets: 'electric-single', screens: ['single'] }
  pruneIncompatibleScreens(groups, selections)
  assert.deepEqual(selections.screens, ['single'])
})
