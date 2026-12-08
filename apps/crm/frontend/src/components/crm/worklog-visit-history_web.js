const text = value => String(value ?? '').trim();

export function customerVisitDate(visit) {
  const date = text(visit?.startTime || visit?.sourceStartTime || visit?.date).slice(0, 10);
  return /^\d{4}-\d{2}-\d{2}$/.test(date) ? date : '';
}

// A customer's multiple check-ins on the same day are one visit, regardless
// of which log is being viewed. Keep every check-in under that date.
export function customerVisitDays(visits = []) {
  const byDate = new Map();
  for (const visit of visits) {
    if (!visit || visit.deleted || visit.deletedAt) continue;
    const date = customerVisitDate(visit);
    if (!date) continue;
    if (!byDate.has(date)) byDate.set(date, { date, items: [] });
    byDate.get(date).items.push(visit);
  }
  return [...byDate.values()].sort((a, b) => b.date.localeCompare(a.date)).map(day => ({
    ...day,
    items: [...day.items].sort((a, b) => text(b.startTime || b.sourceStartTime).localeCompare(text(a.startTime || a.sourceStartTime))),
  }));
}
