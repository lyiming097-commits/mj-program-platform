function clean(value) {
  return String(value ?? "").trim();
}

const NUMBERED_MARKERS = "★☆▲△◆◇●○■□";
const NUMBERED_PREFIX_SOURCE = String.raw`(?:\d{1,3}\s*(?:[.．](?!\d)|[、:：)）]|-(?!\d))\s*|[（(【\[]\s*\d{1,3}\s*[）)】\]]\s*)`;
const NUMBERED_PREFIX = new RegExp(
  String.raw`^\s*(?<marker>[${NUMBERED_MARKERS}])?\s*${NUMBERED_PREFIX_SOURCE}`,
);
const NUMBERED_PREFIX_MATCHER = new RegExp(
  String.raw`(?:^|[\r\n;；:：\s])(?<prefix>[${NUMBERED_MARKERS}]?\s*${NUMBERED_PREFIX_SOURCE})`,
  "g",
);
const LABELED_PREFIX_SOURCE = String.raw`参数\s*\d{1,3}\s*[:：]\s*`;
const LABELED_PREFIX = new RegExp(String.raw`^\s*${LABELED_PREFIX_SOURCE}`);
const LABELED_PREFIX_MATCHER = new RegExp(
  String.raw`(?:^|[\r\n;；/／\s])(?<prefix>${LABELED_PREFIX_SOURCE})`,
  "g",
);
function stripNumberedPrefix(value, trimBoundarySlash = false) {
  const source = clean(value).replace(LABELED_PREFIX, "");
  const match = source.match(NUMBERED_PREFIX);
  const item = match
    ? `${match.groups?.marker || ""}${source.slice(match[0].length)}`
    : source;
  const cleaned = item.replace(/[;；]\s*$/, "").trim();
  return trimBoundarySlash ? cleaned.replace(/[\/／]\s*$/, "").trim() : cleaned;
}

function splitLabeledItems(source) {
  const starts = [];
  let match;

  while ((match = LABELED_PREFIX_MATCHER.exec(source))) {
    const start = match.index + match[0].length - match.groups.prefix.length;
    if (starts[starts.length - 1] !== start) starts.push(start);
  }

  if (!starts.length) return null;
  const prefix = source.slice(0, starts[0]).trim();
  if (prefix && !/^[;；]+$/.test(prefix) && !/[：:]$/.test(prefix)) return null;

  return starts
    .map((start, index) => source.slice(start, starts[index + 1] || source.length).trim())
    .map((item, index) => stripNumberedPrefix(item, index < starts.length - 1))
    .filter(Boolean);
}

function splitNumberedItems(source) {
  const starts = [];
  let match;

  while ((match = NUMBERED_PREFIX_MATCHER.exec(source))) {
    const start = match.index + match[0].length - match.groups.prefix.length;
    if (starts[starts.length - 1] !== start) starts.push(start);
  }

  if (!starts.length) return [source.trim()];
  const prefix = source.slice(0, starts[0]).trim();
  // Ignore a trailing-colon heading such as `参数如下：`; ordinary prose
  // before an incidental number remains a single value.
  if (prefix && !/^[;；]+$/.test(prefix) && !/[：:]$/.test(prefix)) return [source.trim()];

  return starts
    .map((start, index) => source.slice(start, starts[index + 1] || source.length).trim())
    .map((item, index) => stripNumberedPrefix(item, index < starts.length - 1))
    .filter(Boolean);
}

export function parameterItemText(item) {
  if (typeof item === "string") return clean(item);
  if (!item || typeof item !== "object") return "";
  const text = clean(item.text);
  if (text) return text;
  const name = clean(item.name);
  const value = clean(item.value ?? item.competitorValue);
  if (name.startsWith("__text__:")) return value;
  if (name && value) return `${name}：${value}`;
  return name || value;
}

export function normalizeParameterText(value = "") {
  if (typeof value === "string") return value;
  if (!Array.isArray(value)) return "";
  return value.map(parameterItemText).filter(Boolean).join("\n");
}

export function parameterItems(value = "") {
  if (Array.isArray(value)) {
    return value.map(parameterItemText).map(clean).filter(Boolean);
  }
  return splitParameterText(value);
}

export function splitParameterText(value = "", { unique = false } = {}) {
  const source = normalizeParameterText(value).trim();
  if (!source) return [];

  const physicalLines = source.split(/\r?\n/);
  const items = [];
  physicalLines.forEach((line) => {
    const text = clean(line);
    if (!text) return;
    const labeledItems = splitLabeledItems(text);
    if (labeledItems) {
      items.push(...labeledItems);
      return;
    }
    const numberedItems = splitNumberedItems(text);
    if (numberedItems.length > 1) {
      items.push(...numberedItems);
      return;
    }
    const item = stripNumberedPrefix(numberedItems[0]);
    if (item) items.push(item);
  });

  if (!unique) return items;
  const seen = new Set();
  return items.filter((item) => {
    const key = item.toLocaleLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

export function parameterTextCount(value = "") {
  return parameterItems(value).length;
}

export function parameterComparisonIdentity(value) {
  return clean(value)
    .normalize("NFKC")
    .replace(/[\p{P}\p{Z}\s]+/gu, "")
    .toLocaleLowerCase();
}

function comparisonLabel(value) {
  const source = clean(value).normalize("NFKC");
  const separatorIndex = source.search(/[:：]/);
  if (separatorIndex <= 0) return "";
  return parameterComparisonIdentity(source.slice(0, separatorIndex));
}

export const PARAMETER_SIMILARITY_THRESHOLD = 0.70;

export function parameterTextSimilarity(leftValue, rightValue) {
  const left = Array.from(parameterComparisonIdentity(leftValue));
  const right = Array.from(parameterComparisonIdentity(rightValue));
  if (!left.length || !right.length) return 0;
  if (left.join("") === right.join("")) return 1;
  if (left.length < 2 || right.length < 2) return 0;

  const leftBigrams = new Map();
  for (let index = 0; index < left.length - 1; index += 1) {
    const bigram = `${left[index]}${left[index + 1]}`;
    leftBigrams.set(bigram, (leftBigrams.get(bigram) || 0) + 1);
  }
  let intersection = 0;
  for (let index = 0; index < right.length - 1; index += 1) {
    const bigram = `${right[index]}${right[index + 1]}`;
    const available = leftBigrams.get(bigram) || 0;
    if (!available) continue;
    intersection += 1;
    leftBigrams.set(bigram, available - 1);
  }
  return (2 * intersection) / ((left.length - 1) + (right.length - 1));
}

function appendDiffSegment(segments, text, changed) {
  if (!text) return;
  const previous = segments[segments.length - 1];
  if (previous?.changed === changed) previous.text += text;
  else segments.push({ text, changed });
}

export function diffParameterText(leftValue, rightValue) {
  const leftText = clean(leftValue);
  const rightText = clean(rightValue);
  if (leftText === rightText) {
    const segments = leftText ? [{ text: leftText, changed: false }] : [];
    return { left: segments, right: segments.map((segment) => ({ ...segment })) };
  }

  const leftChars = Array.from(leftText);
  const rightChars = Array.from(rightText);
  const leftLength = leftChars.length;
  const rightLength = rightChars.length;
  const leftSegments = [];
  const rightSegments = [];

  if (leftLength * rightLength > 250000) {
    let prefixLength = 0;
    while (
      prefixLength < leftLength
      && prefixLength < rightLength
      && leftChars[prefixLength] === rightChars[prefixLength]
    ) prefixLength += 1;
    let suffixLength = 0;
    while (
      suffixLength < leftLength - prefixLength
      && suffixLength < rightLength - prefixLength
      && leftChars[leftLength - suffixLength - 1] === rightChars[rightLength - suffixLength - 1]
    ) suffixLength += 1;
    const prefix = leftChars.slice(0, prefixLength).join("");
    const suffix = suffixLength ? leftChars.slice(leftLength - suffixLength).join("") : "";
    appendDiffSegment(leftSegments, prefix, false);
    appendDiffSegment(rightSegments, prefix, false);
    appendDiffSegment(leftSegments, leftChars.slice(prefixLength, leftLength - suffixLength).join(""), true);
    appendDiffSegment(rightSegments, rightChars.slice(prefixLength, rightLength - suffixLength).join(""), true);
    appendDiffSegment(leftSegments, suffix, false);
    appendDiffSegment(rightSegments, suffix, false);
    return { left: leftSegments, right: rightSegments };
  }

  const lcs = Array.from(
    { length: leftLength + 1 },
    () => new Uint16Array(rightLength + 1),
  );
  for (let leftIndex = leftLength - 1; leftIndex >= 0; leftIndex -= 1) {
    for (let rightIndex = rightLength - 1; rightIndex >= 0; rightIndex -= 1) {
      lcs[leftIndex][rightIndex] = leftChars[leftIndex] === rightChars[rightIndex]
        ? lcs[leftIndex + 1][rightIndex + 1] + 1
        : Math.max(lcs[leftIndex + 1][rightIndex], lcs[leftIndex][rightIndex + 1]);
    }
  }

  let leftIndex = 0;
  let rightIndex = 0;
  while (leftIndex < leftLength || rightIndex < rightLength) {
    if (
      leftIndex < leftLength
      && rightIndex < rightLength
      && leftChars[leftIndex] === rightChars[rightIndex]
    ) {
      appendDiffSegment(leftSegments, leftChars[leftIndex], false);
      appendDiffSegment(rightSegments, rightChars[rightIndex], false);
      leftIndex += 1;
      rightIndex += 1;
    } else if (
      rightIndex >= rightLength
      || (leftIndex < leftLength && lcs[leftIndex + 1][rightIndex] >= lcs[leftIndex][rightIndex + 1])
    ) {
      appendDiffSegment(leftSegments, leftChars[leftIndex], true);
      leftIndex += 1;
    } else {
      appendDiffSegment(rightSegments, rightChars[rightIndex], true);
      rightIndex += 1;
    }
  }
  return { left: leftSegments, right: rightSegments };
}

export function compareParameterItems(incomingValue, existingValue) {
  const incomingItems = parameterItems(incomingValue);
  const existingItems = parameterItems(existingValue);
  const incomingKeys = incomingItems.map(parameterComparisonIdentity);
  const existingKeys = existingItems.map(parameterComparisonIdentity);
  const incomingLabels = incomingItems.map(comparisonLabel);
  const existingLabels = existingItems.map(comparisonLabel);
  const matches = Array(incomingItems.length).fill(null);
  const usedExistingIndexes = new Set();

  for (let incomingIndex = 0; incomingIndex < incomingItems.length; incomingIndex += 1) {
    const existingIndex = existingKeys.findIndex((key, index) => (
      !usedExistingIndexes.has(index) && key === incomingKeys[incomingIndex]
    ));
    if (existingIndex >= 0) {
      matches[incomingIndex] = existingIndex;
      usedExistingIndexes.add(existingIndex);
    }
  }

  for (let incomingIndex = 0; incomingIndex < incomingItems.length; incomingIndex += 1) {
    if (matches[incomingIndex] !== null || !incomingLabels[incomingIndex]) continue;
    const existingIndex = existingLabels.findIndex((label, index) => (
      !usedExistingIndexes.has(index) && label === incomingLabels[incomingIndex]
    ));
    if (existingIndex >= 0) {
      matches[incomingIndex] = existingIndex;
      usedExistingIndexes.add(existingIndex);
    }
  }

  const similarityCandidates = [];
  for (let incomingIndex = 0; incomingIndex < incomingItems.length; incomingIndex += 1) {
    if (matches[incomingIndex] !== null) continue;
    for (let existingIndex = 0; existingIndex < existingItems.length; existingIndex += 1) {
      if (usedExistingIndexes.has(existingIndex)) continue;
      const score = parameterTextSimilarity(incomingItems[incomingIndex], existingItems[existingIndex]);
      if (score >= PARAMETER_SIMILARITY_THRESHOLD) {
        similarityCandidates.push({ incomingIndex, existingIndex, score });
      }
    }
  }
  similarityCandidates
    .sort((left, right) => (
      right.score - left.score
      || left.incomingIndex - right.incomingIndex
      || left.existingIndex - right.existingIndex
    ))
    .forEach(({ incomingIndex, existingIndex }) => {
      if (matches[incomingIndex] !== null || usedExistingIndexes.has(existingIndex)) return;
      matches[incomingIndex] = existingIndex;
      usedExistingIndexes.add(existingIndex);
    });

  const matchedRows = [];
  const extraRows = [];
  incomingItems.forEach((incoming, incomingIndex) => {
    const existingIndex = matches[incomingIndex];
    if (existingIndex === null) {
      extraRows.push({
        status: "extra",
        incoming,
        existing: "",
        incomingIndex: incomingIndex + 1,
        existingIndex: null,
        incomingStatus: "extra",
        existingStatus: "empty",
        incomingSegments: [{ text: incoming, changed: true }],
        existingSegments: [],
      });
      return;
    }
    const existing = existingItems[existingIndex];
    const status = incomingKeys[incomingIndex] === existingKeys[existingIndex] ? "same" : "different";
    const segments = diffParameterText(incoming, existing);
    matchedRows.push({
      status,
      incoming,
      existing,
      incomingIndex: incomingIndex + 1,
      existingIndex: existingIndex + 1,
      incomingStatus: status,
      existingStatus: status,
      incomingSegments: segments.left,
      existingSegments: segments.right,
    });
  });

  const missingRows = [];
  existingItems.forEach((existing, existingIndex) => {
    if (usedExistingIndexes.has(existingIndex)) return;
    missingRows.push({
      status: "missing",
      incoming: "",
      existing,
      incomingIndex: null,
      existingIndex: existingIndex + 1,
      incomingStatus: "empty",
      existingStatus: "missing",
      incomingSegments: [],
      existingSegments: [{ text: existing, changed: true }],
    });
  });

  const unmatchedRows = Array.from(
    { length: Math.max(extraRows.length, missingRows.length) },
    (_value, index) => {
      const extra = extraRows[index];
      const missing = missingRows[index];
      if (!extra) return missing;
      if (!missing) return extra;
      return {
        ...extra,
        status: "unmatched",
        existing: missing.existing,
        existingIndex: missing.existingIndex,
        existingStatus: "missing",
        existingSegments: missing.existingSegments,
      };
    },
  );
  return [...matchedRows, ...unmatchedRows];
}
