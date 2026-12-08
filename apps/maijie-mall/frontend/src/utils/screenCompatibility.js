function screenCount(value) {
  return value === 1 || value === 2 ? value : null
}

export function selectedBracketScreenCounts(groups, selections) {
  const counts = new Set()
  for (const group of groups) {
    const selected = selections[group.key]
    const keys = Array.isArray(selected) ? selected : [selected]
    for (const option of group.options || []) {
      if (option.screenRole === 'bracket' && keys.includes(option.key) && screenCount(option.screenCount)) {
        counts.add(option.screenCount)
      }
    }
  }
  return counts
}

export function isScreenCompatible(option, bracketCounts) {
  if (option?.screenRole !== 'display' || !bracketCounts.size) return true
  return bracketCounts.has(screenCount(option.screenCount))
}

export function pruneIncompatibleScreens(groups, selections) {
  const counts = selectedBracketScreenCounts(groups, selections)
  for (const group of groups) {
    const incompatible = new Set((group.options || [])
      .filter(option => !isScreenCompatible(option, counts)).map(option => option.key))
    const selected = selections[group.key]
    if (Array.isArray(selected)) {
      if (selected.some(key => incompatible.has(key))) selections[group.key] = selected.filter(key => !incompatible.has(key))
    } else if (incompatible.has(selected)) {
      selections[group.key] = ''
    }
  }
}
