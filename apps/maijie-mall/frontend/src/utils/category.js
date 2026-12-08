const leadingCategoryNumber = /^\s*\d+\s*(?:[.)、．。:：_\-]\s*)?/

export function cleanCategoryName(value) {
  const text = String(value ?? '').trim()
  if (/^\d+$/.test(text)) return text
  return text.replace(leadingCategoryNumber, '').trim()
}

export function normalizeCategoryPath(path) {
  return Array.isArray(path) ? path.map(cleanCategoryName).filter(Boolean) : []
}
