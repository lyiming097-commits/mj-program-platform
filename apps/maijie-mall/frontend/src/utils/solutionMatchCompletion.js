export function unresolvedSolutionMatchCounts(items) {
  return (Array.isArray(items) ? items : []).reduce((counts, row) => {
    const snapshot = row?.snapshot_json
    if (!snapshot || typeof snapshot !== 'object' || Array.isArray(snapshot)) return counts
    if (snapshot.import_unmatched) counts.product += 1
    if (snapshot.import_parameter_unmatched) counts.parameter += 1
    return counts
  }, { product: 0, parameter: 0 })
}

export function unresolvedSolutionMatchMessage(items) {
  const counts = unresolvedSolutionMatchCounts(items)
  const details = [
    counts.product ? `${counts.product} 项等待商品匹配` : '',
    counts.parameter ? `${counts.parameter} 项等待参数匹配` : '',
  ].filter(Boolean)
  return details.length
    ? `请先完成全部匹配后再保存为新版本：${details.join('，')}`
    : ''
}
