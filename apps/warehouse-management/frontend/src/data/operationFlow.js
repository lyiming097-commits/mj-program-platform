export function transferNextAction(row, {ignoreScope=false}={}) {
  if (!row) return null;
  const steps = row.workflowVersion >= 2 ? {
    待审核: ["approve", "审核通过"], 待备货: ["prepare", "备货完成"],
    待发出: ["dispatch", "确认发出"], 运输中: ["arrive", "登记到达"],
    待接收确认: ["receive", "确认接收"],
  } : {待审核: ["dispatch", "审核发出"], 运输中: ["receive", "确认接收"]};
  const step = steps[row.status];
  return step && (ignoreScope || !Array.isArray(row.availableActions) || row.availableActions.includes(step[0])) ? {action: step[0], label: step[1]} : null;
}
