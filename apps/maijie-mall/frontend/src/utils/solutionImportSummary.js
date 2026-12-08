export function solutionImportSummary(data = {}) {
  return [
    ['name_matched_count', '名称匹配', '项'],
    ['model_matched_count', '型号匹配', '项'],
    ['temp_reused_count', '复用临时产品', '项'],
    ['temp_created_count', '新增临时产品', '个'],
    ['a1_ignored_count', '按核价权限忽略 Excel A1', '项'],
  ].flatMap(([key, label, unit]) => {
    const count = Number(data?.[key] || 0)
    return count > 0 ? [`${label} ${count} ${unit}`] : []
  }).join('，')
}
