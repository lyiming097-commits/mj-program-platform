import { computed, reactive, readonly } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";

const state = reactive({
  role: "",
  availableRoles: [],
  dashboard: null,
  orders: [],
  total: 0,
  selectedOrder: null,
  filters: { stage: "", step: "", q: "", sales: "", owner: "" },
  loading: false,
  detailLoading: false,
  mutating: false,
  error: "",
  detailError: "",
  mutationError: "",
});

// A user can switch stage tabs or refine a search before the previous
// request returns. Keep late responses from replacing the newest view.
let ordersRequestSequence = 0;
let detailRequestSequence = 0;
let mutationPromise = null;

async function loadDashboard() {
  // The backend derives scope from the authenticated session.  Do not send a
  // browser-controlled role value that could narrow or masquerade as a view.
  state.dashboard = await productionOrderApi.dashboard();
}

async function loadOrders(extra = {}) {
  const sequence = ++ordersRequestSequence;
  state.loading = true;
  state.error = "";
  try {
    const response = await productionOrderApi.orders({ pageSize: 100, ...state.filters, ...extra });
    if (sequence !== ordersRequestSequence) return response;
    state.orders = response.items || [];
    state.total = response.total || 0;
    return response;
  } catch (reason) {
    if (sequence !== ordersRequestSequence) return null;
    state.error = reason instanceof Error ? reason.message : "订单加载失败";
    throw reason;
  } finally {
    if (sequence === ordersRequestSequence) state.loading = false;
  }
}

async function refresh() {
  await Promise.all([loadDashboard(), loadOrders()]);
}

async function selectOrder(orderNo, extra = {}) {
  const sequence = ++detailRequestSequence;
  state.detailLoading = true;
  state.detailError = "";
  try {
    const response = await productionOrderApi.order(orderNo, extra);
    // A newer selection or a closed drawer owns the visible state. Returning a
    // stale item would make the older click look successful to its caller even
    // though that record was deliberately not selected.
    if (sequence !== detailRequestSequence) return null;
    state.selectedOrder = response.item;
    return response.item;
  } catch (reason) {
    if (sequence !== detailRequestSequence) return null;
    state.detailError = reason instanceof Error ? reason.message : "订单详情加载失败";
    throw reason;
  } finally {
    if (sequence === detailRequestSequence) state.detailLoading = false;
  }
}

function closeOrder() {
  detailRequestSequence += 1;
  state.detailLoading = false;
  state.detailError = "";
  state.selectedOrder = null;
}

function mutate(action, { refreshList = true, refreshDetail = true } = {}) {
  // All order write actions share this store. Reuse the in-flight promise so a
  // double click cannot create two server mutations before Vue has repainted
  // the disabled state of the originating button.
  if (mutationPromise) return mutationPromise;

  state.mutating = true;
  state.mutationError = "";
  const selectedNo = state.selectedOrder?.orderNo;
  let request;
  request = Promise.resolve().then(async () => {
    try {
      let result;
      try {
        result = await action();
      } catch (reason) {
        state.mutationError = reason instanceof Error ? reason.message : "操作失败";
        throw reason;
      }

      // A completed write and a failed follow-up read are different outcomes.
      // Keep refresh errors on their list/detail surfaces so users do not retry
      // a mutation that the server has already committed.
      const refreshTasks = [];
      if (refreshList) refreshTasks.push(loadDashboard(), loadOrders());
      if (refreshDetail && selectedNo) refreshTasks.push(selectOrder(selectedNo));
      if (refreshTasks.length) await Promise.allSettled(refreshTasks);
      return result;
    } finally {
      if (mutationPromise === request) mutationPromise = null;
      state.mutating = false;
    }
  });
  mutationPromise = request;
  return request;
}

async function setRole(role) {
  if (!state.availableRoles.includes(role)) return;
  state.role = role;
  state.selectedOrder = null;
  await refresh();
}

function setAvailableRoles(roles = []) {
  const allowed = ["sales", "handler", "production", "finance", "manager"];
  state.availableRoles = allowed.filter((role) => roles.includes(role));
  // Keep a deterministic presentation role for components that need to choose
  // labels/actions. Authorization itself remains server-side and uses all
  // roles assigned to the authenticated identity.
  state.role = ["manager", "finance", "production", "handler", "sales"].find(
    (role) => state.availableRoles.includes(role),
  ) || state.availableRoles[0] || "";
}

export function useProductionOrderStore() {
  return {
    state: readonly(state),
    mutable: state,
    isEmpty: computed(() => !state.loading && state.orders.length === 0),
    loadDashboard,
    loadOrders,
    refresh,
    selectOrder,
    closeOrder,
    mutate,
    setRole,
    setAvailableRoles,
  };
}
