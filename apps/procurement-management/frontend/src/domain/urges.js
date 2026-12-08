import { scopedTasks } from './selectors.js';
import { roleName } from './constants.js';

export function urgeLists(state, taskId = '', nodeId = 'purchase') {
  const actor = roleName(state.context.role);
  const all = scopedTasks(state).flatMap(task => (task.urges || []).map(ticket => ({ ...ticket, orderName: task.name })));
  const current = all.filter(ticket => ticket.orderId === taskId && ticket.stepId === nodeId);
  return {
    current: current.filter(ticket => ticket.status === 'open'),
    history: current.filter(ticket => ticket.status === 'done'),
    sent: all.filter(ticket => ticket.status === 'open' && ticket.from === actor),
    received: all.filter(ticket => ticket.status === 'open' && ticket.to === actor),
    done: all.filter(ticket => ticket.status === 'done' && (ticket.from === actor || ticket.to === actor)),
  };
}
