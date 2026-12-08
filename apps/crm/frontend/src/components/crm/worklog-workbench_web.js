// All date keys are Beijing calendar dates. Submission requirements follow the
// attendance assignment for each log's own month, not today's assignment.
export function beijingDay(now = new Date()) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(now).map(part => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}
export function monthWindow(month, count = 1) {
  const [year, number] = month.split('-').map(Number);
  return Array.from({ length: count }, (_, index) => {
    const date = new Date(Date.UTC(year, number - 1 - index, 1));
    return { year: date.getUTCFullYear(), month: date.getUTCMonth() + 1 };
  });
}
export const logKey = row => `${row.employeeUserId}:${String(row.workDate || row.date || '').slice(0, 10)}`;
export function isSubmitted(row) {
  // Explicit submission flags take priority over legacy review metadata.
  // In old summary responses, saved means submitted_at exists, not draft saved.
  if (typeof row?.submitted === 'boolean') return row.submitted;
  if (typeof row?.saved === 'boolean') return row.saved;
  return ['pending', 'approved', 'returned', 'legacy'].includes(row?.reviewStatus);
}
export const hasLog = row => Boolean(row.logId || row.id || isSubmitted(row));
export const hasFeedback = row => Boolean(row.currentOwnerReplyUnread || row.ownerReplyUnread || row.currentViewerCommentUnread);
export const requiresLogSubmission = row => row.logSubmissionRequired !== false;
export const isPendingLog = row => requiresLogSubmission(row) && !isSubmitted(row);
export function submissionRequiredForEmployee(settings, userId) {
  const rows = settings.filter(row => String(row.userId) === String(userId));
  return !rows.length || !rows.every(row => row.noAttendance === true);
}
export function logState(row) {
  return isSubmitted(row) ? 'submitted' : 'pending';
}
export const logStateLabels = { pending: '未提交', submitted: '已提交' };
export function ageDays(row, today) {
  return Math.max(0, Math.round((Date.parse(`${today}T00:00:00Z`) - Date.parse(`${row.workDate}T00:00:00Z`)) / 86400000));
}
export function normalizeLog(row, people = []) {
  const person = people.find(item => item.userId === row.employeeUserId);
  return { ...row, workDate: String(row.workDate || row.date || '').slice(0, 10), employeeName: row.employeeName || person?.name || row.employeeUserId,
    departments: row.departments || person?.departments || [], key: logKey(row) };
}
export function dailyRows(items, person, months, today, requiredByMonth = {}, nonWorkdaysByMonth = {}) {
  if (!person?.userId) return [];
  const nonWorkdays = new Set(Object.values(nonWorkdaysByMonth).flat());
  const byDate = new Map(items.map(item => {
    const date = String(item.workDate || item.date || '').slice(0, 10);
    const required = requiredByMonth[date.slice(0, 7)];
    return [date, normalizeLog({ ...item, logSubmissionRequired: required !== false && item.logSubmissionRequired !== false && !nonWorkdays.has(date) }, [person])];
  }));
  for (const { year, month } of months) {
    const prefix = `${year}-${String(month).padStart(2, '0')}`;
    if (requiredByMonth[prefix] === false) continue;
    const last = new Date(Date.UTC(year, month, 0)).getUTCDate();
    for (let day = 1; day <= last; day += 1) {
      const date = `${prefix}-${String(day).padStart(2, '0')}`;
      if (date > today || nonWorkdays.has(date) || byDate.has(date)) continue;
      byDate.set(date, normalizeLog({ employeeUserId: person.userId, employeeName: person.name, workDate: date, departments: person.departments, submitted: false, missingLog: true }, [person]));
    }
  }
  return [...byDate.values()].sort((a, b) => b.workDate.localeCompare(a.workDate));
}
export function rowStats(rows, today) {
  return {
    total: rows.length,
    submitted: rows.filter(isSubmitted).length,
    pending: rows.filter(row => isPendingLog(row) && row.workDate <= today).length,
    overdue: rows.filter(row => isPendingLog(row) && row.workDate < today).length,
    feedback: rows.filter(hasFeedback).length,
  };
}
export function teamSummary(rows, people, today) {
  const groups = new Map(people.map(person => [person.userId, { ...person, rows: [] }]));
  for (const row of rows) {
    if (!groups.has(row.employeeUserId)) groups.set(row.employeeUserId, { userId: row.employeeUserId, name: row.employeeName, departments: row.departments, rows: [] });
    groups.get(row.employeeUserId).rows.push(row);
  }
  return [...groups.values()].map(person => {
    const due = person.rows.filter(row => row.workDate < today);
    const stats = rowStats(due, today);
    const required = due.filter(requiresLogSubmission);
    const submitted = required.filter(isSubmitted).length;
    const ages = due.filter(isPendingLog).map(row => ageDays(row, today));
    return { ...person, ...stats, total: required.length, submitted, longest: ages.length ? Math.max(...ages) : 0,
      completion: required.length ? Math.round(submitted / required.length * 100) : null };
  }).sort((a, b) => b.longest - a.longest || b.pending - a.pending || a.name.localeCompare(b.name, 'zh-CN'));
}
export function calendarDays(month, today, rows) {
  const [year, number] = month.split('-').map(Number);
  const offset = (new Date(Date.UTC(year, number - 1, 1)).getUTCDay() + 6) % 7;
  const last = new Date(Date.UTC(year, number, 0)).getUTCDate();
  const byDate = new Map(rows.map(row => [row.workDate, row]));
  return Array.from({ length: Math.ceil((offset + last) / 7) * 7 }, (_, index) => {
    const day = index - offset + 1;
    const date = `${month}-${String(day).padStart(2, '0')}`;
    return day < 1 || day > last ? { key: `blank-${index}` } : { key: date, date, day, future: date > today, row: byDate.get(date) };
  });
}
export function dateTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(date);
}
