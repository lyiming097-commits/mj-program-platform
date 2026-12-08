import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { apiPost } from '@/api';

const snapshot = claim => ({ ...claim, items: claim.items.map(item => ({ ...item })) });
const signature = claim => JSON.stringify([claim?.recordId, claim?.revision, claim?.currentNodeId, claim?.submissionRound,
  claim?.items.map(item => [String(item.id), item.reviewItemVersion])]);

// Use the same versioned, idempotent endpoint as deletion from one item's detail.
export function useApprovalBulkDeletion(claim, allowed, onSaved) {
  const open = ref(false), busy = ref(false), error = ref(''), message = ref('');
  const remaining = ref([]), total = ref(0), stale = ref(false);
  const done = computed(() => total.value - remaining.value.length);
  let expected, attempt, disposed = false, generation = 0;
  function blocked() {
    if (!allowed.value || stale.value) return '单据或编辑权限已变化，请取消后重新打开单据核对。';
    if (claim.value?.approvalItemDeleteSupported !== true) return '删除费用功能尚未启用，请更新服务后重试。';
    if (signature(claim.value) !== signature(expected)) return '费用或审批节点已变化，本次未继续删除，请重新打开单据核对。';
    if (remaining.value.length >= expected.items.length) return '报销单至少需要保留一条费用，请取消后调整勾选。';
    return '';
  }
  function start(items) {
    if (busy.value || !items.length || !allowed.value) return;
    expected = snapshot(claim.value); attempt = null; stale.value = false;
    remaining.value = [...new Set(items.map(item => String(item.id)))]; total.value = remaining.value.length;
    message.value = ''; open.value = true;
    error.value = blocked();
  }
  function cancel() {
    if (busy.value) return;
    open.value = false; error.value = ''; remaining.value = []; attempt = null;
  }
  async function confirm() {
    if (!open.value || busy.value) return;
    error.value = blocked();
    if (error.value) return;
    const currentGeneration = generation;
    busy.value = true;
    try {
      while (remaining.value.length) {
        const reason = blocked();
        if (reason) throw new Error(reason);
        const itemId = remaining.value[0], current = expected;
        const item = current.items.find(row => String(row.id) === itemId);
        if (!item) throw new Error('所选费用已变化，请重新打开单据核对。');
        if (!attempt) attempt = { revision: current.revision, nodeId: current.currentNodeId, submissionRound: current.submissionRound,
          itemVersion: item.reviewItemVersion, operationKey: crypto.randomUUID() };
        const result = await apiPost(`/api/maijie-expense/approvals/${current.recordId}/items/${itemId}/delete`, attempt);
        if (disposed || generation !== currentGeneration) return;
        const next = result?.item;
        if (signature(claim.value) !== signature(current) || !allowed.value
          || !result?.ok || next?.recordId !== current.recordId || !Array.isArray(next.items)
          || next.revision !== current.revision + 1 || next.currentNodeId !== current.currentNodeId || next.submissionRound !== current.submissionRound
          || next.items.length !== current.items.length - 1 || next.items.some(row => String(row.id) === itemId)
          || current.items.some(row => String(row.id) !== itemId && next.items.find(saved => String(saved.id) === String(row.id))?.reviewItemVersion !== row.reviewItemVersion)) {
          stale.value = true;
          throw new Error('删除结果或单据已变化，请取消后重新打开单据核对，勿重复删除。');
        }
        expected = snapshot(next); remaining.value = remaining.value.slice(1); attempt = null;
        await onSaved(next);
        await nextTick();
      }
      message.value = `已删除 ${total.value} 条费用，金额已重新汇总。`;
      open.value = false;
    } catch (reason) {
      if (!disposed && generation === currentGeneration) {
        if ([403, 409].includes(reason.status)) stale.value = true;
        error.value = `已确认删除 ${done.value} 条，另有 ${remaining.value.length} 条待确认。${reason.message || '删除失败，请重试。'}`;
      }
    } finally { if (!disposed) busy.value = false; }
  }
  watch(() => claim.value?.recordId, () => { generation++; open.value = false; remaining.value = []; attempt = null; });
  onBeforeUnmount(() => { disposed = true; generation++; });
  return { open, busy, error, message, total, done, start, cancel, confirm };
}
