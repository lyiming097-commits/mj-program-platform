// Keep the prefix grammar deliberately narrow so decimal values such as
// `1.35W` and dates such as `2024-09` remain part of the parameter text.
// Only unambiguous punctuated prefixes (`1. xxx`, `1：xxx`) and bracketed
// prefixes (`（1）xxx`) are accepted. Bare measurements such as `15英寸` are
// therefore preserved as parameter text as well.
const NUMBERED_PREFIX_SOURCE = String.raw`(?:\d{1,3}\s*(?:[.．](?!\d)|[、:：)）]|-(?!\d))\s*|[（(【\[]\s*\d{1,3}\s*[）)】\]]\s*)`
const NUMBERED_PREFIX = new RegExp(`^\\s*${NUMBERED_PREFIX_SOURCE}`)
const NUMBERED_PREFIX_MATCHER = new RegExp(`(?:^|[\\r\\n;；:：\\s])(${NUMBERED_PREFIX_SOURCE})`, 'g')
const LABELED_PREFIX_SOURCE = String.raw`参数\s*\d{1,3}\s*[:：]\s*`
const LABELED_PREFIX = new RegExp(`^\\s*${LABELED_PREFIX_SOURCE}`)
const LABELED_PREFIX_MATCHER = new RegExp(`(?:^|[\\r\\n;；/／\\s])(${LABELED_PREFIX_SOURCE})`, 'g')

function cleanNumberedItem(value, trimBoundarySlash = false) {
  const item = value
    .replace(LABELED_PREFIX, '')
    .replace(new RegExp(`^${NUMBERED_PREFIX.source}`), '')
    .replace(/[;；]\s*$/, '')
    .trim()
  return trimBoundarySlash ? item.replace(/[\/／]\s*$/, '').trim() : item
}

function splitLabeledItems(source) {
  const starts = []
  let match

  while ((match = LABELED_PREFIX_MATCHER.exec(source))) {
    const start = match.index + match[0].length - match[1].length
    if (starts[starts.length - 1] !== start) starts.push(start)
  }

  if (!starts.length) return null
  const prefix = source.slice(0, starts[0]).trim()
  if (prefix && !/^[;；]+$/.test(prefix) && !/[：:]$/.test(prefix)) return null

  return starts
    .map((start, index) => source.slice(start, starts[index + 1] || source.length).trim())
    .map((item, index) => cleanNumberedItem(item, index < starts.length - 1))
    .filter(Boolean)
}

function splitNumberedItems(source) {
  const starts = []
  let match

  while ((match = NUMBERED_PREFIX_MATCHER.exec(source))) {
    const start = match.index + match[0].length - match[1].length
    if (starts[starts.length - 1] !== start) starts.push(start)
  }

  if (!starts.length) return [source.trim()]

  const prefix = source.slice(0, starts[0]).trim()
  // A short heading such as `参数如下：` is not a parameter row. Allow the
  // numbered list to start after that heading, while keeping ordinary text
  // before an incidental number intact.
  if (prefix && !/^[;；]+$/.test(prefix) && !/[：:]$/.test(prefix)) return [source.trim()]

  return starts
    .map((start, index) => source.slice(start, starts[index + 1] || source.length).trim())
    .map((item, index) => cleanNumberedItem(item, index < starts.length - 1))
    .filter(Boolean)
}

export function splitParameterItems(value) {
  const source = String(value ?? '').trim()
  if (!source) return []

  // Physical line breaks always delimit items. Within each line, only an
  // explicit numeric or `参数 N：` prefix may start another item; `/` stays in text.
  return source.split(/\r?\n+/).flatMap(line => {
    const text = line.trim()
    if (!text) return []
    const labeled = splitLabeledItems(text)
    if (labeled) return labeled
    const numbered = splitNumberedItems(text)
    if (numbered.length > 1 || numbered[0] !== text) return numbered
    return [cleanNumberedItem(text)].filter(Boolean)
  })
}

function comparisonItems(value) {
  if (!Array.isArray(value)) return splitParameterItems(value)
  return value.map(item => String(item ?? '').trim()).filter(Boolean)
}

function comparisonIdentity(value) {
  return String(value ?? '')
    .normalize('NFKC')
    .replace(/[\p{P}\p{Z}\s]+/gu, '')
    .toLocaleLowerCase()
}

export const PARAMETER_SIMILARITY_THRESHOLD = 0.70

export function parameterTextSimilarity(leftValue, rightValue) {
  const left = Array.from(comparisonIdentity(leftValue))
  const right = Array.from(comparisonIdentity(rightValue))
  if (!left.length || !right.length) return 0
  if (left.join('') === right.join('')) return 1
  if (left.length < 2 || right.length < 2) return 0

  const leftBigrams = new Map()
  for (let index = 0; index < left.length - 1; index += 1) {
    const bigram = `${left[index]}${left[index + 1]}`
    leftBigrams.set(bigram, (leftBigrams.get(bigram) || 0) + 1)
  }
  let intersection = 0
  for (let index = 0; index < right.length - 1; index += 1) {
    const bigram = `${right[index]}${right[index + 1]}`
    const available = leftBigrams.get(bigram) || 0
    if (!available) continue
    intersection += 1
    leftBigrams.set(bigram, available - 1)
  }
  return (2 * intersection) / ((left.length - 1) + (right.length - 1))
}

function comparisonLabel(value) {
  const source = String(value ?? '').normalize('NFKC').trim()
  const separatorIndex = source.search(/[:：]/)
  if (separatorIndex <= 0) return ''
  return comparisonIdentity(source.slice(0, separatorIndex))
}

function appendDiffSegment(segments, text, changed) {
  if (!text) return
  const previous = segments[segments.length - 1]
  if (previous?.changed === changed) {
    previous.text += text
  } else {
    segments.push({ text, changed })
  }
}

export function diffParameterText(excelValue, archiveValue) {
  const excelText = String(excelValue ?? '')
  const archiveText = String(archiveValue ?? '')
  if (excelText === archiveText) {
    const segments = excelText ? [{ text: excelText, changed: false }] : []
    return { excel: segments, archive: segments.map(segment => ({ ...segment })) }
  }

  const excelChars = Array.from(excelText)
  const archiveChars = Array.from(archiveText)
  const excelLength = excelChars.length
  const archiveLength = archiveChars.length
  const excelSegments = []
  const archiveSegments = []

  // Parameter rows are normally short. For an unexpectedly large pair, a
  // prefix/suffix comparison avoids allocating a quadratic LCS matrix.
  if (excelLength * archiveLength > 250000) {
    let prefixLength = 0
    while (
      prefixLength < excelLength
      && prefixLength < archiveLength
      && excelChars[prefixLength] === archiveChars[prefixLength]
    ) prefixLength += 1
    let suffixLength = 0
    while (
      suffixLength < excelLength - prefixLength
      && suffixLength < archiveLength - prefixLength
      && excelChars[excelLength - suffixLength - 1] === archiveChars[archiveLength - suffixLength - 1]
    ) suffixLength += 1
    const prefix = excelChars.slice(0, prefixLength).join('')
    const suffix = suffixLength ? excelChars.slice(excelLength - suffixLength).join('') : ''
    appendDiffSegment(excelSegments, prefix, false)
    appendDiffSegment(archiveSegments, prefix, false)
    appendDiffSegment(excelSegments, excelChars.slice(prefixLength, excelLength - suffixLength).join(''), true)
    appendDiffSegment(archiveSegments, archiveChars.slice(prefixLength, archiveLength - suffixLength).join(''), true)
    appendDiffSegment(excelSegments, suffix, false)
    appendDiffSegment(archiveSegments, suffix, false)
    return { excel: excelSegments, archive: archiveSegments }
  }

  const lcs = Array.from(
    { length: excelLength + 1 },
    () => new Uint16Array(archiveLength + 1),
  )
  for (let excelIndex = excelLength - 1; excelIndex >= 0; excelIndex -= 1) {
    for (let archiveIndex = archiveLength - 1; archiveIndex >= 0; archiveIndex -= 1) {
      lcs[excelIndex][archiveIndex] = excelChars[excelIndex] === archiveChars[archiveIndex]
        ? lcs[excelIndex + 1][archiveIndex + 1] + 1
        : Math.max(lcs[excelIndex + 1][archiveIndex], lcs[excelIndex][archiveIndex + 1])
    }
  }

  let excelIndex = 0
  let archiveIndex = 0
  while (excelIndex < excelLength || archiveIndex < archiveLength) {
    if (
      excelIndex < excelLength
      && archiveIndex < archiveLength
      && excelChars[excelIndex] === archiveChars[archiveIndex]
    ) {
      appendDiffSegment(excelSegments, excelChars[excelIndex], false)
      appendDiffSegment(archiveSegments, archiveChars[archiveIndex], false)
      excelIndex += 1
      archiveIndex += 1
    } else if (
      archiveIndex >= archiveLength
      || (excelIndex < excelLength && lcs[excelIndex + 1][archiveIndex] >= lcs[excelIndex][archiveIndex + 1])
    ) {
      appendDiffSegment(excelSegments, excelChars[excelIndex], true)
      excelIndex += 1
    } else {
      appendDiffSegment(archiveSegments, archiveChars[archiveIndex], true)
      archiveIndex += 1
    }
  }
  return { excel: excelSegments, archive: archiveSegments }
}

export function compareParameterItems(excelValue, archiveValue) {
  const excelItems = comparisonItems(excelValue)
  const archiveItems = comparisonItems(archiveValue)
  const excelKeys = excelItems.map(comparisonIdentity)
  const archiveKeys = archiveItems.map(comparisonIdentity)
  const excelLabels = excelItems.map(comparisonLabel)
  const archiveLabels = archiveItems.map(comparisonLabel)
  const matches = Array(excelItems.length).fill(null)
  const usedArchiveIndexes = new Set()

  // Match exact values globally first so a pure order change remains equal.
  for (let excelIndex = 0; excelIndex < excelItems.length; excelIndex += 1) {
    const archiveIndex = archiveKeys.findIndex((key, index) => (
      !usedArchiveIndexes.has(index) && key === excelKeys[excelIndex]
    ))
    if (archiveIndex >= 0) {
      matches[excelIndex] = archiveIndex
      usedArchiveIndexes.add(archiveIndex)
    }
  }

  // Values with the same field label belong together even when their content
  // and position differ, for example `显示数量：9` and `显示数量：6`.
  for (let excelIndex = 0; excelIndex < excelItems.length; excelIndex += 1) {
    if (matches[excelIndex] !== null || !excelLabels[excelIndex]) continue
    const archiveIndex = archiveLabels.findIndex((label, index) => (
      !usedArchiveIndexes.has(index) && label === excelLabels[excelIndex]
    ))
    if (archiveIndex >= 0) {
      matches[excelIndex] = archiveIndex
      usedArchiveIndexes.add(archiveIndex)
    }
  }

  // Parameters without a stable field label can still describe the same
  // sentence. Pair only globally best high-similarity candidates; they remain
  // visibly marked as different and still require the user's choice.
  const similarityCandidates = []
  for (let excelIndex = 0; excelIndex < excelItems.length; excelIndex += 1) {
    if (matches[excelIndex] !== null) continue
    for (let archiveIndex = 0; archiveIndex < archiveItems.length; archiveIndex += 1) {
      if (usedArchiveIndexes.has(archiveIndex)) continue
      const score = parameterTextSimilarity(excelItems[excelIndex], archiveItems[archiveIndex])
      if (score >= PARAMETER_SIMILARITY_THRESHOLD) {
        similarityCandidates.push({ excelIndex, archiveIndex, score })
      }
    }
  }
  similarityCandidates
    .sort((left, right) => (
      right.score - left.score
      || left.excelIndex - right.excelIndex
      || left.archiveIndex - right.archiveIndex
    ))
    .forEach(({ excelIndex, archiveIndex }) => {
      if (matches[excelIndex] !== null || usedArchiveIndexes.has(archiveIndex)) return
      matches[excelIndex] = archiveIndex
      usedArchiveIndexes.add(archiveIndex)
    })

  const matchedRows = []
  const extraRows = []
  excelItems.forEach((excel, excelIndex) => {
    const archiveIndex = matches[excelIndex]
    if (archiveIndex === null) {
      extraRows.push({
        status: 'extra', excel, archive: '', excelIndex: excelIndex + 1, archiveIndex: null,
        excelStatus: 'extra', archiveStatus: 'empty',
        excelSegments: [{ text: excel, changed: true }], archiveSegments: [],
      })
      return
    }
    const archive = archiveItems[archiveIndex]
    const status = excelKeys[excelIndex] === archiveKeys[archiveIndex] ? 'same' : 'different'
    const segments = diffParameterText(excel, archive)
    matchedRows.push({
      status,
      excel,
      archive,
      excelIndex: excelIndex + 1,
      archiveIndex: archiveIndex + 1,
      excelSegments: segments.excel,
      archiveSegments: segments.archive,
    })
  })

  const missingRows = []
  archiveItems.forEach((archive, archiveIndex) => {
    if (usedArchiveIndexes.has(archiveIndex)) return
    missingRows.push({
      status: 'missing', excel: '', archive, excelIndex: null, archiveIndex: archiveIndex + 1,
      excelStatus: 'empty', archiveStatus: 'missing',
      excelSegments: [], archiveSegments: [{ text: archive, changed: true }],
    })
  })

  // Extra Excel items and missing archive items have no semantic pairing, but
  // placing them side by side keeps the comparison compact. Their independent
  // side statuses preserve the green/red distinction and selection behavior.
  const unmatchedRows = Array.from(
    { length: Math.max(extraRows.length, missingRows.length) },
    (_value, index) => {
      const extra = extraRows[index]
      const missing = missingRows[index]
      if (!extra) return missing
      if (!missing) return extra
      return {
        ...extra,
        status: 'unmatched',
        archive: missing.archive,
        archiveIndex: missing.archiveIndex,
        archiveStatus: 'missing',
        archiveSegments: missing.archiveSegments,
      }
    },
  )
  return [...matchedRows, ...unmatchedRows]
}
