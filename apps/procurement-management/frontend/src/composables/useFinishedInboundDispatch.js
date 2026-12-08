import { moneyInputText } from '../domain/money.js';
import { createValidationGate } from '../validation/validation-gate.js';
import { serverFieldErrors } from '../domain/form-validation.js';
import { computed, ref, watch, onBeforeUnmount, inject } from 'vue';
import { apiGet, apiPost } from '../api.js';
import { API } from '../data/server/common.js';
import { reservationBusyKey } from './reservation-busy.js';

export function useFinishedInboundDispatch(props, emit) {
  const validation = createValidationGate();
  const fieldErrors = ref({});
  const info = ref(null), busy = ref(false), error = ref(''), uncertain = ref(false);
  const draft = ref({ warehouseId: '', unitCost: '', zeroCostConfirmed: false, note: props.registration.note || '' });
  const baseline = ref(JSON.stringify(draft.value));
  const active = computed(() => ['queued', 'running', 'retry_wait'].includes(info.value?.dispatch?.status));
  const locked = computed(() => busy.value || uncertain.value || active.value || info.value?.dispatch?.status === 'succeeded');
  const dirty = computed(() => busy.value || uncertain.value || !locked.value && JSON.stringify(draft.value) !== baseline.value);
  const globalBusy = inject(reservationBusyKey, ref(false));
  let timer, stopped = false, submitted = null, initialized = false;
  watch(busy, value => { globalBusy.value = value; }, { flush: 'sync' });
  watch(dirty, value => emit('dirty-change', value), { flush: 'sync', immediate: true });
  const url = `${API}/tasks/${props.task.id}/preparations/${props.registration.id}/warehouse-dispatch`;
  async function refresh() {
    if (busy.value || stopped) return;
    busy.value = true; error.value = '';
    try {
      info.value = (await apiGet(url)).item;
      const dispatch = info.value.dispatch;
      if (dispatch) {
        uncertain.value = false; submitted = null;
        if (dispatch.status !== 'failed' || !initialized) {
          draft.value = { ...draft.value, ...dispatch.payload, unitCost: moneyInputText(dispatch.payload.unitCost), note: dispatch.inputNote || '' };
          baseline.value = JSON.stringify(draft.value);
        }
        emit('reload');
      }
      initialized = true;
      if (!draft.value.warehouseId && info.value.options?.warehouses.length === 1) {
        draft.value.warehouseId = info.value.options.warehouses[0].id;
        baseline.value = JSON.stringify(draft.value);
      }
    } catch (cause) { error.value = cause.message || '仓储下推信息读取失败'; }
    finally {
      busy.value = false;
      clearTimeout(timer);
      if (!stopped && active.value) timer = setTimeout(refresh, 1500);
    }
  }
  async function submit() {
    if (!uncertain.value && !validation.validate()) return;
    if (busy.value || active.value || info.value?.dispatch?.status === 'succeeded' || !info.value) return;
    submitted ||= { operationId: crypto.randomUUID(), expectedVersion: info.value.taskVersion,
      registrationVersion: info.value.registrationVersion, ...draft.value };
    busy.value = true; error.value = '';
    try {
      const dispatch = (await apiPost(url, submitted)).item;
      info.value = { ...info.value, dispatch };
      uncertain.value = false; submitted = null;
      baseline.value = JSON.stringify(draft.value);
      emit('reload');
    } catch (cause) {fieldErrors.value=serverFieldErrors(cause);
      error.value = cause.message || '下推结果尚未确认，请使用原请求重试核对';
      uncertain.value = !cause.status || cause.status >= 500;
      if (!uncertain.value) submitted = null;
    } finally {
      busy.value = false;
      if (active.value) timer = setTimeout(refresh, 1500);
    }
  }
  function close() {
    if (busy.value) return;
    if (props.requestLeave) props.requestLeave(() => emit('close'));
    else emit('close');
  }
  onBeforeUnmount(() => { stopped = true; clearTimeout(timer); globalBusy.value = false; emit('dirty-change', false); });
  refresh();
  return {validation,fieldErrors, info, draft, busy, error, uncertain, locked, dirty, active, refresh, submit, close };
}
