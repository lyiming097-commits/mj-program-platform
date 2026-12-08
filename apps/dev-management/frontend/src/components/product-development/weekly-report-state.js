export function weeklyReportState(summary, clientNow = Date.now()) {
  if (!summary) return { status: 'unknown', label: '状态未知', overdue: false };
  const serverNow = Date.parse(summary.serverNow);
  const receivedAt = Number(summary.receivedAt || clientNow);
  const now = serverNow + Math.max(0, clientNow - receivedAt);
  if (!Number.isFinite(now) || now >= Date.parse(summary.nextWeekAt)) {
    return { status: 'unknown', label: '状态更新中', overdue: false };
  }
  const status = summary.submittedAt ? 'submitted' : summary.required && now >= Date.parse(summary.deadline)
    ? 'overdue' : summary.required ? 'pending' : 'not_required';
  return { status, overdue: status === 'overdue', label: {
    submitted: summary.late ? '已补交' : '已提交', overdue: '未完成', pending: '待提交', not_required: '本周无需提交',
  }[status] };
}
export function nextWeeklySyncAt(summary, clientNow = Date.now()) {
  let next = clientNow + 60_000;
  const anchor = Number(summary?.receivedAt || clientNow);
  const serverNow = Date.parse(summary?.serverNow);
  for (const value of [summary?.deadline, summary?.nextWeekAt]) {
    const boundary = Date.parse(value) - serverNow + anchor;
    if (boundary > clientNow) next = Math.min(next, boundary);
  }
  return next;
}
export function reportWeekOptions(firstWeek, currentWeek) {
  const rows = [];
  let day = new Date(`${currentWeek}T00:00:00Z`);
  const first = Date.parse(`${firstWeek}T00:00:00Z`);
  if (!Number.isFinite(day.getTime()) || !Number.isFinite(first)) return rows;
  while (day.getTime() >= first) {
    const value = day.toISOString().slice(0, 10);
    const end = new Date(day.getTime() + 6 * 86400000).toISOString().slice(0, 10);
    rows.push({ value, label: `${value} ～ ${end}${value === currentWeek ? '（本周）' : ''}` });
    day = new Date(day.getTime() - 7 * 86400000);
  }
  return rows;
}
export function weeklyTime(value) {
  if (!value) return '—';
  return new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(value));
}
export function weeklyAttachmentTypeAllowed(file) {
  return /\.(png|jpe?g|gif|webp|bmp|svg|avif|heic|mp4|webm|mov|avi|mkv|m4v|mpe?g|3gp|pdf|docx?|xlsx?|pptx?|txt|zip)$/i.test(file?.name || '');
}

export function receiveWeeklySummary(value) {
  return value ? { ...value, receivedAt: Date.now() } : null;
}
