const activeStatuses = new Set(['pending', 'received', 'withdrawing']);

export function taskSheetStatus(sheet, editing = false) {
  if (editing) return '编制中';
  if (!sheet) return '生产任务单';
  const active = (sheet.dispatches || []).filter(row => activeStatuses.has(row.status));
  if (active.some(row => row.status === 'withdrawing')) return '撤回核验中';
  const used = new Set(active.flatMap(row => row.lineIds || []));
  if (used.size && used.size < sheet.lines.length) return '部分下发';
  if (active.length) return active.every(row => row.status === 'received') ? '已接收' : '下发中';
  if (sheet.status === 'issued') return '已下发';
  return '待下发';
}

export function pendingAssemblyLines(sheet) {
  if (!sheet || sheet.status !== 'draft') return [];
  return sheet.lines.filter(line => !activeStatuses.has(sheet.lineDispatches?.[line.id]?.status));
}
