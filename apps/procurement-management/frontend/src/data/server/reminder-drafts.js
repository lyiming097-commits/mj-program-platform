import { reminderTarget } from '../reminders-gateway.js';

export function reminderDraft(form, state) {
  if (form.kind === 'completeUrge') return {
    reminder:form.reminder, expectedVersion:form.reminder.version,
    operationId:crypto.randomUUID(), note:'',
  };
  const purchase = state.purchases.find(row => row.id === form.purchaseId);
  return {
    ...(form.reminder ? reminderTarget(form.reminder) : form.taskId ? {taskId:form.taskId} : {purchaseOrderId:form.purchaseOrderId || purchase?.server.id}),
    nodeKey:form.reminder?.nodeKey || form.nodeId?.split(':')[0] || (form.taskId ? 'purchase' : 'order'),
    operationId:crypto.randomUUID(), recipientUserId:'', content:'', dueDate:'', files:[],
  };
}
