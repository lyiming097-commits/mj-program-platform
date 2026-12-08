import { computed, onScopeDispose, ref, watch } from "vue";
import { loginSessionIdentityKey } from "@platform-ui/session-keepalive.js";
import { loadLoginSession, LOGIN_SESSION_CHANGE_EVENT } from "../session.js";
import { useProcurementBusiness } from "./procurement-business.js";
import { useProcurementToast } from "./useProcurementToast.js";
import { createSupplierRelationsGateway } from "../data/supplier-relations-gateway.js";

const emptyRecords = () => ({ orders: [], invoices: [], payments: [], paymentRequests: [], expenses: [], pendingModules: [] });

export function useSupplierRelationsWorkspace(route = () => ({}), options = {}) {
  const business = useProcurementBusiness();
  const feedback = useProcurementToast();
  const gateway = createSupplierRelationsGateway();
  const detailsLoading = ref(false), detailsError = ref("");
  const saving = ref(false);
  const overview = ref(null), orders = ref([]), records = ref(emptyRecords()), agreements = ref([]);
  const selectedSupplierId = ref("");
  const sessionIdentity = ref(loginSessionIdentityKey(loadLoginSession()));
  const updateIdentity = () => { sessionIdentity.value = loginSessionIdentityKey(loadLoginSession()); };
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, updateIdentity);
  const identity = computed(() => JSON.stringify([sessionIdentity.value, business.state.value?.context?.userId]));
  const account = computed(() => business.state.value?.context?.account || "");
  const ledgerId = computed(() => account.value && account.value !== "all" ? account.value : "");
  const selectedSupplier = computed(() => {
    if (!overview.value?.supplier) return null;
    const supplier = overview.value.supplier;
    const effective = overview.value.settlementDefault?.effective || {};
    return { ...supplier, supplierId: supplier.id, settlementMethod: effective.settlementMethod || effective.settlementTerms || '' };
  });
  const params = () => ({ startDate: route().startDate || "", endDate: route().endDate || "" });
  const requestKey = computed(() => JSON.stringify([identity.value, params()]));
  let detailFlight = null, detailKey = "", disposed = false;

  function clearDetails() {
    overview.value = null; orders.value = []; records.value = emptyRecords(); agreements.value = [];
    detailKey = ""; detailsError.value = "";
  }
  function cancelDetails() {
    detailFlight?.controller.abort(); detailFlight = null; detailsLoading.value = false;
  }
  function reset() {
    cancelDetails(); clearDetails(); selectedSupplierId.value = "";
  }
  function readDetails(key, supplier, query) {
    if (detailFlight?.key === key) return detailFlight.promise;
    if (detailKey === key) return Promise.resolve();
    cancelDetails(); clearDetails(); detailsLoading.value = true;
    const flight = { key, controller: new AbortController() };
    detailFlight = flight;
    flight.promise = (async () => {
      try {
        const options = { signal: flight.controller.signal };
        const [nextOverview, nextOrders, nextRecords, nextAgreements] = await Promise.all([
          gateway.overview(supplier, query, options), gateway.orders(supplier, query, options),
          gateway.records(supplier, query, options),
          gateway.agreements({ supplierId: supplier }, options),
        ]);
        if (disposed || detailFlight !== flight || flight.controller.signal.aborted) return;
        overview.value = nextOverview.item || nextOverview;
        orders.value = nextOrders.item?.items || nextOrders.items || [];
        records.value = nextRecords.item || nextRecords;
        agreements.value = nextAgreements.item?.items || nextAgreements.items || [];
        detailKey = key;
      } catch (reason) {
        if (detailFlight === flight && reason?.name !== "AbortError") detailsError.value = reason?.message || "供应商详情加载失败";
        flight.controller.abort();
      } finally {
        if (detailFlight === flight) { detailFlight = null; detailsLoading.value = false; }
      }
    })();
    return flight.promise;
  }
  async function sync(nextSupplierId = route().supplier || "") {
    if (disposed || business.ready?.value === false) return;
    const requested = String(nextSupplierId || "");
    if (requested !== selectedSupplierId.value) { cancelDetails(); clearDetails(); }
    selectedSupplierId.value = requested;
    if (!requested) { cancelDetails(); clearDetails(); return; }
    await readDetails(JSON.stringify([requestKey.value, requested]), requested, params());
  }
  async function reload(nextSupplierId = selectedSupplierId.value) {
    cancelDetails(); clearDetails();
    return sync(nextSupplierId);
  }
  function retryDetails() { detailKey = ""; return sync(selectedSupplierId.value); }
  async function run(action) {
    if (saving.value) return;
    saving.value = true;
    const startedIdentity = identity.value;
    try {
      const result = await action();
      if (!disposed && startedIdentity === identity.value) await reload(selectedSupplierId.value);
      if (!disposed && startedIdentity === identity.value) options.saved?.();
      feedback.success("已保存至服务器");
      return result;
    } catch (reason) {
      feedback.error(reason?.message || "保存失败"); throw reason;
    } finally { saving.value = false; }
  }

  watch([identity, () => business.ready?.value], reset, { flush: "sync" });
  watch([requestKey, () => business.ready?.value, () => route().supplier || ""], () => { void sync(); }, { immediate: true });
  onScopeDispose(() => { disposed = true; reset(); window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, updateIdentity); });
  return { account, ledgerId, overview, orders, records, agreements, selectedSupplierId, selectedSupplier,
    detailsLoading, detailsError, loading: detailsLoading, saving, error: detailsError, gateway, reload, retryDetails, run,
    shared: computed(() => overview.value?.capabilities?.sharedSupplierRelations === 1) };
}
