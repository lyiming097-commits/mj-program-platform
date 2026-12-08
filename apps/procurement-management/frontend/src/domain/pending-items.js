export const pendingPositionKey = identity => `procurement-pending-position:${identity}`;
export const PENDING_BUTTON_SIZE = 48;
export const PENDING_BUTTON_INSET = 24;
const PENDING_BUTTON_BOTTOM_INSET = 72;

export function pendingPosition(position, width, height) {
  const edge = 8, size = PENDING_BUTTON_SIZE;
  // Leave room for the workspace pagination when starting in the lower right.
  const fallback = { x: width - size - PENDING_BUTTON_INSET, y: height - size - PENDING_BUTTON_BOTTOM_INSET };
  return Object.fromEntries(['x', 'y'].map((axis, index) => [axis,
    Math.max(edge, Math.min((index ? height : width) - size - edge,
      Number.isFinite(position?.[axis]) ? position[axis] : fallback[axis]))]));
}

export function pendingIdentity(state, loginIdentity = '') {
  const access = state.server?.access || {};
  // Viewing a different ledger must not change a global, personal inbox.
  return JSON.stringify([loginIdentity, state.context?.userId, access.actorUserId,
    access.orgRevision, access.permissionsVersion, access.roles || state.context?.roles,
    access.capabilities, access.features?.floatingPendingInbox]);
}

export function pendingSummary(value) {
  if (!Number.isSafeInteger(value?.total) || value.total < 0 ||
      ['approval', 'finance', 'reminder'].some(key => !Number.isSafeInteger(value.counts?.[key]) || value.counts[key] < 0) ||
      Object.values(value.counts).reduce((a, b) => a+b, 0) !== value.total) throw new Error('待办数量返回无效，请重试');
  return { total: value.total, counts: value.counts };
}

// One app-local invalidation signal, shared by all existing write gateways.
const listeners = new Set();
export function invalidatePendingItems() { for (const listener of listeners) listener(); }
export function onPendingItemsChanged(listener) { listeners.add(listener); return () => listeners.delete(listener); }
