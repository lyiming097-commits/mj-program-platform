export const NOT_ATTENDING_GROUP_KEY = 'system-not-attending';

export function withAttendanceGroupPreview(groups = [], preview = import.meta.env.DEV) {
  if (!preview || groups.some(group => group.templateKey === NOT_ATTENDING_GROUP_KEY)) return groups;
  return [...groups, {
    id: 'preview-system-not-attending', templateKey: NOT_ATTENDING_GROUP_KEY,
    name: '不考勤', isBuiltin: true, isPreview: true, isDefault: false,
    excludeFromVisitStats: true, memberCount: 0,
    attendanceTime: '', nonAttendanceTime: '', requiredVisitCount: 0,
  }];
}

export function excludedVisitSummaryUserIds(rows = []) {
  const byUser = new Map();
  for (const row of rows) {
    const userId = String(row.userId || '').trim();
    if (userId) byUser.set(userId, (byUser.get(userId) ?? true) && row.excludeFromVisitStats === true);
  }
  return new Set([...byUser].filter(([, excluded]) => excluded).map(([userId]) => userId));
}

export function attendanceGroupCaption(group) {
  if (group.excludeFromVisitStats) return '不参与拜访展示与统计';
  return group.isBuiltin ? '无需考勤 · 无拜访要求' : `每月要求拜访 ${group.requiredVisitCount} 次`;
}
