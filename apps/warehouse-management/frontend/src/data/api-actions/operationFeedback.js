let operationSequence = 0;

export const idleOperationState = () => ({ operation: null, refreshRequired: false, refreshError: '' });

export function beginOperation(state, phase) {
  state.operation = { id: ++operationSequence, phase };
}

export async function trackExternalRefresh(context, requests, scope, read) {
  const generation = context.getGeneration();
  const active = () => generation === context.getGeneration();
  try {
    const result = await read(requests, scope);
    if (active() && context.pendingRefresh?.external && context.pendingRefresh.scope.response === scope.response) {
      context.pendingRefresh = null;
      context.state.refreshRequired = false;
      context.state.refreshError = '';
    }
    return result;
  } catch (error) {
    if (active()) {
      context.state.refreshRequired = true;
      context.state.refreshError = error.message || '刷新失败';
      context.pendingRefresh = { scope, active, external: true };
    }
    throw error;
  }
}

export async function refreshOperation(context, scope) {
  const requests = new Map();
  const results = await Promise.allSettled([
    Promise.resolve().then(() => context.load(undefined, requests, scope)),
    ...(context.afterMutation ? [Promise.resolve().then(() => context.afterMutation(requests, scope))] : []),
  ]);
  const failure = results.find(result => result.status === 'rejected');
  if (failure) throw failure.reason;
}

// Recovery only repeats reads; the successful command is never invoked again.
export async function reloadOperationData(context) {
  const { state } = context;
  const pending = context.pendingRefresh;
  if (!pending || !state.refreshRequired) return { ok: true };
  if (state.workingCount > 0) return { ok: false, code: 'OPERATION_BUSY', message: '正在刷新，请稍候' };
  if (!pending.active()) return { ok: false, code: 'SESSION_CHANGED', message: '公司或登录身份已变化，请重新加载' };
  state.workingCount++;
  beginOperation(state, 'refreshing');
  try {
    await refreshOperation(context, pending.scope);
    if (!pending.active()) return { ok: false, code: 'SESSION_CHANGED', message: '公司或登录身份已变化，请重新加载' };
    state.refreshRequired = false;
    state.refreshError = '';
    context.pendingRefresh = null;
    if (pending.scope.response?._key) for (const [fingerprint, key] of context.pendingKeys) {
      if (key === pending.scope.response._key) context.pendingKeys.delete(fingerprint);
    }
    return { ok: true, message: '数据已更新' };
  } catch (error) {
    if (pending.active()) state.refreshError = error.message || '刷新失败，请重试';
    return { ok: false, code: 'REFRESH_FAILED', message: error.message };
  } finally {
    if (pending.active()) { state.workingCount--; state.operation = null; }
  }
}
