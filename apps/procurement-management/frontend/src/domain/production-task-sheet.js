export function sheetDraft(context, sheet) {
  return {
    expectedVersion: sheet?.version || context.taskVersion,
    documentDate: sheet?.documentDate || '',
    contractName: sheet?.contractName ?? context.contractName,
    orderNumber: sheet?.orderNumber ?? context.orderNumber,
    leaderUserId: sheet?.leaderUserId || '', compilerUserId: sheet?.compilerUserId || '',
    taskType: sheet?.taskType || 'standard', purposes: [...(sheet?.purposes || ['发货生产'])],
    notes: sheet?.notes || '',
    lines: sheet?.lines.map(line => ({...line})) || [],
  };
}

export function sheetInput(draft, context, operationId) {
  return {
    ...draft, operationId, ledgerId: context.ledgerId, taskId: context.taskId, workshop: context.workshop,
    ...(context.selectionOnly ? {selectionOnly: true} : {}),
    lines: draft.lines.map(line => ({productionLineId: line.productionLineId,
      levelPath: line.levelPath || '', arrivalDate: line.arrivalDate || null,
      dueDate: line.dueDate, remark: line.remark || ''})),
  };
}

export function sheetCandidates(context, draft) {
  const rows = new Map((context.lines || []).map(line => [line.productionLineId, line]));
  for (const line of draft.lines) if (!rows.has(line.productionLineId)) rows.set(line.productionLineId, line);
  return [...rows.values()];
}
