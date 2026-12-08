import { pendingReceiptIds } from './intake.js';

export function canUseBusiness(state) {
  const roles = state.server ? state.context.roles || [] : [state.context.role];
  return roles.some(role => ['admin', 'supervisor', 'purchaser'].includes(role));
}

export function canManageSettings(state) {
  return (state.context.roles || [state.context.role]).includes('admin');
}

export function canViewAllReserves(state) {
  return (state.context.roles || [state.context.role]).some(role => ['admin', 'supervisor'].includes(role));
}

export const canDemand = canUseBusiness;
export const canPurchase = canUseBusiness;
export const canEditPurchase = canUseBusiness;
export function canApprove(state) {
  const roles = state.context.roles || [state.context.role];
  const permitted = roles.some(role => ['admin', 'supervisor'].includes(role));
  const access = state.server?.access;
  return permitted && (Number(access?.permissionsVersion) >= 3 ? access.capabilities?.canApprove === true : true);
}

export const canReview = canApprove;
export const canOrderPurchase = canUseBusiness;

export function canReceiveTask(state, task) {
  return canUseBusiness(state) && (!state.server || pendingReceiptIds(task, state.context.userId).length > 0);
}

export function canRequestSourceChange(state, task) {
  return canUseBusiness(state) && !task.receivedAt && task.server?.status === 'pending_receive';
}

export function canUseFinance(state) {
  return state.server?.access?.capabilities?.canUseFinance === true;
}
export function canReadSettlement(state) {
  return canUseBusiness(state) || canUseFinance(state);
}
