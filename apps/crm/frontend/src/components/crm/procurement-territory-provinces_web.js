// Procurement works at province granularity: any assigned city/district covers
// its province. Use the authorized settings projection, never old preferences.
export function provincesFromSalespersonInfo(data, userId, provinces) {
  if (!Array.isArray(data?.salesOrgSettings) || !Array.isArray(provinces) || !provinces.length) {
    throw new Error('负责区域加载失败，请重试');
  }
  const summaries = data.salesOrgSettings.flatMap(region => (region.departments || [])
    .flatMap(department => department.memberTerritorySummaries?.[userId] || []));
  return provinces.filter(province => summaries.some(summary => (
    summary === province.name || summary.startsWith(`${province.name} / `)
    || summary.startsWith(`${province.name} · `)
  ))).map(province => province.name);
}
