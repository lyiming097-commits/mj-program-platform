function clockSeconds(value) {
  const match = /^(\d{2}):(\d{2})(?::(\d{2}))?$/.exec(String(value || ''));
  if (!match) return null;
  const [, hours, minutes, seconds = '0'] = match;
  if (Number(hours) > 23 || Number(minutes) > 59 || Number(seconds) > 59) return null;
  return Number(hours) * 3600 + Number(minutes) * 60 + Number(seconds);
}

export function attendanceClockSpanText(item) {
  if (!item) return '';
  let seconds = item.elapsedSeconds == null ? NaN : Number(item.elapsedSeconds);
  if (!Number.isFinite(seconds)) {
    const start = clockSeconds(item.startTime), end = clockSeconds(item.endTime);
    seconds = start != null && end != null && end >= start ? end - start : Number(item.hours) * 3600;
  }
  if (!Number.isFinite(seconds)) return '—';
  // Keep a duration just below nine hours visibly below the nine-hour threshold.
  return `${Math.floor(Math.max(0, seconds) / 36) / 100}h`;
}
