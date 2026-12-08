// Monday-first month grid. Adjacent dates belong to complete weeks, while
// whole-month totals and attendance targets still use the selected month.
export function monthCalendarWeeks(year, monthIndex) {
  const first = new Date(year, monthIndex, 1);
  const offset = (first.getDay() + 6) % 7;
  const days = new Date(year, monthIndex + 1, 0).getDate();
  const cells = Math.ceil((offset + days) / 7) * 7;
  const weeks = [];
  for (let index = 0; index < cells; index += 7) {
    weeks.push(Array.from({ length: 7 }, (_, column) => {
      const date = new Date(year, monthIndex, index + column - offset + 1);
      return {
        day: date.getDate(),
        inMonth: date.getFullYear() === year && date.getMonth() === monthIndex,
        date: `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`,
      };
    }));
  }
  return weeks;
}

export function monthCalendarMonths(year, monthIndex) {
  return [...new Set(monthCalendarWeeks(year, monthIndex).flat().map(cell => cell.date.slice(0, 7)))];
}

// Weekly totals reset at the selected week. Adjacent calendar cells remain
// visible but never enter this month's visits or target allocation.
export function monthVisitRange(year, monthIndex, selectedWeek = 0) {
  const weeks = monthCalendarWeeks(year, monthIndex);
  const dates = weeks.flat().filter(cell => cell.inMonth).map(cell => cell.date);
  const weekDates = weeks[selectedWeek - 1]?.filter(cell => cell.inMonth).map(cell => cell.date) || dates;
  return { start: weekDates[0], end: weekDates.at(-1), dates };
}

export function weeklyVisitTarget(monthlyTarget, completedBeforeWeek, dates, restDays, startDate, endDate) {
  const rest = new Set(restDays);
  const remainingDays = dates.filter(date => date >= startDate && !rest.has(date));
  const weekDays = remainingDays.filter(date => date <= endDate).length;
  const remainingVisits = Math.max(0, monthlyTarget - completedBeforeWeek);
  // Only visits before this week reduce its target. Round once at the end,
  // preserving the fractional daily average and the final week's remainder.
  return { target: remainingDays.length ? Math.ceil(remainingVisits * weekDays / remainingDays.length) : 0,
    remainingVisits, remainingDays: remainingDays.length, weekDays };
}

// ISO week numbering: Monday through Sunday; the first week contains January 4.
// UTC arithmetic keeps the number stable across browser time zones and DST.
export function calendarYearWeek(dateText) {
  const [year, month, day] = dateText.split('-').map(Number);
  const thursday = new Date(Date.UTC(year, month - 1, day));
  thursday.setUTCDate(thursday.getUTCDate() + 4 - (thursday.getUTCDay() || 7));
  const weekYear = thursday.getUTCFullYear();
  const week = Math.ceil(((thursday.getTime() - Date.UTC(weekYear, 0, 1)) / 86400000 + 1) / 7);
  return { year: weekYear, week };
}

// 0 means the whole month; a current-month view opens on today's week.
export function currentMonthCalendarWeek(year, monthIndex, today = new Date()) {
  if (today.getFullYear() !== year || today.getMonth() !== monthIndex) return 0;
  return monthCalendarWeeks(year, monthIndex).findIndex(week => (
    week.some(cell => cell.inMonth && cell.day === today.getDate())
  )) + 1;
}
