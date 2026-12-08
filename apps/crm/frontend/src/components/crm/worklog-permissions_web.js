// Navigation only: every work-log endpoint independently authorizes the request.
export function workLogAccess(value = {}) {
  const permission = String(value.permission || value.crmPermission || '').trim();
  const sales = Boolean(value.canManageCrm || ['admin', 'user'].includes(permission));
  const attendance = Boolean(value.hasAttendancePermission || value.attendanceOnly || permission === 'attendance');
  return { canView: sales || attendance, readOnly: attendance && !sales, canViewAll: attendance || Boolean(value.canManageCrm || permission === 'admin') };
}
