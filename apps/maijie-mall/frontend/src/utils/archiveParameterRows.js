export function visibleArchiveParameterRows(rows) {
  if (!Array.isArray(rows)) return []
  const copiedSourceIds = new Set(rows
    .map(row => String(row?.sourceParameterId || row?.sourceParameterCode || '').trim())
    .filter(Boolean))
  return rows.filter(row => !copiedSourceIds.has(String(row?.id || '').trim()))
}
