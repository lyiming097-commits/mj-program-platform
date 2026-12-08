import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { useWarehouseStore } from '@/data/warehouseStore.js';
import { useWarehouseToast } from '@/composables/useWarehouseToast.js';
import { useWarehouseConfirm } from '@/composables/useWarehouseConfirm.js';

export function useProcurementConnection(props, emit) {
  const { state, actions, queries } = useWarehouseStore();
  const feedback = useWarehouseToast();
  const confirmation = useWarehouseConfirm();
  const loading = ref(false), busy = ref(false), error = ref('');
  const rows = ref([]), ledgers = ref([]), warehouses = ref([]);
  const snapshot = ref(''), loaded = ref(false), readFailed = ref(false);
  const draft = reactive({ ledgerId: '', warehouseIds: [], expectedVersion: '0' });
  const concrete = computed(() => Boolean(state.meta.companyId && state.meta.companyId !== 'all'));
  const current = computed(() => rows.value.find(row => String(row.companyId) === String(state.meta.companyId)));
  const dirty = computed(() => snapshot.value !== '' && JSON.stringify(draft) !== snapshot.value);
  const saveRequired = computed(() => dirty.value || current.value?.enabled === false);
  const inputError = computed(() => !draft.ledgerId ? '请选择真实采购账套'
    : !ledgers.value.some(row => row.enabled && String(row.id) === String(draft.ledgerId)) ? '采购账套已停用或不可用，请重新选择'
    : !warehouses.value.length ? '当前公司没有有效仓库，请先维护仓库'
    : !draft.warehouseIds.length ? '请选择至少一个允许收货仓库'
      : draft.warehouseIds.some(id => !warehouses.value.some(row => String(row.id) === String(id)))
        ? '允许收货仓库存在不可用项，请移除后重新选择' : '');
  const disabledReason = computed(() => !concrete.value ? '全部公司仅供查看，请先选择具体公司'
    : !props.canManage ? '需要应用管理员权限'
      : props.suspended ? '请先处理当前确认'
        : busy.value ? '正在处理采购对接设置'
          : loading.value ? '正在加载采购对接设置'
            : readFailed.value || state.refreshRequired ? '采购对接数据尚未更新，请重新加载' : '');
  let ticket = 0, disposed = false;
  const active = scope => !disposed && scope === state.meta.companyId;

  watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
  watch(busy, value => emit('busy-change', value), { flush: 'sync' });

  function reset() {
    Object.assign(draft, {
      ledgerId: current.value?.ledgerId || '',
      warehouseIds: (current.value?.warehouseIds || []).map(String),
      expectedVersion: current.value?.version || '0',
    });
    snapshot.value = JSON.stringify(draft);
    emit('dirty-change', false);
  }

  async function load() {
    if (disposed) return false;
    const request = ++ticket, scope = state.meta.companyId;
    const isCurrent = () => request === ticket && active(scope);
    loading.value = true;
    error.value = '';
    try {
      const result = await queries.options('integrations/procurement/');
      if (!isCurrent()) return false;
      let candidates = [], allowed = [];
      if (concrete.value && props.canManage) {
        const choices = await Promise.all([
          queries.options('integrations/procurement/ledgers'),
          queries.exportAll('master-data/warehouses', { status: '在用' }),
        ]);
        if (!isCurrent()) return false;
        candidates = choices[0].items || [];
        allowed = choices[1];
      }
      rows.value = result.items || [];
      ledgers.value = candidates;
      warehouses.value = allowed;
      loaded.value = true;
      readFailed.value = false;
      reset();
      return true;
    } catch (reason) {
      if (isCurrent()) {
        readFailed.value = true;
        error.value = reason.message || '采购对接加载失败，已有配置保留';
      }
      return false;
    } finally {
      if (isCurrent()) loading.value = false;
    }
  }

  async function reload() {
    if (disposed || busy.value || loading.value) return;
    if (state.refreshRequired) {
      busy.value = true;
      try {
        const result = await actions.reloadData();
        if (!result.ok) { error.value = result.message || '刷新失败，请重新加载'; return; }
      } finally { busy.value = false; }
    }
    await load();
  }

  async function perform(retry = false) {
    if (disabledReason.value) return;
    if (retry ? !current.value?.enabled || dirty.value : !saveRequired.value) return;
    if (!retry && inputError.value) { feedback.warning(inputError.value); return; }
    const scope = state.meta.companyId;
    busy.value = true;
    try {
      const accepted = await confirmation.request({
        title: retry ? '确认重试采购同步吗？' : '确认保存采购绑定吗？',
        message: retry ? '确认后将把当前采购来源加入后台重试队列。' : '确认后将保存当前公司与采购账套、仓库范围的绑定，并启用采购对接。',
        confirmText: retry ? '确认重试' : '确认保存',
      });
      if (!accepted || !active(scope)) return;
      error.value = '';
      const result = await (retry ? actions.retryProcurement() : actions.saveProcurementConnection({ ...draft, warehouseIds: [...draft.warehouseIds] }));
      if (!active(scope)) return;
      if (!result.ok) { error.value = result.message; return; }
      snapshot.value = JSON.stringify(draft);
      if (result.refreshRequired) {
        readFailed.value = true;
        error.value = result.message;
        return;
      }
      if (await load()) feedback.success(retry ? '已加入后台重试队列' : '采购绑定已保存并启用，后台将同步来源');
      else if (active(scope)) error.value = `操作已成功，但采购对接状态刷新失败，请重新加载：${error.value}`;
    } catch (reason) {
      if (active(scope)) error.value = reason.message || '采购对接操作失败';
    } finally {
      if (active(scope)) busy.value = false;
      confirmation.release();
    }
  }

  watch(() => [state.meta.companyId, props.canManage], () => {
    rows.value = [];
    snapshot.value = '';
    loaded.value = false;
    void load();
  }, { immediate: true });
  onBeforeUnmount(() => {
    disposed = true;
    ticket++;
    emit('dirty-change', false);
    emit('busy-change', false);
  });

  return { loading, busy, error, rows, ledgers, warehouses, draft, concrete, current, dirty, saveRequired,
    inputError, disabledReason, loaded, reset, reload, perform };
}
