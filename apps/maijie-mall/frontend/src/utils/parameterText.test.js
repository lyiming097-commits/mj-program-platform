import assert from 'node:assert/strict'
import test from 'node:test'

import {
  PARAMETER_SIMILARITY_THRESHOLD,
  compareParameterItems,
  diffParameterText,
  parameterTextSimilarity,
  splitParameterItems,
} from './parameterText.js'

test('splits parameters by numeric prefixes and physical lines', () => {
  assert.deepEqual(
    splitParameterItems('1. 参数一 2、参数二\n（3）参数三'),
    ['参数一', '参数二', '参数三'],
  )
})

test('never splits parameter content on slashes', () => {
  assert.deepEqual(
    splitParameterItems([
      '1. 椅背： PP镂空透气椅背（炭灰/灰/红/蓝/绿）',
      '2. 椅轮：60/25 PA万向插轮',
      '3. 协议：TCP/IP / HTTP/2',
    ].join('\n')),
    [
      '椅背： PP镂空透气椅背（炭灰/灰/红/蓝/绿）',
      '椅轮：60/25 PA万向插轮',
      '协议：TCP/IP / HTTP/2',
    ],
  )
  assert.deepEqual(
    splitParameterItems('参数一 / 参数二 / 参数三'),
    ['参数一 / 参数二 / 参数三'],
  )
  assert.deepEqual(splitParameterItems('保留结尾斜杠/'), ['保留结尾斜杠/'])
})

test('does not mistake decimal values or dates for numeric prefixes', () => {
  assert.deepEqual(
    splitParameterItems('参数如下：1.额定功率：1.35W 2.无线频段：2.4GHz\n3.日期：2024-09-01'),
    ['额定功率：1.35W', '无线频段：2.4GHz', '日期：2024-09-01'],
  )
  assert.deepEqual(splitParameterItems('15英寸\n1.35W'), ['15英寸', '1.35W'])
})

test('splits explicit parameter labels without using slashes as delimiters', () => {
  assert.deepEqual(
    splitParameterItems('参数 1： 1.规格：2400mm×1200mm / 参数2：2.接口：TCP/IP / 参数 3：3.速度：60/25mm/s'),
    ['规格：2400mm×1200mm', '接口：TCP/IP', '速度：60/25mm/s'],
  )
  assert.deepEqual(
    splitParameterItems('基础参数 1：保持为正文 / 参数补充说明'),
    ['基础参数 1：保持为正文 / 参数补充说明'],
  )
})

test('aligns parameter comparison rows and classifies visible differences', () => {
  const rows = compareParameterItems(
    ['规格：A', 'Excel 多出', '材质：新版', '接口：USB'],
    ['规格：A', '材质：旧版', '档案额外项', '接口：USB'],
  )
  assert.deepEqual(rows.map(row => row.status), ['same', 'different', 'same', 'unmatched'])
  const material = rows.find(row => row.status === 'different')
  assert.equal(material.excelSegments.filter(segment => segment.changed).map(segment => segment.text).join(''), '新')
  assert.equal(material.archiveSegments.filter(segment => segment.changed).map(segment => segment.text).join(''), '旧')
  assert.equal(rows.at(-1).excel, 'Excel 多出')
  assert.equal(rows.at(-1).archive, '档案额外项')
  assert.equal(rows.at(-1).excelStatus, 'extra')
  assert.equal(rows.at(-1).archiveStatus, 'missing')
})

test('packs unpaired extra and missing parameters into the fewest rows', () => {
  const rows = compareParameterItems(['Excel 一', 'Excel 二'], ['档案一'])
  assert.equal(rows.length, 2)
  assert.deepEqual(rows.map(row => row.status), ['unmatched', 'extra'])
  assert.equal(rows[0].archive, '档案一')
  assert.equal(rows[1].archive, '')
})

test('matches identical parameters even when their order changes', () => {
  const rows = compareParameterItems(
    ['尺寸：1200mm', '颜色：蓝色', '接口：TCP/IP'],
    ['接口：TCP/IP', '尺寸：1200mm', '颜色：蓝色'],
  )
  assert.deepEqual(rows.map(row => row.status), ['same', 'same', 'same'])
  assert.deepEqual(rows.map(row => row.archiveIndex), [2, 3, 1])
})

test('treats punctuation-only parameter differences as equal', () => {
  const rows = compareParameterItems(
    ['椅背：PP镂空透气椅背（炭灰/灰/红）'],
    ['椅背: PP镂空透气椅背(炭灰，灰，红)。'],
  )
  assert.equal(rows.length, 1)
  assert.equal(rows[0].status, 'same')
})

test('pairs highly similar unlabeled parameters as different content', () => {
  const excel = '显示器支架与桌体一体化设计，可安装不少于9台显示器。'
  const archive = '显示器支架与桌体一体化设计，可安装不少于6台显示器。'
  assert.ok(parameterTextSimilarity(excel, archive) > PARAMETER_SIMILARITY_THRESHOLD)
  const rows = compareParameterItems([excel], [archive])
  assert.equal(rows.length, 1)
  assert.equal(rows[0].status, 'different')
  assert.equal(rows[0].excelSegments.filter(segment => segment.changed).map(segment => segment.text).join(''), '9')
  assert.equal(rows[0].archiveSegments.filter(segment => segment.changed).map(segment => segment.text).join(''), '6')
})

test('marks only the changed characters inside a parameter row', () => {
  const result = diffParameterText(
    '显示器支架与桌体一体化设计，可安装不少于9台显示器。',
    '显示器支架与桌体一体化设计，可安装不少于6台显示器。',
  )
  assert.equal(result.excel.filter(segment => segment.changed).map(segment => segment.text).join(''), '9')
  assert.equal(result.archive.filter(segment => segment.changed).map(segment => segment.text).join(''), '6')
})
