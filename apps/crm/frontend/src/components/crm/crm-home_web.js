import { ageDays, hasFeedback, isPendingLog, isSubmitted, logKey, normalizeLog } from './worklog-workbench_web.js';
import { monthCalendarWeeks, monthVisitRange, weeklyVisitTarget } from './month-calendar_web.js';
import { expandVisitParticipants, uniqueDailyCustomerVisits } from './visit-counting_web.js';
import { excludedVisitSummaryUserIds } from './attendance-groups_web.js';
import { completionVisitTime } from './customer-completion_web.js';

const taskTimeFormatter = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit',
  day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });
export function homeTaskCreatedTime(value) {
  const stamp = completionVisitTime(value);
  return Number.isFinite(stamp) ? taskTimeFormatter.format(stamp).replaceAll('/', '-') : '—';
}

// An entry describes an existing business record, never a second task or approval.
export const HOME_TASK_TYPES = [
  { id: 'pending', group: 'todo', label: '日志待提交', source: 'own', period: '本月', unit: '份日志', dateLabel: '日志日期' },
  { id: 'completion', group: 'todo', label: '客户待完善', source: 'completion', period: '全部未完成 · 权限范围内', unit: '家客户', dateLabel: '截止时间' },
  { id: 'procurement', group: 'todo', label: '招采待处理', source: 'procurement', period: '全部未处理 · 分配给我', unit: '条情报', dateLabel: '发布时间' },
  { id: 'approval', group: 'approval', label: '合同商务审核', source: 'approval', period: '全部待审 · 我有审核权限', unit: '份合同', dateLabel: '更新时间' },
  { id: 'review', group: 'todo', label: '待我审核的日志', source: 'reviews', period: '全部待审', unit: '份日志', dateLabel: '日志日期' },
  { id: 'messages', group: 'messages', label: '日志消息', source: 'own', period: '本月', unit: '份日志', dateLabel: '日志日期' },
];

export function reviewableHomeContracts(rows = []) {
  return [...new Map(rows.filter(row => row.canContractReview === true && row.stage === '待审合同'
    && !row.deleted && !row.deletedAt && row.status !== '失败/放弃').map(row => [row.id, row])).values()]
    .sort((a, b) => String(a.updatedAt || '').localeCompare(String(b.updatedAt || '')) || String(a.id).localeCompare(String(b.id)));
}

export function pendingHomeLogs(rows, today) {
  return rows.filter(row => isPendingLog(row) && row.workDate <= today)
    .map(row => ({ ...row, overdueDays: ageDays(row, today) }))
    .sort((a, b) => a.workDate.localeCompare(b.workDate));
}

// A log can have unread reports, comments and replies at the same time.
export function homeLogMessages(own = [], reports = []) {
  const reported = new Set(reports.filter(row => row.currentViewerUnread || row.unread).map(logKey));
  const items = new Map();
  for (const row of [...own, ...reports]) {
    const key = logKey(row), reportUnread = reported.has(key);
    if (!isSubmitted(row) || (!hasFeedback(row) && !reportUnread)) continue;
    const previous = items.get(key);
    items.set(key, { ...normalizeLog(row),
      reportUnread,
      currentViewerCommentUnread: Boolean(previous?.currentViewerCommentUnread || row.currentViewerCommentUnread),
      currentOwnerReplyUnread: Boolean(previous?.currentOwnerReplyUnread || row.currentOwnerReplyUnread || row.ownerReplyUnread),
    });
  }
  return [...items.values()].sort((a, b) => b.workDate.localeCompare(a.workDate));
}

export function homeTodayCustomers(visits, person, today) {
  const own = expandVisitParticipants(visits.filter(row => !row.deleted && !row.deletedAt))
    .filter(row => (row.visitorUserId ? String(row.visitorUserId) === String(person.userId) : row.visitor === person.name)
      && String(row.startTime || row.date || '').slice(0, 10) === today);
  return uniqueDailyCustomerVisits(own).map(row => ({
    key: row.customerId || row.dailyCustomerVisitKey || row.id,
    customerId: row.customerId || '', customerName: row.customerName || '未关联客户',
    canViewCustomer: row.canViewCustomer !== false,
  }));
}

export function homeVisitProgress(visits, settings, restDays, person, today) {
  const [year, month] = today.split('-').map(Number);
  const monthKey = today.slice(0, 7);
  const assignments = settings.filter(row => String(row.userId) === String(person.userId));
  const excluded = excludedVisitSummaryUserIds(settings).has(String(person.userId));
  const exempt = assignments.length > 0 && assignments.every(row => row.noAttendance === true);
  const target = Math.max(0, ...assignments.map(row => Number(row.requiredVisitCount) || 0));
  const own = uniqueDailyCustomerVisits(expandVisitParticipants(visits.filter(row => !row.deleted && !row.deletedAt))
    .filter(row => (row.visitorUserId ? String(row.visitorUserId) === String(person.userId) : row.visitor === person.name)
      && String(row.startTime || row.date || '').startsWith(monthKey)
      && String(row.startTime || row.date || '').slice(0, 10) <= today));
  const weeks = monthCalendarWeeks(year, month - 1);
  const weekIndex = weeks.findIndex(week => week.some(cell => cell.date === today));
  const period = monthVisitRange(year, month - 1, weekIndex + 1);
  const date = row => String(row.startTime || row.date || '').slice(0, 10);
  const before = own.filter(row => date(row) < period.start).length;
  const weekly = weeklyVisitTarget(target, before, period.dates, restDays, period.start, period.end);
  return { excluded, exempt, monthCount: own.length, monthTarget: target,
    weekCount: own.filter(row => date(row) >= period.start && date(row) <= period.end).length,
    weekTarget: weekly.target, start: period.start, end: period.end };
}
