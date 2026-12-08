export const CUSTOMER_COMPLETION_TARGETS = [20, 40, 60, 80];
const HOUR = 60 * 60 * 1000;

// CRM's legacy timestamps have no timezone and are Beijing local time.
export function completionVisitTime(value) {
  const raw = String(value ?? '').trim().replace(' ', 'T');
  if (!/^\d{4}-\d{2}-\d{2}(T|$)/.test(raw)) return NaN;
  const [year, month, day] = raw.slice(0, 10).split('-').map(Number);
  const calendar = new Date(Date.UTC(year, month - 1, day));
  if (calendar.getUTCFullYear() !== year || calendar.getUTCMonth() !== month - 1 || calendar.getUTCDate() !== day) return NaN;
  const iso = raw.length === 10 ? `${raw}T00:00:00+08:00` : /(?:Z|[+-]\d{2}:?\d{2})$/i.test(raw) ? raw : `${raw}+08:00`;
  return Date.parse(iso);
}

export function evaluateCustomerCompletion(score, visits = [], now = Date.now()) {
  if (!Number.isFinite(score?.filled) || !Number.isFinite(score?.total) || score.total <= 0) return null;
  const dates = new Map();
  for (const visit of visits) {
    if (visit?.deleted || visit?.deletedAt) continue;
    const stamp = completionVisitTime(typeof visit === 'string' ? visit : visit?.startTime || visit?.sourceStartTime || visit?.date);
    if (!Number.isFinite(stamp) || stamp > now) continue;
    const day = new Date(stamp + 8 * HOUR).toISOString().slice(0, 10);
    dates.set(day, Math.min(dates.get(day) ?? stamp, stamp));
  }
  const times = [...dates.values()].sort((a, b) => a - b);
  const stages = times.slice(0, 4).map((stamp, index) => {
    const targetPercent = CUSTOMER_COMPLETION_TARGETS[index], due = stamp + 48 * HOUR;
    return { stage: index + 1, targetPercent, visitedAt: new Date(stamp).toISOString(), dueAt: new Date(due).toISOString(),
      status: score.filled * 100 >= score.total * targetPercent ? 'met' : now >= due ? 'overdue' : 'pending' };
  });
  const outstanding = stages.find(stage => stage.status !== 'met');
  const targetPercent = stages.at(-1)?.targetPercent || 0;
  return { visitCount: times.length, stage: stages.length, targetPercent, completeness: score, stages,
    status: outstanding?.status || (stages.length ? 'met' : 'unvisited'), dueAt: outstanding?.dueAt || '',
    dueTargetPercent: outstanding?.targetPercent || 0, requiredFieldCount: Math.ceil(score.total * targetPercent / 100),
    evaluatedAt: new Date(now).toISOString(), ruleVersion: 1 };
}

export function completionDueLabel(value) {
  const stamp = completionVisitTime(value);
  return Number.isFinite(stamp) ? new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit',
    day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(stamp) : '—';
}
