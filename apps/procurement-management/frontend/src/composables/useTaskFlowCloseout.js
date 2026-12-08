import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { useSettlementContext } from './useSettlementContext.js';
import { moneyText } from '../domain/money.js';

export function useTaskFlowCloseout(props, emit) {
  const data = computed(() => props.detail?.taskFlow?.closeout || {});
  const account = computed(() => props.detail?.task?.ledgerId || props.task.accountId);
  const writable = computed(() => props.writable && props.detail?.nodes.find(x => x.id === props.kind)?.capabilities?.canEdit
    && props.detail?.taskFlow?.archive?.status !== 'completed');
  const context = useSettlementContext({ state: () => props.state, account,
    scope: () => `${props.task.id}:${props.kind}`, writable, autoLoad: false });
  const { gateway, identity } = context;
  const editor = ref(null), operation = ref(null), cost = ref(null), record = ref(null);
  const form = ref(null), draft = ref({}), files = ref([]), busy = ref(false), dirty = ref(false), error = ref('');
  const refreshError = ref(''), notice = ref(''), refreshing = ref(false), formBaseline = ref('');
  let serial = 0, disposed = false, archiveObject = null, uploaded = 0;
  let opener = null, openerIdentity = '';
  const uploadIds = new Map();
  const current = (key, sequence = serial) => !disposed && key === identity.value && sequence === serial;
  const ws = reactive({ ...context, state: computed(() => props.state), account, fixedLedgerId: account, readOnly:computed(() => !writable.value),
    taskId: computed(() => props.task.id), kind: computed(() => ({ expense:'expenses', invoice:'invoices', payment:'sources' })[props.kind] || 'requests'),
    params: {}, current: { loading: false }, query: () => ({ ledgerId: account.value }), reload: refreshOnly,
    location: changes => { record.value = changes.record ? { id:changes.record, kind:changes.recordType } : null; } });
  const localDirty = computed(() => Boolean(form.value && (JSON.stringify(draft.value) !== formBaseline.value || files.value.length)));
  const covered = computed(() => Boolean(form.value || editor.value || operation.value || cost.value || record.value || busy.value));
  watch(() => dirty.value || localDirty.value || busy.value, value => emit('dirty-change', value), { immediate:true, flush:'sync' });
  watch(covered, value => emit('covered-change', value), { flush:'sync' });
  watch(covered, value => {
    if (!value) void nextTick(() => {
      if (!disposed && !covered.value && openerIdentity === identity.value && opener?.isConnected
          && (document.activeElement === document.body || opener.closest('.pm-disabled-hint')?.contains(document.activeElement))) opener.focus({ preventScroll:true });
    });
  }, { flush:'post' });
  watch(busy, value => emit('busy-change', value), { flush:'sync' });
  function clearEditor() { editor.value = null; cost.value = null; dirty.value = false; busy.value = false; }
  function clearOperation() { operation.value = null; dirty.value = false; busy.value = false; }
  function reset() { serial++; clearEditor(); clearOperation(); record.value = null; form.value = null; files.value = []; archiveObject = null; uploaded = 0; uploadIds.clear(); }
  function discard() { if (!busy.value) reset(); }
  function close() {
    if (busy.value) return;
    const action = () => { form.value = null; files.value = []; archiveObject = null; uploaded = 0; };
    if (props.requestLeave) props.requestLeave(action, { dirty:localDirty.value, discard:action }); else action();
  }
  function leave(action) {
    if (busy.value) return;
    if (props.requestLeave) props.requestLeave(action, { dirty:dirty.value || localDirty.value, discard:() => { reset(); action(); } }); else action();
  }
  function checkLedger(row) {
    if (props.detail?.task?.id && props.detail.task.id !== props.task.id) throw new Error('任务资料正在更新，请刷新核对后办理');
    if (!account.value || account.value === 'all') throw new Error('任务账套信息不完整，请刷新核对');
    if (row && row.ledgerId !== account.value) throw new Error('来源与当前任务的公司账套不一致，请刷新核对');
  }
  async function refreshOnly() {
    if (refreshing.value) return;
    const key = identity.value;
    refreshing.value = true; refreshError.value = ''; ws.current.loading = true;
    try {
      if (props.refresh) await props.refresh({ purchases:true }); else emit('reload');
    } catch (cause) {
      if (key === identity.value && !disposed) refreshError.value = `操作已保存；关联数据刷新失败：${cause.message}。请重试读取，无需再次提交。`;
    } finally { if (key === identity.value && !disposed) { refreshing.value = false; ws.current.loading = false; } }
  }
  function saved() { dirty.value = false; notice.value = '操作已保存'; void refreshOnly(); }
  async function run(action) {
    if (busy.value || !writable.value) return;
    const key = identity.value; busy.value = true; error.value = '';
    try { await action(); if (current(key)) saved(); }
    catch (cause) { if (current(key)) error.value = cause.message || '业务操作失败'; }
    finally { if (current(key)) busy.value = false; }
  }
  function open(type, target = {}, row = null) {
    opener = document.activeElement; openerIdentity = identity.value;
    leave(() => { void prepare(type, target, row); });
  }
  async function prepare(type, target, row) {
    const key = identity.value, sequence = ++serial;
    error.value = ''; notice.value = '';
    try {
      checkLedger();
      if (['archive','files'].includes(type)) {
        if (!writable.value) throw new Error('当前节点或任务状态不允许修改');
        archiveObject = null; uploaded = 0; uploadIds.clear(); files.value = [];
        form.value = { type, title:type === 'archive' ? '归档确认' : '补充归档附件' };
        draft.value = { operationId:crypto.randomUUID(), expectedVersion:props.detail.taskFlow.taskVersion, conclusion:'', confirmed:false };
        formBaseline.value = JSON.stringify(draft.value); return;
      }
      if (!context.supported.value || props.state.server?.access?.features?.taskNodeSettlementDialogs !== true) throw new Error('节点结算办理需要配套后端能力，请更新后重试');
      const readOnly = ['history','finance'].includes(type);
      if (!readOnly && !writable.value) throw new Error('当前节点或任务状态不允许修改');
      busy.value = true;
      await context.loadMetadata();
      if (!current(key, sequence)) return;
      if (context.metadata.error) throw new Error(context.metadata.error);
      if (type === 'expense') {
        if (!ws.purchaser) throw new Error('当前岗位不能登记或编辑辅费');
        if (row) { const value = (await gateway.detail('expenses', row.id)).item; if (!current(key, sequence)) return; checkLedger(value); }
        editor.value = { type:'expenses', seed:{ ...(row ? { id:row.id } : {}), ledgerId:account.value, taskId:props.task.id } };
      } else if (['payment','invoice','history'].includes(type)) {
        const sourceType = target.expense ? 'expense' : 'goods';
        const detail = (await gateway.source(sourceType, target.id)).item;
        if (!current(key, sequence)) return;
        const source = detail.source; checkLedger(source);
        if (type === 'history') { record.value = { kind:sourceType === 'expense' ? 'expenses' : 'sources', id:target.id }; return; }
        if (!ws.purchaser) throw new Error('当前岗位不能登记发票或申请付款');
        if (type === 'payment') editor.value = { type:'ticket', seed:{ sources:[{ ...source, sourceType }], kind:sourceType } };
        else editor.value = { type:'invoices', seed:{ ledgerId:account.value, issuerName:source.issuerName || source.supplierName || '',
          purpose:sourceType === 'expense' ? 'expense' : 'goods', businessCategory:sourceType === 'expense' ? 'expense' : source.kind === 'outsource' ? 'outsource' : 'purchase',
          allocations:[{ purchaseOrderId:sourceType === 'goods' ? source.id : null, expenseId:sourceType === 'expense' ? source.id : null,
            amount:moneyText(source.missingInvoice || '0'), number:source.number }] } };
      } else if (type === 'finance') {
        const value = (await gateway.detail('requests', row.id)).item;
        if (!current(key, sequence)) return; checkLedger(value); record.value = { kind:'requests', id:row.id };
      } else if (type === 'review' || type === 'void') {
        const kind = type === 'review' || target.kind === 'invoice' ? 'invoices' : 'expenses';
        const value = (await gateway.detail(kind, row.id)).item;
        if (!current(key, sequence)) return; checkLedger(value);
        if (!ws.finance) throw new Error('该操作需要财务岗位权限');
        operation.value = { type:type === 'review' ? 'review-invoice' : 'void', kind, row:value };
      } else throw new Error('此办理入口暂不支持，请刷新核对');
    } catch (cause) { if (current(key, sequence)) error.value = cause.message || '办理资料读取失败'; }
    finally { if (current(key, sequence)) busy.value = false; }
  }
  async function action(value) {
    if (busy.value) return;
    const key = identity.value, sequence = ++serial;
    busy.value = true; error.value = '';
    try {
      if (!writable.value) throw new Error('当前节点或任务状态不允许修改');
      let row = value.row;
      if (row?.id) { row = value.kind === 'sources' ? (await gateway.source('goods', row.id)).item.source : (await gateway.detail(value.kind, row.id)).item; if (!current(key, sequence)) return; checkLedger(row); }
      if (value.type === 'edit') editor.value = { type:value.kind, seed:{ ...row, taskId:props.task.id, associationOnly:value.associationOnly, section:value.seedSection } };
      else if (value.type === 'ticket') {
        const sources = [];
        for (const source of value.seed?.sources || []) {
          const type = value.seed.kind === 'expense' ? 'expense' : value.seed.kind === 'reimbursement' ? 'reimbursement' : 'goods';
          const detail = (await gateway.source(type, source.id)).item;
          if (!current(key, sequence)) return;
          checkLedger(detail.source); sources.push({ ...detail.source, sourceType:type });
        }
        editor.value = { type:'ticket', seed:{ ...value.seed, sources } };
      }
      else if (value.type === 'cost') cost.value = row;
      else operation.value = { ...value, row };
    } catch (cause) { if (current(key, sequence)) error.value = cause.message; }
    finally { if (current(key, sequence)) busy.value = false; }
  }
  async function submit() {
    if (busy.value || !writable.value || !form.value) return;
    const key = identity.value, type = form.value.type;
    busy.value = true; error.value = '';
    try {
      if (type === 'archive') {
        if (!draft.value.confirmed) throw new Error('请先核对采购、仓库、费用、发票、付款及退货物流资料');
        await props.command('archiveTask', { taskId:props.task.id, ...draft.value, status:'completed', archiveVersion:props.detail.nodes.find(x => x.id === 'archive')?.archiveVersion });
      } else {
        const archive = props.detail.nodes.find(x => x.id === 'archive');
        archiveObject ||= archive?.archiveId ? { id:archive.archiveId, version:archive.archiveVersion }
          : await props.command('archiveTask', { taskId:props.task.id, ...draft.value, status:'processing' });
        if (!current(key)) return;
        for (const file of files.value.slice(uploaded)) {
          if (!uploadIds.has(file)) uploadIds.set(file, crypto.randomUUID());
          await gateway.upload('task-archive', archiveObject.id, file, Number(archiveObject.version) + uploaded, uploadIds.get(file));
          if (!current(key)) return;
          uploaded++;
        }
      }
      if (current(key)) { form.value = null; files.value = []; saved(); }
    } catch (cause) { if (current(key)) error.value = (archiveObject ? '归档记录已保存；重试仅继续上传附件。' : '') + cause.message; }
    finally { if (current(key)) busy.value = false; }
  }
  watch(identity, () => { reset(); error.value = ''; refreshError.value = ''; notice.value = ''; refreshing.value = false; }, { flush:'sync' });
  function beforeUnload(event) { if (dirty.value || localDirty.value || busy.value) { event.preventDefault(); event.returnValue = ''; } }
  window.addEventListener('beforeunload', beforeUnload);
  onBeforeUnmount(() => { disposed = true; serial++; emit('busy-change', false); window.removeEventListener('beforeunload', beforeUnload); });
  return { data, ws, editor, operation, cost, record, form, draft, files, busy, dirty, error, notice, refreshError, refreshing,
    open, close, discard, clearEditor, clearOperation, submit, run, action, saved, refreshOnly };
}
