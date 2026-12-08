import { scopedTasks, purchaseRows, reviewStatus } from './selectors.js';
import { canReview } from './access.js';

export function inboxEntries(state, kind) {
  if (kind === 'purchase') return purchaseRows(state).filter(p => p.status === 'pending').map(p => ({
    id:p.id, title:`${p.number} · ${p.name}`,
    status:canReview(state) ? '待审批' : '无审批权限',
    by:p.approver, time:p.history?.[0]?.time, purchaseId:p.id,
  }));
  if (kind === 'intake') return scopedTasks(state).filter(t => !t.receivedAt).map(t => ({
    id:t.id, title:t.name,
    status:{pending:'待接单审批', returned:'已退回修改', approved:'审批通过 · 待接单'}[reviewStatus(t)],
    by:t.requester, time:t.date, taskId:t.id,
  }));
  return [];
}
