export const TASK_OPERATION_HISTORY_LIMIT = 3;

export function emptyTaskOperationHistory() { return { undo: [], redo: [] }; }

export function rememberTaskOperation(history, action) {
  if (!action?.token) return emptyTaskOperationHistory();
  // A shared document response can be published once per affected map.
  if (history.undo.at(-1)?.token === action.token) return history;
  if (!action.token.startsWith("map:")) return { undo: [action], redo: [] };
  return { undo: [...history.undo, action].slice(-TASK_OPERATION_HISTORY_LIMIT), redo: [] };
}

export function completeTaskHistoryAction(history, direction, inverse, revision = inverse?.revision) {
  // An older API supports one undo only. Do not advertise an unavailable redo
  // or keep older tokens whose document versions it could not reconnect.
  if (!inverse?.token) return emptyTaskOperationHistory();
  const other = direction === "undo" ? "redo" : "undo";
  return {
    [direction]: history[direction].slice(0, -1).map(action => ({ ...action, revision })),
    [other]: inverse?.token
      ? [...history[other], inverse].slice(-TASK_OPERATION_HISTORY_LIMIT).map(action => ({ ...action, revision }))
      : history[other],
  };
}

export function taskHistoryContinuationTokens(history, direction) {
  const other = direction === "undo" ? "redo" : "undo";
  return [...history[direction].slice(0, -1), ...history[other]]
    .map(action => action.token).filter(token => token.startsWith("map:"));
}
