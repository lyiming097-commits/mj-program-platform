<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Banknote,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  Download,
  ExternalLink,
  Eye,
  FileImage,
  FileText,
  Plus,
  Play,
  Power,
  RefreshCcw,
  RotateCcw,
  Save,
  Settings2,
  Trash2,
  Unlock,
  X,
} from "@lucide/vue";
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  useId,
  watch,
} from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import ContractScanViewer from "@/components/contracts/ContractScanViewer.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import StatusBadge from "@/components/ui/StatusBadge.vue";
import WorkspaceTabs from "@/components/ui/WorkspaceTabs.vue";
import CrmCustomerPicker from "@/components/orders/CrmCustomerPicker.vue";
import { useBusinessSettings } from "@/composables/useBusinessSettings";
import { useDialogFocus } from "@/composables/useDialogFocus";
import { useUnsavedChangesGuard } from "@/composables/useUnsavedChangesGuard";
import { loadLoginSession } from "@/session";
import { exportCsv } from "@/utils/csvExport";
import {
  buildCrmCustomerSnapshot,
  crmCustomerFromRecord,
  crmCustomerId,
  normalizeCrmCustomer,
} from "@/utils/crmCustomer";

const workshops = [
  { id: "sheet", label: "钣金车间" },
  { id: "wood", label: "木工车间" },
  { id: "assembly", label: "装配车间" },
];
const statuses = [
  { id: "queued", label: "待排产" },
  { id: "in_progress", label: "生产中" },
  { id: "inspection", label: "待检验" },
  { id: "rework", label: "返工中" },
  { id: "completed", label: "已完成" },
  { id: "handoff", label: "已交接" },
  { id: "blocked", label: "设备故障" },
];
const processTabs = [
  { id: "basic", label: "基础信息" },
  { id: "products", label: "产品明细" },
  { id: "process", label: "生产流程" },
  { id: "resources", label: "资源与排产" },
];
const sheetAxisSteps = ["下料", "折弯", "五金", "焊接", "抛光", "喷塑", "完成"];
const sheetAxisNodes = ["订单", ...sheetAxisSteps];

const workshop = ref("sheet");
const newTaskWorkshop = ref("sheet");
const tasks = ref([]);
const resources = ref([]);
const faults = ref([]);
const error = ref("");
const loadError = ref("");
const busy = ref(false);
const loading = ref(false);
const viewMode = ref("tasks");
const taskSearch = ref("");
const statusFilter = ref("");
const workshopFilter = ref("sheet");
const taskTab = ref("");
const scheduleScope = ref("current");
const scheduleFrom = ref("");
const scheduleTo = ref("");
const completedFrom = ref("");
const completedTo = ref("");
const completedOwner = ref("");
const completedOrder = ref("");
const completedProduct = ref("");
const sheetAxisNode = ref("订单");
const sheetAxisCompletionTarget = ref(null);
const sheetAxisCompletionForm = reactive({ quantity: "", note: "" });
const resourceStatusFilter = ref("active");
const selectedTask = ref(null);
const taskDrawerOpen = ref(false);
const taskDrawerEditing = ref(false);
const taskDrawerTab = ref("basic");
const taskCreateMode = ref(false);
const taskAttachmentViewer = ref(null);
const taskCustomerMode = ref("external");
const taskSheetCrmCustomer = ref(null);
const taskDrawerRef = ref(null);
const taskDrawerTabRefs = new Map();
const viewModeTabRefs = new Map();
const sheetAxisTabRefs = new Map();
const taskDrawerTitleId = `production-task-drawer-title-${useId()}`;
const { handleKeydown: handleTaskDrawerKeydown } = useDialogFocus(
  taskDrawerRef,
  {
    open: taskDrawerOpen,
    initialSelector: "[data-dialog-initial]",
    onEscape: () => requestTaskDrawerClose(),
    lockScroll: true,
  },
);

function attachmentItems(value) {
  if (Array.isArray(value)) return value;
  if (value && typeof value === "object") {
    for (const key of ["items", "attachments", "files", "drawings"]) {
      if (Array.isArray(value[key])) return value[key];
    }
    return [value];
  }
  const text = String(value || "").trim();
  if (!text) return [];
  if (text.startsWith("[") || text.startsWith("{")) {
    try {
      const parsed = JSON.parse(text);
      if (parsed !== value) return attachmentItems(parsed);
    } catch {
      // Keep malformed legacy values visible as a filename.
    }
  }
  return [text];
}

function attachmentLabel(value, index = 0) {
  if (value && typeof value === "object") {
    const url = String(
      value.url || value.downloadUrl || value.fileUrl || value.path || "",
    ).trim();
    return String(
      value.name ||
        value.fileName ||
        value.filename ||
        value.title ||
        url ||
        `附件${index + 1}`,
    ).trim();
  }
  return String(value || `附件${index + 1}`).trim();
}

function taskFiles(task) {
  const detail =
    task?.detail && typeof task.detail === "object" ? task.detail : {};
  const sheet = task?.productionTaskSheet || detail.productionTaskSheet || {};
  const values = [
    task?.attachments,
    detail.attachments,
    detail.files,
    sheet.attachments,
    sheet.files,
  ];
  const seen = new Set();
  return values.flatMap(attachmentItems).filter((item, index) => {
    const key = `${attachmentLabel(item, index)}|${item && typeof item === "object" ? String(item.url || item.path || "") : ""}`;
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function taskHistory(task) {
  const values = [task?.workflowRecords, task?.history, task?.handoffRecords];
  const rows = values.flatMap((value) => (Array.isArray(value) ? value : []));
  const seen = new Set();
  return rows
    .filter((record, index) => {
      const key = String(
        record?.id ||
          record?.recordId ||
          `${record?.createdAt || record?.time || ""}-${record?.action || record?.type || ""}-${index}`,
      );
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .sort((left, right) =>
      String(right?.createdAt || right?.time || "").localeCompare(
        String(left?.createdAt || left?.time || ""),
      ),
    );
}

function historyAction(record) {
  return String(
    record?.stepLabel || record?.action || record?.type || "过程记录",
  ).replace(/^workshop_/, "");
}

function historyNote(record) {
  if (typeof record?.note === "string" && record.note.trim())
    return record.note.trim();
  if (typeof record?.text === "string" && record.text.trim())
    return record.text.trim();
  if (typeof record?.detail === "string" && record.detail.trim())
    return record.detail.trim();
  if (record?.detail && typeof record.detail === "object") {
    return String(
      record.detail.note ||
        record.detail.text ||
        record.detail.description ||
        "",
    ).trim();
  }
  return "";
}

function historyFiles(record) {
  return attachmentItems(record?.attachments);
}

function openTaskAttachments(task, files = taskFiles(task), initialFile = "") {
  taskAttachmentViewer.value = {
    task,
    files,
    initialFile: initialFile || (files[0] ? attachmentLabel(files[0]) : ""),
  };
}

function taskAttachmentOrder(task) {
  return {
    orderNo: task?.taskNo || task?.orderNo || "",
    title:
      task?.processName ||
      task?.productionTaskSheet?.projectName ||
      "生产任务附件",
  };
}
const tableDrag = {
  element: null,
  pointerId: null,
  startX: 0,
  scrollLeft: 0,
  moved: false,
};

const resourceOpen = ref(false);
const resourceEditTarget = ref(null);
const resourceEditorError = ref("");
const resourceConfirm = ref(null);
const resourceConfirmError = ref("");
const reservationTarget = ref(null);
const faultTarget = ref(null);
const completeTarget = ref(null);
const inspectionTarget = ref(null);
const handoffTarget = ref(null);
const wageTarget = ref(null);
const wageChangeTarget = ref(null);
const taskDrawerError = ref("");
const modalErrors = reactive({
  reservation: "",
  sheetAxis: "",
  fault: "",
  complete: "",
  inspection: "",
  handoff: "",
  wage: "",
  wageChange: "",
});
const resourceForm = reactive({
  resourceNo: "",
  workshop: "sheet",
  resourceType: "device",
  name: "",
  capacity: 1,
  dailyHours: 8,
});
const reservationForm = reactive({
  resourceNo: "",
  plannedStart: "",
  plannedEnd: "",
  quantity: 1,
});
const faultForm = reactive({
  reason: "",
  startedAt: new Date().toISOString().slice(0, 16),
  impactAction: "delay",
  delayHours: 1,
});
const completeForm = reactive({ completedQuantity: 0, note: "" });
const inspectionForm = reactive({
  conclusion: "检验合格",
  note: "",
  attachmentsText: "",
});
const handoffForm = reactive({
  handoffAt: new Date().toISOString().slice(0, 16),
  handoffBy: "",
  conclusion: "检验合格",
  note: "",
  attachmentsText: "",
});
const wageForm = reactive({ method: "计件", value: 0 });
const wageChangeForm = reactive({ reason: "" });
const { values, loadBusinessSettings } = useBusinessSettings();
const session = computed(() => loadLoginSession() || {});
const canApproveWageChange = computed(
  () =>
    Boolean(session.value.canManageApp) ||
    (session.value.businessRoles || []).includes("manager"),
);
const capacitySetting = computed(
  () => values.value.workshop_capacity?.[workshop.value] || {},
);
const assemblyGroups = computed(
  () => values.value.workshop_capacity?.assembly?.groups || [],
);
const resourceAssemblyGroups = computed(
  () => values.value.workshop_capacity?.[resourceForm.workshop]?.groups || [],
);
const resourceStatusOptions = [
  { id: "active", label: "在用资源" },
  { id: "fault", label: "故障中" },
  { id: "inactive", label: "已停用" },
  { id: "deleted", label: "回收站" },
  { id: "all", label: "全部资源" },
];
function resourceLifecycleStatus(resource) {
  const deletedValue = resource.deleted ?? resource.detail?.deleted;
  const deleted =
    deletedValue === true ||
    ["1", "true", "yes"].includes(
      String(deletedValue || "")
        .trim()
        .toLowerCase(),
    );
  if (deleted || resource.lifecycleStatus === "deleted") return "deleted";
  if (resource.hasActiveFault || resource.lifecycleStatus === "fault")
    return "fault";
  return resource.active === false || resource.lifecycleStatus === "inactive"
    ? "inactive"
    : "active";
}
const visibleResources = computed(() =>
  resources.value.filter((item) => {
    if (item.workshop !== workshop.value) return false;
    const status = resourceLifecycleStatus(item);
    return (
      resourceStatusFilter.value === "all" ||
      (resourceStatusFilter.value === "active" &&
        ["active", "fault"].includes(status)) ||
      status === resourceStatusFilter.value
    );
  }),
);
const resourceCounts = computed(() =>
  resources.value
    .filter((item) => item.workshop === workshop.value)
    .reduce(
      (counts, resource) => {
        const status = resourceLifecycleStatus(resource);
        counts[status] = (counts[status] || 0) + 1;
        counts.all += 1;
        return counts;
      },
      { active: 0, fault: 0, inactive: 0, deleted: 0, all: 0 },
    ),
);
function resourceStatusCount(status) {
  if (status === "active")
    return resourceCounts.value.active + resourceCounts.value.fault;
  return resourceCounts.value[status] || 0;
}
const resourceDialogTitle = computed(() =>
  resourceEditTarget.value ? "编辑车间资源" : "新增车间资源",
);
const resourceConfirmTitle = computed(
  () =>
    ({
      deactivate: "停用车间资源",
      activate: "恢复车间资源",
      delete: "移入资源回收站",
      restore: "恢复已删除资源",
    })[resourceConfirm.value?.action] || "资源操作",
);
const workshopTabs = computed(() =>
  workshops.map((item) => ({
    ...item,
    count: tasks.value.filter(
      (task) => task.workshop === item.id && task.status !== "cancelled",
    ).length,
  })),
);

function emptyProduct() {
  return {
    productCode: "",
    makeBuy: "",
    productName: "",
    specification: "",
    unit: "",
    quantity: "",
    dueDate: "",
    customized: "",
    shippingMethod: "",
    labelContent: "",
    brandModel: "",
    customContent: "",
  };
}
function emptyTaskSheet() {
  return {
    customerName: "",
    crmCustomerId: "",
    crmCustomerSnapshot: {},
    contract: "",
    taskDate: "",
    projectName: "",
    sales: "",
    createdBy: "",
    orderType: "",
    warrantyPeriod: "",
    packagingMethod: "",
    products: [emptyProduct()],
  };
}
const taskSheet = reactive(emptyTaskSheet());
const workshopContext = reactive({ orderNo: "", productNo: "", taskNo: "" });
const workshopContextOpened = ref(false);
let workshopUrlReady = false;
let workshopContextKey = "";
let workshopLoadSequence = 0;

// Keep the metric strip stable while a metric is selected.  The selected
// metric narrows the table, but should not make the other counts disappear.
const searchableTasks = computed(() => {
  const term = taskSearch.value.trim().toLowerCase();
  return tasks.value.filter((item) => {
    if (item.status === "cancelled") return false;
    if (workshopFilter.value && item.workshop !== workshopFilter.value)
      return false;
    if (statusFilter.value && item.status !== statusFilter.value) return false;
    if (!term) return true;
    const sheet =
      item.productionTaskSheet || item.detail?.productionTaskSheet || {};
    const product = sheet.products?.[0] || {};
    return [
      item.taskNo,
      item.processName,
      item.productName,
      item.productNo,
      item.orderNo,
      sheet.customerName,
      sheet.contract,
      sheet.projectName,
      sheet.sales,
      product.productName,
      product.productCode,
    ].some((value) =>
      String(value || "")
        .toLowerCase()
        .includes(term),
    );
  });
});
const filteredTasks = computed(() =>
  searchableTasks.value.filter((item) => {
    if (!taskTab.value) return true;
    return (
      item.status === taskTab.value ||
      (taskTab.value === "inspection" && item.status === "rework") ||
      (taskTab.value === "completed" && item.status === "handoff")
    );
  }),
);
const completedOwnerOptions = computed(() =>
  [
    ...new Set(
      tasks.value
        .filter((task) => ["completed", "handoff"].includes(task.status))
        .flatMap((task) => completedTaskPeople(task)),
    ),
  ].sort((left, right) => left.localeCompare(right, "zh-CN")),
);
const completedTasks = computed(() => {
  const ownerTerm = completedOwner.value.trim().toLowerCase();
  const orderTerm = completedOrder.value.trim().toLowerCase();
  const productTerm = completedProduct.value.trim().toLowerCase();
  return tasks.value
    .filter(
      (task) =>
        ["completed", "handoff"].includes(task.status) &&
        task.workshop === workshop.value,
    )
    .filter((task) => {
      const date = completedTaskDateKey(task);
      if (completedFrom.value && (!date || date < completedFrom.value))
        return false;
      if (completedTo.value && (!date || date > completedTo.value))
        return false;
      if (
        ownerTerm &&
        !completedTaskPeople(task).some((person) =>
          person.toLowerCase().includes(ownerTerm),
        )
      )
        return false;
      if (
        orderTerm &&
        !completedTaskOrderText(task).toLowerCase().includes(orderTerm)
      )
        return false;
      if (
        productTerm &&
        !completedTaskProductText(task).toLowerCase().includes(productTerm)
      )
        return false;
      return true;
    })
    .sort((left, right) =>
      String(completedTaskDate(right) || "").localeCompare(
        String(completedTaskDate(left) || ""),
      ),
    );
});
const taskMetrics = computed(() => ({
  all: searchableTasks.value.length,
  queued: searchableTasks.value.filter((item) => item.status === "queued")
    .length,
  in_progress: searchableTasks.value.filter(
    (item) => item.status === "in_progress",
  ).length,
  inspection: searchableTasks.value.filter((item) =>
    ["inspection", "rework"].includes(item.status),
  ).length,
  completed: searchableTasks.value.filter((item) =>
    ["completed", "handoff"].includes(item.status),
  ).length,
}));

function scheduleDate(value) {
  return value ? String(value).slice(0, 10) : "";
}

const scheduleRows = computed(() =>
  tasks.value
    .filter((item) => {
      if (item.status === "cancelled") return false;
      if (workshop.value && item.workshop !== workshop.value) return false;
      const completed = ["completed", "handoff"].includes(item.status);
      if (scheduleScope.value === "current" && completed) return false;
      if (scheduleScope.value === "completed" && !completed) return false;
      const start = scheduleDate(
        item.plannedStart || item.expectedFinish || item.completedAt,
      );
      if (scheduleFrom.value && (!start || start < scheduleFrom.value))
        return false;
      if (scheduleTo.value && (!start || start > scheduleTo.value))
        return false;
      return true;
    })
    .sort((left, right) => {
      const leftTime =
        left.plannedStart ||
        left.expectedFinish ||
        left.completedAt ||
        "9999-12-31";
      const rightTime =
        right.plannedStart ||
        right.expectedFinish ||
        right.completedAt ||
        "9999-12-31";
      return (
        String(leftTime).localeCompare(String(rightTime)) ||
        Number(left.queuePosition || 0) - Number(right.queuePosition || 0)
      );
    }),
);

function sheetAxisTaskState(task) {
  const raw =
    task?.sheetAxis && typeof task.sheetAxis === "object"
      ? task.sheetAxis
      : task?.detail?.sheetAxis && typeof task.detail.sheetAxis === "object"
        ? task.detail.sheetAxis
        : {};
  const records = Array.isArray(raw.records)
    ? raw.records.filter((item) => item && typeof item === "object")
    : [];
  const completed =
    raw.completed && typeof raw.completed === "object" ? raw.completed : {};
  let activeIndex = Number.parseInt(raw.activeIndex, 10);
  if (!Number.isFinite(activeIndex)) activeIndex = 0;
  activeIndex = Math.max(0, Math.min(activeIndex, sheetAxisSteps.length - 1));
  const handed = Boolean(raw.handed) || task?.status === "handoff";
  if (handed) activeIndex = sheetAxisSteps.length - 1;
  return { records, completed, activeIndex, handed };
}

function sheetAxisRecordIndex(record) {
  const value = Number.parseInt(record?.processIndex ?? record?.nodeIndex, 10);
  return Number.isFinite(value) ? value : -1;
}

function sheetAxisNodeCompleted(task, index) {
  const state = sheetAxisTaskState(task);
  const recorded = state.records
    .filter((record) => sheetAxisRecordIndex(record) === index)
    .reduce((total, record) => total + Number(record.quantity || 0), 0);
  if (recorded > 0) return recorded;
  if (
    state.handed ||
    state.completed[String(index)] ||
    state.activeIndex > index
  )
    return Number(task?.quantity || 0);
  return 0;
}

function sheetAxisNodeCapacity(task, index) {
  const demand = Math.max(0, Number(task?.quantity || 0));
  if (index <= 0) return demand;
  return Math.min(demand, sheetAxisNodeCompleted(task, index - 1));
}

function sheetAxisNodeProgress(task, index) {
  const demand = Math.max(0, Number(task?.quantity || 0));
  const completed = sheetAxisNodeCompleted(task, index);
  return demand > 0
    ? Math.max(0, Math.min(100, Math.round((completed / demand) * 100)))
    : 0;
}

function sheetAxisTaskProgress(task) {
  const state = sheetAxisTaskState(task);
  if (state.handed) return 100;
  const total = sheetAxisSteps.reduce(
    (sum, _step, index) => sum + sheetAxisNodeProgress(task, index),
    0,
  );
  return Math.round(total / sheetAxisSteps.length);
}

function sheetAxisNodeProgressForTasks(rows, node) {
  if (!rows.length) return 0;
  if (node === "订单")
    return Math.round(
      rows.reduce((sum, task) => sum + sheetAxisTaskProgress(task), 0) /
        rows.length,
    );
  const index = sheetAxisSteps.indexOf(node);
  if (index < 0) return 0;
  return Math.round(
    rows.reduce((sum, task) => sum + sheetAxisNodeProgress(task, index), 0) /
      rows.length,
  );
}

const sheetAxisTasks = computed(() => {
  if (workshop.value !== "sheet") return [];
  return scheduleRows.value.filter((task) => task.workshop === "sheet");
});

const sheetAxisOrderGroups = computed(() => {
  const groups = new Map();
  sheetAxisTasks.value.forEach((task) => {
    const sheet = taskSheetFor(task);
    const key = task.orderNo || `task:${task.taskNo}`;
    if (!groups.has(key)) {
      groups.set(key, {
        key,
        orderNo: task.orderNo || "文本任务单",
        customer:
          sheet.customerName || task.crmCustomerSnapshot?.name || "未关联客户",
        project: sheet.projectName || "",
        tasks: [],
      });
    }
    groups.get(key).tasks.push(task);
  });
  return [...groups.values()].sort((left, right) =>
    String(left.orderNo).localeCompare(String(right.orderNo)),
  );
});

function sheetAxisStatus(task, index) {
  const state = sheetAxisTaskState(task);
  const completed = sheetAxisNodeCompleted(task, index);
  const capacity = sheetAxisNodeCapacity(task, index);
  const partial = completed > 0 && completed < capacity;
  const done =
    state.handed ||
    Boolean(state.completed[String(index)]) ||
    state.activeIndex > index;
  if (state.handed)
    return {
      label: "已移交",
      className: "is-done",
      actionLabel: "已移交",
      disabled: true,
    };
  if (done)
    return {
      label: "已完成",
      className: "is-done",
      actionLabel: "已完成",
      disabled: true,
    };
  if (state.activeIndex < index)
    return {
      label: "待前道",
      className: "is-pending",
      actionLabel: "待前道",
      disabled: true,
    };
  if (partial)
    return {
      label: "部分完成",
      className: "is-running",
      actionLabel:
        index === sheetAxisSteps.length - 1
          ? "继续登记移交"
          : `继续登记并流转到${sheetAxisSteps[index + 1]}`,
      disabled: false,
    };
  return index === sheetAxisSteps.length - 1
    ? {
        label: "待移交",
        className: "is-running",
        actionLabel: "完成移交",
        disabled: false,
      }
    : {
        label: "进行中",
        className: "is-running",
        actionLabel: `完成并流转到${sheetAxisSteps[index + 1]}`,
        disabled: false,
      };
}

function sheetAxisRemaining(task, index) {
  return Math.max(
    0,
    sheetAxisNodeCapacity(task, index) - sheetAxisNodeCompleted(task, index),
  );
}

function openSheetAxisCompletion(
  task,
  index = sheetAxisSteps.indexOf(sheetAxisNode.value),
) {
  if (busy.value || !task || task.workshop !== "sheet") return;
  const processIndex = Math.max(
    0,
    Math.min(Number(index) || 0, sheetAxisSteps.length - 1),
  );
  const state = sheetAxisTaskState(task);
  if (!taskCanOperate(task)) {
    error.value = taskHoldReason(task);
    return;
  }
  if (state.handed) {
    error.value = "该钣金任务已经完成移交";
    return;
  }
  if (state.activeIndex !== processIndex) {
    error.value =
      state.activeIndex > processIndex
        ? "该工序已经完成，不能重复登记"
        : "前道工序尚未完成，暂不能登记当前节点";
    return;
  }
  const remaining = sheetAxisRemaining(task, processIndex);
  if (remaining <= 0) {
    error.value = "当前钣金工序没有可登记的剩余数量";
    return;
  }
  sheetAxisCompletionTarget.value = { task, processIndex };
  sheetAxisCompletionForm.quantity = String(remaining);
  sheetAxisCompletionForm.note = "";
  modalErrors.sheetAxis = "";
}

async function saveSheetAxisCompletion() {
  if (busy.value) return;
  const target = sheetAxisCompletionTarget.value;
  if (!target?.task) return;
  const quantity = Number(sheetAxisCompletionForm.quantity);
  const remaining = sheetAxisRemaining(target.task, target.processIndex);
  if (!Number.isInteger(quantity) || quantity <= 0) {
    modalErrors.sheetAxis = "实际完成数量必须是大于 0 的整数";
    return;
  }
  if (quantity > remaining) {
    modalErrors.sheetAxis = `本次完成数量不能超过当前可交付剩余数 ${remaining}`;
    return;
  }
  busy.value = true;
  modalErrors.sheetAxis = "";
  try {
    await productionOrderApi.workshopAction(
      target.task.taskNo,
      "sheet_process",
      {
        processIndex: target.processIndex,
        quantity,
        note: String(sheetAxisCompletionForm.note || "").trim(),
      },
    );
    sheetAxisCompletionTarget.value = null;
    await load();
  } catch (reason) {
    modalErrors.sheetAxis =
      reason instanceof Error ? reason.message : "钣金工序登记失败";
  } finally {
    busy.value = false;
  }
}

function exportWorkshopRows() {
  if (viewMode.value === "resources") {
    exportCsv(
      "车间资源.csv",
      [
        { label: "资源", value: (row) => row.name },
        { label: "资源编号", value: (row) => row.resourceNo },
        { label: "车间", value: (row) => row.workshopLabel },
        { label: "类型", value: (row) => row.resourceTypeLabel },
        { label: "容量", value: (row) => row.capacity },
        { label: "每日工时", value: (row) => row.dailyHours },
        {
          label: "状态",
          value: (row) =>
            row.lifecycleStatusLabel || (row.active ? "可用" : "已停用"),
        },
        { label: "有效预约", value: (row) => row.activeReservationCount || 0 },
      ],
      visibleResources.value,
    );
    return;
  }
  if (viewMode.value === "schedule") {
    exportCsv(
      "车间排产看板.csv",
      [
        { label: "任务单号", value: (row) => row.taskNo },
        { label: "订单号", value: (row) => row.orderNo },
        { label: "客户", value: (row) => taskSheetFor(row).customerName },
        {
          label: "产品",
          value: (row) => row.productName || displayProduct(row).productName,
        },
        { label: "车间", value: (row) => row.workshopLabel },
        { label: "资源", value: (row) => row.device || row.assemblyGroup },
        { label: "计划开始", value: (row) => row.plannedStart },
        { label: "预计完成", value: (row) => row.expectedFinish },
        { label: "状态", value: (row) => row.statusLabel },
      ],
      scheduleRows.value,
    );
    return;
  }
  if (viewMode.value === "completed") {
    exportCsv(
      "车间完成查询.csv",
      [
        { label: "完成时间", value: (row) => completedTaskDate(row) },
        { label: "生产人员", value: (row) => completedTaskPerson(row) },
        { label: "订单号", value: (row) => row.orderNo },
        { label: "客户", value: (row) => taskSheetFor(row).customerName },
        {
          label: "产品",
          value: (row) => row.productName || displayProduct(row).productName,
        },
        {
          label: "产品编码",
          value: (row) => row.productNo || displayProduct(row).productCode,
        },
        {
          label: "数量",
          value: (row) =>
            `${row.completedQuantity || row.quantity || 0} ${row.unit || ""}`,
        },
        { label: "车间", value: (row) => row.workshopLabel },
        { label: "状态", value: (row) => row.statusLabel },
      ],
      completedTasks.value,
    );
    return;
  }
  exportCsv(
    "生产任务单.csv",
    [
      { label: "任务单号", value: (row) => row.taskNo },
      { label: "订单号", value: (row) => row.orderNo },
      { label: "客户", value: (row) => taskSheetFor(row).customerName },
      { label: "项目", value: (row) => taskSheetFor(row).projectName },
      {
        label: "产品",
        value: (row) => row.productName || displayProduct(row).productName,
      },
      { label: "车间", value: (row) => row.workshopLabel },
      { label: "工序", value: (row) => row.processName },
      { label: "数量", value: (row) => row.quantity },
      { label: "已完成", value: (row) => row.completedQuantity },
      {
        label: "交期",
        value: (row) => displayProduct(row).dueDate || row.expectedFinish,
      },
      { label: "状态", value: (row) => row.statusLabel },
      { label: "负责人", value: (row) => row.owner || taskSheetFor(row).sales },
    ],
    filteredTasks.value,
  );
}

function resetTaskSheet(source = {}) {
  const sheet =
    source.productionTaskSheet ||
    source.detail?.productionTaskSheet ||
    source ||
    {};
  const customerRecord = {
    crmCustomerId: sheet.crmCustomerId || source.crmCustomerId,
    crmCustomerSnapshot:
      sheet.crmCustomerSnapshot || source.crmCustomerSnapshot,
    customer: sheet.customerName || source.customer,
  };
  taskSheetCrmCustomer.value = crmCustomerFromRecord(customerRecord);
  const rawOrderType = String(sheet.orderType || source.orderType || "")
    .trim()
    .toLowerCase();
  taskCustomerMode.value = [
    "internal",
    "内部",
    "内部订单",
    "内部需求",
  ].includes(rawOrderType)
    ? "internal"
    : "external";
  Object.assign(taskSheet, {
    customerName:
      taskCustomerMode.value === "internal"
        ? "内部需求"
        : String(sheet.customerName || ""),
    crmCustomerId: String(
      sheet.crmCustomerId ||
        source.crmCustomerId ||
        crmCustomerId(taskSheetCrmCustomer.value) ||
        "",
    ),
    crmCustomerSnapshot:
      sheet.crmCustomerSnapshot ||
      source.crmCustomerSnapshot ||
      buildCrmCustomerSnapshot(taskSheetCrmCustomer.value),
    contract: String(sheet.contract || ""),
    taskDate: String(sheet.taskDate || ""),
    projectName: String(sheet.projectName || ""),
    sales: String(sheet.sales || ""),
    createdBy: String(sheet.createdBy || ""),
    orderType:
      taskCustomerMode.value === "internal"
        ? "内部订单"
        : String(sheet.orderType || "外部订单"),
    warrantyPeriod: String(sheet.warrantyPeriod || ""),
    packagingMethod: String(sheet.packagingMethod || ""),
  });
  taskSheet.products.splice(
    0,
    taskSheet.products.length,
    ...(Array.isArray(sheet.products) ? sheet.products : []).map((item) => ({
      ...emptyProduct(),
      ...item,
    })),
  );
  if (!taskSheet.products.length) taskSheet.products.push(emptyProduct());
}
function serializedTaskSheet() {
  const internal = taskCustomerMode.value === "internal";
  const snapshot = internal
    ? {}
    : buildCrmCustomerSnapshot(taskSheetCrmCustomer.value);
  return {
    customerName: internal
      ? "内部需求"
      : String(taskSheet.customerName || "").trim(),
    crmCustomerId: internal ? "" : crmCustomerId(taskSheetCrmCustomer.value),
    crmCustomerSnapshot: snapshot,
    contract: String(taskSheet.contract || "").trim(),
    taskDate: String(taskSheet.taskDate || "").trim(),
    projectName: String(taskSheet.projectName || "").trim(),
    sales: String(taskSheet.sales || "").trim(),
    createdBy: String(taskSheet.createdBy || "").trim(),
    orderType: internal ? "内部订单" : "外部订单",
    warrantyPeriod: String(taskSheet.warrantyPeriod || "").trim(),
    packagingMethod: String(taskSheet.packagingMethod || "").trim(),
    products: taskSheet.products.map((item) =>
      Object.fromEntries(
        Object.entries(item).map(([key, value]) => [
          key,
          String(value ?? "").trim(),
        ]),
      ),
    ),
  };
}

const taskDrawerBaseline = ref("");
const taskDiscardConfirmOpen = ref(false);
const pendingTaskDrawerAction = ref(null);

function taskDrawerSnapshot() {
  return JSON.stringify({
    workshop: taskCreateMode.value
      ? newTaskWorkshop.value
      : String(selectedTask.value?.workshop || ""),
    customerMode: taskCustomerMode.value,
    sheet: serializedTaskSheet(),
  });
}

function captureTaskDrawerBaseline() {
  taskDrawerBaseline.value = taskDrawerSnapshot();
}

const taskDrawerDirty = computed(() =>
  Boolean(
    taskDrawerOpen.value &&
      taskDrawerEditing.value &&
      taskDrawerBaseline.value &&
      taskDrawerSnapshot() !== taskDrawerBaseline.value,
  ),
);

useUnsavedChangesGuard(
  () => taskDrawerDirty.value || (taskDrawerOpen.value && busy.value),
  { message: "当前生产任务单尚未保存，离开后本次修改不会保留。" },
);

function handleTaskSheetCustomerSelect(value) {
  taskSheetCrmCustomer.value = normalizeCrmCustomer(value);
  taskSheet.customerName = taskSheetCrmCustomer.value?.name || "";
  taskSheet.crmCustomerId = crmCustomerId(taskSheetCrmCustomer.value);
  taskSheet.crmCustomerSnapshot = buildCrmCustomerSnapshot(
    taskSheetCrmCustomer.value,
  );
}

function changeTaskCustomerMode(value) {
  if (
    value === "internal" &&
    (selectedTask.value?.crmCustomerId ||
      crmCustomerId(taskSheetCrmCustomer.value))
  ) {
    taskDrawerError.value = "已绑定CRM客户的生产任务不能改为内部任务";
    taskCustomerMode.value = "external";
    return;
  }
  taskDrawerError.value = "";
  taskCustomerMode.value = value;
  if (value === "internal") {
    taskSheet.customerName = "内部需求";
    taskSheet.orderType = "内部订单";
    taskSheetCrmCustomer.value = null;
    taskSheet.crmCustomerId = "";
    taskSheet.crmCustomerSnapshot = {};
  } else {
    taskSheet.customerName = "";
    taskSheet.orderType = "外部订单";
  }
}
function taskSheetFor(task) {
  return task?.productionTaskSheet || task?.detail?.productionTaskSheet || {};
}
function displayProduct(task) {
  return taskSheetFor(task).products?.[0] || {};
}
function displayDate(value) {
  return value ? String(value).replace("T", " ").slice(0, 16) : "-";
}
function completedTaskDate(task) {
  const detail =
    task?.detail && typeof task.detail === "object" ? task.detail : {};
  const handoff =
    detail.handoff && typeof detail.handoff === "object" ? detail.handoff : {};
  const handoffRecords = Array.isArray(task?.handoffRecords)
    ? task.handoffRecords
    : [];
  const latestHandoff = handoffRecords.length
    ? handoffRecords[handoffRecords.length - 1]
    : {};
  return (
    task?.handedOffAt ||
    task?.handoffAt ||
    latestHandoff.handoffAt ||
    handoff.handoffAt ||
    task?.completedAt ||
    ""
  );
}
function completedTaskPeople(task) {
  const detail =
    task?.detail && typeof task.detail === "object" ? task.detail : {};
  const sheet = taskSheetFor(task);
  const handoffRecords = Array.isArray(task?.handoffRecords)
    ? task.handoffRecords
    : [];
  const latestHandoff = handoffRecords.length
    ? handoffRecords[handoffRecords.length - 1]
    : {};
  const inspectionRecords = Array.isArray(detail.inspectionRecords)
    ? detail.inspectionRecords
    : [];
  const latestInspection = inspectionRecords.length
    ? inspectionRecords[inspectionRecords.length - 1]
    : {};
  const axisRecords = Array.isArray(task?.sheetAxis?.records)
    ? task.sheetAxis.records
    : Array.isArray(detail.sheetAxis?.records)
      ? detail.sheetAxis.records
      : [];
  const latestAxis = axisRecords.length
    ? axisRecords[axisRecords.length - 1]
    : {};
  return [
    ...new Set(
      [
        task?.owner,
        task?.completedBy,
        task?.handoffBy,
        latestHandoff.handoffBy,
        latestHandoff.by,
        latestInspection.inspectedBy,
        latestInspection.by,
        latestAxis.by,
        latestAxis.actorName,
        sheet.productionPerson,
        sheet.productionPersonnel,
        sheet.owner,
        sheet.createdBy,
      ]
        .map((value) => String(value || "").trim())
        .filter(Boolean),
    ),
  ];
}
function completedTaskPerson(task) {
  return completedTaskPeople(task)[0] || "未登记";
}
function completedTaskOrderText(task) {
  const sheet = taskSheetFor(task);
  return [task?.orderNo, sheet.customerName, sheet.projectName, sheet.contract]
    .filter(Boolean)
    .join(" ");
}
function completedTaskProductText(task) {
  const product = displayProduct(task);
  return [
    task?.productNo,
    task?.productName,
    product.productCode,
    product.productName,
    product.specification,
  ]
    .filter(Boolean)
    .join(" ");
}
function completedTaskDateKey(task) {
  return String(completedTaskDate(task) || "").slice(0, 10);
}
function taskActionLabel(action) {
  return (
    {
      workshop_create: "创建任务",
      workshop_reserve: "预约资源",
      workshop_reservation_release: "释放预约",
      workshop_start: "开始生产",
      workshop_complete: "登记完工",
      workshop_inspect: "登记检验",
      workshop_rework: "开始返工",
      workshop_handoff: "完成交接",
      workshop_sheet_process: "钣金工序登记",
      workshop_fault: "登记故障",
      workshop_fault_recover: "故障恢复",
      workshop_reorder: "调整排产顺序",
      workshop_cancel: "取消任务",
    }[action] ||
    action ||
    "操作记录"
  );
}
const validWorkshopViews = new Set([
  "tasks",
  "completed",
  "schedule",
  "resources",
]);
const validTaskTabs = new Set([
  "",
  "queued",
  "in_progress",
  "inspection",
  "completed",
]);
const validWorkshopStatuses = new Set(statuses.map((item) => item.id));
const validResourceStatuses = new Set(
  resourceStatusOptions.map((item) => item.id),
);

function validDateQuery(value) {
  const normalized = String(value || "").trim();
  return /^\d{4}-\d{2}-\d{2}$/.test(normalized) ? normalized : "";
}

function setWorkshopQuery(url, key, value, defaultValue = "") {
  const normalized = String(value ?? "").trim();
  if (!normalized || normalized === String(defaultValue))
    url.searchParams.delete(key);
  else url.searchParams.set(key, normalized);
}

function syncWorkshopStateToUrl() {
  if (!workshopUrlReady || typeof window === "undefined") return;
  const url = new URL(window.location.href);
  // Keep workspace state namespaced so links can safely move between modules.
  setWorkshopQuery(url, "workshop", workshop.value, "sheet");
  setWorkshopQuery(url, "workshop-view", viewMode.value, "tasks");
  setWorkshopQuery(url, "workshop-q", taskSearch.value);
  // An empty workshop filter means "全部车间". Keep that choice explicit so
  // a shared URL does not silently fall back to the selected workshop.
  if (workshopFilter.value)
    url.searchParams.set("workshop-filter", workshopFilter.value);
  else url.searchParams.set("workshop-filter", "all");
  setWorkshopQuery(url, "workshop-status", statusFilter.value);
  setWorkshopQuery(url, "workshop-task-tab", taskTab.value);
  setWorkshopQuery(url, "workshop-scope", scheduleScope.value, "current");
  setWorkshopQuery(url, "workshop-from", scheduleFrom.value);
  setWorkshopQuery(url, "workshop-to", scheduleTo.value);
  setWorkshopQuery(url, "workshop-completed-from", completedFrom.value);
  setWorkshopQuery(url, "workshop-completed-to", completedTo.value);
  setWorkshopQuery(url, "workshop-completed-owner", completedOwner.value);
  setWorkshopQuery(url, "workshop-completed-order", completedOrder.value);
  setWorkshopQuery(url, "workshop-completed-product", completedProduct.value);
  setWorkshopQuery(url, "workshop-sheet-node", sheetAxisNode.value, "订单");
  setWorkshopQuery(
    url,
    "workshop-resource-status",
    resourceStatusFilter.value,
    "active",
  );
  setWorkshopQuery(url, "workshop-order", workshopContext.orderNo);
  setWorkshopQuery(url, "workshop-product", workshopContext.productNo);
  setWorkshopQuery(url, "workshop-task", workshopContext.taskNo);
  // Consume generic handoff aliases once they have been mapped to this page.
  url.searchParams.delete("orderNo");
  url.searchParams.delete("productNo");
  url.searchParams.delete("taskNo");
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

function restoreWorkshopStateFromUrl({ bypassTaskGuard = false } = {}) {
  if (typeof window === "undefined") return;
  const requestedUrl = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  const params = new URLSearchParams(window.location.search);
  const contextWorkshop = params.get("workshop") || "";
  const nextContext = {
    orderNo: params.get("workshop-order") || params.get("orderNo") || "",
    productNo: params.get("workshop-product") || params.get("productNo") || "",
    taskNo: params.get("workshop-task") || params.get("taskNo") || "",
  };
  const nextContextKey = `${nextContext.orderNo}|${nextContext.productNo}|${nextContext.taskNo}`;
  const contextChanged =
    workshopUrlReady && nextContextKey !== workshopContextKey;
  if (contextChanged && taskDrawerOpen.value && !bypassTaskGuard) {
    const result = requestTaskDrawerClose({
      type: "url-context",
      url: requestedUrl,
    });
    if (result !== "completed") syncWorkshopStateToUrl();
    return;
  }
  if (workshops.some((item) => item.id === contextWorkshop)) {
    workshop.value = contextWorkshop;
    newTaskWorkshop.value = contextWorkshop;
  }
  const view = params.get("workshop-view") || "tasks";
  viewMode.value = validWorkshopViews.has(view) ? view : "tasks";
  taskSearch.value = params.get("workshop-q") || "";
  const filter = params.get("workshop-filter");
  workshopFilter.value =
    filter === "all" || filter === ""
      ? ""
      : workshops.some((item) => item.id === filter)
        ? filter
        : contextWorkshop || "sheet";
  const status = params.get("workshop-status") || "";
  statusFilter.value = validWorkshopStatuses.has(status) ? status : "";
  const selectedTaskTab = params.get("workshop-task-tab") || "";
  taskTab.value = validTaskTabs.has(selectedTaskTab) ? selectedTaskTab : "";
  const scope = params.get("workshop-scope") || "current";
  scheduleScope.value = ["current", "completed", "all"].includes(scope)
    ? scope
    : "current";
  scheduleFrom.value = validDateQuery(params.get("workshop-from"));
  scheduleTo.value = validDateQuery(params.get("workshop-to"));
  completedFrom.value = validDateQuery(params.get("workshop-completed-from"));
  completedTo.value = validDateQuery(params.get("workshop-completed-to"));
  completedOwner.value = params.get("workshop-completed-owner") || "";
  completedOrder.value = params.get("workshop-completed-order") || "";
  completedProduct.value = params.get("workshop-completed-product") || "";
  const axisNode = params.get("workshop-sheet-node") || "订单";
  sheetAxisNode.value = sheetAxisNodes.includes(axisNode) ? axisNode : "订单";
  const resourceStatus = params.get("workshop-resource-status") || "active";
  resourceStatusFilter.value = validResourceStatuses.has(resourceStatus)
    ? resourceStatus
    : "active";
  workshopContext.orderNo = nextContext.orderNo;
  workshopContext.productNo = nextContext.productNo;
  workshopContext.taskNo = nextContext.taskNo;
  if (contextChanged) {
    workshopContextOpened.value = false;
  }
  workshopContextKey = nextContextKey;
  workshopUrlReady = true;
  syncWorkshopStateToUrl();
  if (tasks.value.length) openWorkshopContextTask();
}
function openWorkshopContextTask() {
  if (workshopContextOpened.value || !tasks.value.length) return;
  const match = tasks.value.find((task) => {
    if (workshopContext.taskNo && task.taskNo === workshopContext.taskNo)
      return true;
    if (workshopContext.orderNo && task.orderNo !== workshopContext.orderNo)
      return false;
    if (
      workshopContext.productNo &&
      task.productNo !== workshopContext.productNo
    )
      return false;
    return Boolean(workshopContext.orderNo || workshopContext.productNo);
  });
  if (!match) return;
  workshopContextOpened.value = true;
  openTask(match);
}
function selectWorkshop(value) {
  workshop.value = value;
  workshopFilter.value = value;
  if (!taskDrawerOpen.value) newTaskWorkshop.value = value;
  syncWorkshopStateToUrl();
}

function selectViewMode(value) {
  if (!validWorkshopViews.has(value)) return;
  viewMode.value = value;
  syncWorkshopStateToUrl();
}

function setViewModeTabRef(id, element) {
  if (element) viewModeTabRefs.set(id, element);
  else viewModeTabRefs.delete(id);
}

function setSheetAxisTabRef(id, element) {
  if (element) sheetAxisTabRefs.set(id, element);
  else sheetAxisTabRefs.delete(id);
}

function keyboardTabTarget(event, ids, current) {
  const currentIndex = Math.max(0, ids.indexOf(current));
  if (event.key === "Home") return ids[0];
  if (event.key === "End") return ids[ids.length - 1];
  const direction = ["ArrowRight", "ArrowDown"].includes(event.key)
    ? 1
    : ["ArrowLeft", "ArrowUp"].includes(event.key)
      ? -1
      : 0;
  if (!direction) return "";
  return ids[(currentIndex + direction + ids.length) % ids.length];
}

function handleViewModeTabKeydown(event, current) {
  const target = keyboardTabTarget(event, [...validWorkshopViews], current);
  if (!target) return;
  event.preventDefault();
  selectViewMode(target);
  nextTick(() => viewModeTabRefs.get(target)?.focus({ preventScroll: true }));
}

function selectSheetAxisNode(node, { focus = false } = {}) {
  if (!sheetAxisNodes.includes(node)) return;
  sheetAxisNode.value = node;
  if (focus) nextTick(() => sheetAxisTabRefs.get(node)?.focus({ preventScroll: true }));
}

function handleSheetAxisTabKeydown(event, current) {
  const target = keyboardTabTarget(event, sheetAxisNodes, current);
  if (!target) return;
  event.preventDefault();
  selectSheetAxisNode(target, { focus: true });
}

async function load() {
  const sequence = ++workshopLoadSequence;
  loading.value = true;
  error.value = "";
  loadError.value = "";
  try {
    const [taskResponse, resourceResponse, faultResponse] = await Promise.all([
      productionOrderApi.workshopTasks({}),
      productionOrderApi.workshopResources({ includeDeleted: 1 }),
      productionOrderApi.workshopFaults({}),
    ]);
    if (sequence !== workshopLoadSequence) return;
    tasks.value = taskResponse.items || [];
    resources.value = resourceResponse.items || [];
    faults.value = faultResponse.items || [];
    if (selectedTask.value)
      selectedTask.value =
        tasks.value.find((item) => item.taskNo === selectedTask.value.taskNo) ||
        selectedTask.value;
    openWorkshopContextTask();
  } catch (reason) {
    if (sequence === workshopLoadSequence) {
      loadError.value = reason instanceof Error ? reason.message : "生产任务加载失败";
    }
  } finally {
    if (sequence === workshopLoadSequence) loading.value = false;
  }
}
function setActionError(scope, task, message) {
  if (scope && Object.prototype.hasOwnProperty.call(modalErrors, scope)) {
    modalErrors[scope] = message;
    return;
  }
  if (taskDrawerOpen.value && selectedTask.value?.taskNo === task?.taskNo) {
    taskDrawerError.value = message;
    return;
  }
  error.value = message;
}
async function simpleAction(task, name, payload = {}, errorScope = "") {
  if (busy.value || !task) return false;
  busy.value = true;
  setActionError(errorScope, task, "");
  if (name === "handoff" && payload.__handoffConfirmed !== true) {
    busy.value = false;
    openHandoff(task);
    return false;
  }
  const requestPayload = { ...payload };
  delete requestPayload.__handoffConfirmed;
  try {
    await productionOrderApi.workshopAction(task.taskNo, name, requestPayload);
    await load();
    return true;
  } catch (reason) {
    setActionError(
      errorScope,
      task,
      reason instanceof Error ? reason.message : "生产任务操作失败",
    );
    return false;
  } finally {
    busy.value = false;
  }
}
async function saveTaskSheet() {
  if (busy.value) return;
  if (
    taskCustomerMode.value === "internal" &&
    (selectedTask.value?.crmCustomerId ||
      crmCustomerId(taskSheetCrmCustomer.value))
  ) {
    taskDrawerError.value = "已绑定CRM客户的生产任务不能改为内部任务";
    return;
  }
  if (
    taskCustomerMode.value === "external" &&
    !taskSheetCrmCustomer.value &&
    !selectedTask.value?.orderNo
  ) {
    taskDrawerError.value = "外部生产任务必须选择CRM客户";
    return;
  }
  if (taskCustomerMode.value === "internal") {
    taskSheet.customerName = "内部需求";
    taskSheet.orderType = "内部订单";
  }
  if (
    !taskSheet.products.length ||
    !taskSheet.products.some((item) => String(item.productName || "").trim())
  ) {
    taskDrawerError.value = "至少填写一条产品名称";
    return;
  }
  const invalidProduct = taskSheet.products.find(
    (item) => !(Number(item.quantity) > 0) || !String(item.unit || "").trim(),
  );
  if (invalidProduct) {
    taskDrawerError.value = "产品数量和单位必须手工填写";
    return;
  }
  const sheet = serializedTaskSheet();
  busy.value = true;
  taskDrawerError.value = "";
  try {
    if (taskCreateMode.value) {
      const first = sheet.products[0];
      const response = await productionOrderApi.createWorkshopTask({
        taskNo: `WS-${Date.now()}`,
        workshop: newTaskWorkshop.value,
        processName: "生产加工",
        quantity: Number(first.quantity || 1),
        unit: first.unit || "件",
        orderType: sheet.orderType,
        customerName: sheet.customerName,
        crmCustomerId: sheet.crmCustomerId,
        crmCustomerSnapshot: sheet.crmCustomerSnapshot,
        productionTaskSheet: sheet,
      });
      await load();
      selectedTask.value = response.item;
      taskCreateMode.value = false;
    } else if (selectedTask.value) {
      const response = await productionOrderApi.workshopAction(
        selectedTask.value.taskNo,
        "save_sheet",
        { productionTaskSheet: sheet },
      );
      selectedTask.value = response.item || selectedTask.value;
      await load();
    }
    taskDrawerEditing.value = false;
    captureTaskDrawerBaseline();
  } catch (reason) {
    taskDrawerError.value =
      reason instanceof Error ? reason.message : "生产任务单保存失败";
  } finally {
    busy.value = false;
  }
}
function openTask(task) {
  selectedTask.value = task;
  taskCreateMode.value = false;
  taskDrawerEditing.value = false;
  taskDrawerTab.value = "basic";
  taskDrawerError.value = "";
  resetTaskSheet(task);
  captureTaskDrawerBaseline();
  taskDrawerOpen.value = true;
}
function createTask() {
  if (busy.value) return;
  selectedTask.value = null;
  taskCreateMode.value = true;
  taskDrawerEditing.value = true;
  taskDrawerTab.value = "basic";
  taskCustomerMode.value = "external";
  taskDrawerError.value = "";
  resetTaskSheet(emptyTaskSheet());
  taskCustomerMode.value = "external";
  taskSheet.orderType = "外部订单";
  captureTaskDrawerBaseline();
  taskDrawerOpen.value = true;
}
function beginTaskDrawerEdit() {
  if (!selectedTask.value || busy.value) return;
  resetTaskSheet(selectedTask.value);
  taskDrawerError.value = "";
  taskDrawerEditing.value = true;
  captureTaskDrawerBaseline();
}
function closeTaskDrawerNow() {
  taskDrawerOpen.value = false;
  selectedTask.value = null;
  taskCreateMode.value = false;
  taskDrawerEditing.value = false;
  taskDrawerBaseline.value = "";
  taskDrawerError.value = "";
}
function performTaskDrawerAction(action = { type: "close" }) {
  closeTaskDrawerNow();
  if (
    action.type !== "url-context" ||
    !action.url ||
    typeof window === "undefined"
  )
    return;
  const url = new URL(action.url, window.location.href);
  window.history.replaceState(
    null,
    "",
    `${url.pathname}${url.search}${url.hash}`,
  );
  restoreWorkshopStateFromUrl({ bypassTaskGuard: true });
}
function requestTaskDrawerClose(action = { type: "close" }) {
  if (busy.value) return "blocked";
  if (taskDrawerDirty.value) {
    pendingTaskDrawerAction.value = action;
    taskDiscardConfirmOpen.value = true;
    return "pending";
  }
  performTaskDrawerAction(action);
  return "completed";
}
function continueTaskDrawerEditing() {
  taskDiscardConfirmOpen.value = false;
  pendingTaskDrawerAction.value = null;
  syncWorkshopStateToUrl();
}
function confirmTaskDrawerDiscard() {
  const action = pendingTaskDrawerAction.value || { type: "close" };
  taskDiscardConfirmOpen.value = false;
  pendingTaskDrawerAction.value = null;
  performTaskDrawerAction(action);
}

function setTaskDrawerTabRef(id, element) {
  const key = String(id);
  if (element) taskDrawerTabRefs.set(key, element);
  else taskDrawerTabRefs.delete(key);
}

function handleTaskDrawerTabKeydown(event, current) {
  const direction = ["ArrowRight", "ArrowDown"].includes(event.key)
    ? 1
    : ["ArrowLeft", "ArrowUp"].includes(event.key)
      ? -1
      : 0;
  let targetIndex = -1;
  const currentIndex = Math.max(
    0,
    processTabs.findIndex((item) => item.id === current.id),
  );
  if (event.key === "Home") targetIndex = 0;
  else if (event.key === "End") targetIndex = processTabs.length - 1;
  else if (direction)
    targetIndex =
      (currentIndex + direction + processTabs.length) % processTabs.length;
  if (targetIndex < 0) return;
  event.preventDefault();
  const target = processTabs[targetIndex];
  taskDrawerTab.value = target.id;
  nextTick(() =>
    taskDrawerTabRefs.get(target.id)?.focus({ preventScroll: true }),
  );
}
function addProduct() {
  taskSheet.products.push(emptyProduct());
}
function removeProduct(index) {
  if (taskSheet.products.length > 1) taskSheet.products.splice(index, 1);
}
function startTableDrag(event) {
  if (
    event.button !== 0 ||
    event.target.closest("button, input, select, textarea, a")
  )
    return;
  tableDrag.element = event.currentTarget;
  tableDrag.pointerId = event.pointerId;
  tableDrag.startX = event.clientX;
  tableDrag.scrollLeft = event.currentTarget.scrollLeft;
  tableDrag.moved = false;
  tableDrag.element.dataset.dragged = "false";
  tableDrag.element.classList.add("is-dragging");
  tableDrag.element.setPointerCapture?.(event.pointerId);
}
function moveTableDrag(event) {
  if (!tableDrag.element || tableDrag.pointerId !== event.pointerId) return;
  const distance = event.clientX - tableDrag.startX;
  if (Math.abs(distance) > 5) {
    tableDrag.moved = true;
    tableDrag.element.dataset.dragged = "true";
  }
  tableDrag.element.scrollLeft = tableDrag.scrollLeft - distance;
}
function stopTableDrag(event) {
  if (!tableDrag.element || (event && tableDrag.pointerId !== event.pointerId))
    return;
  tableDrag.element.classList.remove("is-dragging");
  tableDrag.element.dataset.dragged = tableDrag.moved ? "true" : "false";
  tableDrag.element.releasePointerCapture?.(tableDrag.pointerId);
  tableDrag.element = null;
  tableDrag.pointerId = null;
  tableDrag.moved = false;
}
function openTaskFromRow(event, task) {
  if (busy.value) return;
  const container = event.currentTarget.closest(".table-scroll");
  if (container?.dataset.dragged === "true") {
    container.dataset.dragged = "false";
    return;
  }
  openTask(task);
}
function handleTaskRowKeydown(event, task) {
  if (event.target !== event.currentTarget || busy.value) return;
  if (event.key !== "Enter" && event.key !== " ") return;
  event.preventDefault();
  openTask(task);
}
function taskCanOperate(task) {
  return task?.canOperate !== false;
}
function taskHoldReason(task) {
  return task?.operationHoldReason || "关联订单尚未正式接单";
}
async function move(task, offset) {
  if (busy.value) return;
  if (!taskCanOperate(task)) {
    error.value = taskHoldReason(task);
    return;
  }
  const list = filteredTasks.value.filter(
    (item) => item.workshop === task.workshop,
  );
  if (list.some((item) => !taskCanOperate(item))) {
    error.value = "当前车间包含尚未接单的任务，接单后才能统一调整排产";
    return;
  }
  const index = list.findIndex((item) => item.taskNo === task.taskNo);
  const target = index + offset;
  if (index < 0 || target < 0 || target >= list.length) return;
  [list[index], list[target]] = [list[target], list[index]];
  busy.value = true;
  try {
    await productionOrderApi.reorderWorkshop(
      task.workshop,
      list.map((item) => item.taskNo),
    );
    await load();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "排产顺序更新失败";
  } finally {
    busy.value = false;
  }
}

function openResource(resource = null) {
  if (busy.value) return;
  const config =
    values.value.workshop_capacity?.[resource?.workshop || workshop.value] ||
    {};
  resourceEditorError.value = "";
  resourceEditTarget.value = resource;
  Object.assign(
    resourceForm,
    resource
      ? {
          resourceNo: resource.resourceNo,
          workshop: resource.workshop,
          resourceType: resource.resourceType,
          name: resource.name,
          capacity: Number(resource.capacity || 1),
          dailyHours: Number(resource.dailyHours || config.dailyHours || 8),
        }
      : {
          resourceNo: "",
          workshop: workshop.value,
          resourceType: workshop.value === "assembly" ? "group" : "device",
          name:
            workshop.value === "assembly" ? assemblyGroups.value[0] || "" : "",
          capacity: 1,
          dailyHours: Number(config.dailyHours || 8),
        },
  );
  resourceOpen.value = true;
}
function closeResourceEditor() {
  if (busy.value) return;
  resourceOpen.value = false;
  resourceEditTarget.value = null;
}
async function saveResource() {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  resourceEditorError.value = "";
  try {
    if (resourceEditTarget.value) {
      await productionOrderApi.updateWorkshopResource(
        resourceEditTarget.value.resourceNo,
        resourceForm,
      );
    } else {
      await productionOrderApi.createWorkshopResource(resourceForm);
    }
    resourceOpen.value = false;
    resourceEditTarget.value = null;
    await load();
  } catch (reason) {
    resourceEditorError.value =
      reason instanceof Error
        ? reason.message
        : resourceEditTarget.value
          ? "资源保存失败"
          : "资源创建失败";
  } finally {
    busy.value = false;
  }
}
function openResourceConfirm(action, resource) {
  if (busy.value) return;
  resourceConfirmError.value = "";
  resourceConfirm.value = { action, resource };
}
function closeResourceConfirm() {
  if (!busy.value) resourceConfirm.value = null;
}
async function confirmResourceAction() {
  if (busy.value) return;
  const pending = resourceConfirm.value;
  if (!pending?.resource) return;
  busy.value = true;
  resourceConfirmError.value = "";
  try {
    if (pending.action === "deactivate")
      await productionOrderApi.deactivateWorkshopResource(
        pending.resource.resourceNo,
      );
    else if (pending.action === "activate")
      await productionOrderApi.activateWorkshopResource(
        pending.resource.resourceNo,
      );
    else if (pending.action === "delete")
      await productionOrderApi.deleteWorkshopResource(
        pending.resource.resourceNo,
      );
    else if (pending.action === "restore")
      await productionOrderApi.restoreWorkshopResource(
        pending.resource.resourceNo,
      );
    resourceConfirm.value = null;
    await load();
  } catch (reason) {
    resourceConfirmError.value =
      reason instanceof Error ? reason.message : "资源操作失败";
  } finally {
    busy.value = false;
  }
}
function openReservation(task) {
  if (busy.value) return;
  reservationTarget.value = task;
  modalErrors.reservation = "";
  Object.assign(reservationForm, {
    resourceNo: "",
    plannedStart: "",
    plannedEnd: "",
    quantity: 1,
  });
}
async function reserve() {
  if (busy.value || !reservationTarget.value) return;
  busy.value = true;
  modalErrors.reservation = "";
  try {
    await productionOrderApi.reserveWorkshop(
      reservationTarget.value.taskNo,
      reservationForm,
    );
    reservationTarget.value = null;
    await load();
  } catch (reason) {
    modalErrors.reservation =
      reason instanceof Error ? reason.message : "资源预约失败";
  } finally {
    busy.value = false;
  }
}
async function releaseReservation(id) {
  if (busy.value) return;
  busy.value = true;
  taskDrawerError.value = "";
  try {
    await productionOrderApi.releaseWorkshopReservation(id);
    await load();
  } catch (reason) {
    taskDrawerError.value =
      reason instanceof Error ? reason.message : "预约释放失败";
  } finally {
    busy.value = false;
  }
}
function openFault(resource) {
  if (busy.value) return;
  faultTarget.value = resource;
  modalErrors.fault = "";
  Object.assign(faultForm, {
    reason: "",
    startedAt: new Date().toISOString().slice(0, 16),
    impactAction: "delay",
    delayHours: 1,
  });
}
async function createFault() {
  if (busy.value || !faultTarget.value) return;
  busy.value = true;
  modalErrors.fault = "";
  try {
    await productionOrderApi.createWorkshopFault({
      resourceNo: faultTarget.value.resourceNo,
      ...faultForm,
    });
    faultTarget.value = null;
    await load();
  } catch (reason) {
    modalErrors.fault =
      reason instanceof Error ? reason.message : "故障登记失败";
  } finally {
    busy.value = false;
  }
}
async function recover(fault) {
  if (busy.value || !fault) return;
  busy.value = true;
  try {
    await productionOrderApi.recoverWorkshopFault(fault.id, {
      note: "维修完成，资源恢复使用",
    });
    await load();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "故障恢复失败";
  } finally {
    busy.value = false;
  }
}
function openComplete(task) {
  if (busy.value) return;
  completeTarget.value = task;
  modalErrors.complete = "";
  completeForm.completedQuantity = task.completedQuantity || task.quantity;
  completeForm.note = "";
}
async function complete() {
  if (
    await simpleAction(
      completeTarget.value,
      "complete",
      completeForm,
      "complete",
    )
  )
    completeTarget.value = null;
}
function openInspection(task) {
  if (busy.value) return;
  inspectionTarget.value = task;
  modalErrors.inspection = "";
  Object.assign(inspectionForm, {
    conclusion: "检验合格",
    note: "",
    attachmentsText: "",
  });
}
async function inspect() {
  const succeeded = await simpleAction(
    inspectionTarget.value,
    "inspect",
    {
      conclusion: inspectionForm.conclusion,
      note: inspectionForm.note,
      attachments: inspectionForm.attachmentsText
        .split("\n")
        .map((item) => item.trim())
        .filter(Boolean),
    },
    "inspection",
  );
  if (succeeded) inspectionTarget.value = null;
}
function openHandoff(task) {
  if (busy.value) return;
  handoffTarget.value = task;
  modalErrors.handoff = "";
  Object.assign(handoffForm, {
    handoffAt: new Date().toISOString().slice(0, 16),
    handoffBy:
      task.handoffBy ||
      task.owner ||
      session.value.actorName ||
      session.value.displayName ||
      session.value.name ||
      "",
    conclusion: "检验合格",
    note: "",
    attachmentsText: "",
  });
}
async function handoff() {
  const target = handoffTarget.value;
  if (!target) return;
  const succeeded = await simpleAction(
    target,
    "handoff",
    {
      __handoffConfirmed: true,
      handoffAt: handoffForm.handoffAt,
      handoffBy: handoffForm.handoffBy.trim(),
      conclusion: handoffForm.conclusion,
      note: handoffForm.note,
      attachments: handoffForm.attachmentsText
        .split("\n")
        .map((item) => item.trim())
        .filter(Boolean),
    },
    "handoff",
  );
  if (succeeded) handoffTarget.value = null;
}
function openWage(task) {
  if (busy.value) return;
  wageTarget.value = task;
  modalErrors.wage = "";
  wageForm.method = task.detail?.wage?.method || "计件";
  wageForm.value = task.detail?.wage?.value || 0;
}
async function setWage() {
  if (await simpleAction(wageTarget.value, "set_wage", wageForm, "wage"))
    wageTarget.value = null;
}
function openWageChange(task) {
  if (busy.value) return;
  wageChangeTarget.value = task;
  modalErrors.wageChange = "";
  wageChangeForm.reason = "";
}
async function requestWageChange() {
  if (
    await simpleAction(
      wageChangeTarget.value,
      "request_wage_change",
      wageChangeForm,
      "wageChange",
    )
  )
    wageChangeTarget.value = null;
}
async function approveWageChange(task) {
  await simpleAction(task, "approve_wage_change", {});
}

watch(
  [
    workshop,
    viewMode,
    taskSearch,
    workshopFilter,
    statusFilter,
    taskTab,
    scheduleScope,
    scheduleFrom,
    scheduleTo,
    completedFrom,
    completedTo,
    completedOwner,
    completedOrder,
    completedProduct,
    sheetAxisNode,
    resourceStatusFilter,
  ],
  syncWorkshopStateToUrl,
);
function handleWorkshopLocationChange() {
  restoreWorkshopStateFromUrl();
}

onMounted(() => {
  restoreWorkshopStateFromUrl();
  Promise.all([load(), loadBusinessSettings()]);
  window.addEventListener("popstate", handleWorkshopLocationChange);
  window.addEventListener("hashchange", handleWorkshopLocationChange);
  window.addEventListener("pointermove", moveTableDrag);
  window.addEventListener("pointerup", stopTableDrag);
  window.addEventListener("pointercancel", stopTableDrag);
});
onBeforeUnmount(() => {
  window.removeEventListener("popstate", handleWorkshopLocationChange);
  window.removeEventListener("hashchange", handleWorkshopLocationChange);
  window.removeEventListener("pointermove", moveTableDrag);
  window.removeEventListener("pointerup", stopTableDrag);
  window.removeEventListener("pointercancel", stopTableDrag);
  taskDrawerTabRefs.clear();
  viewModeTabRefs.clear();
  sheetAxisTabRefs.clear();
});
</script>

<template>
  <div class="operations-page production-workshop-page" :aria-busy="loading || undefined">
    <div class="page-heading-row">
      <div>
        <span class="page-kicker">生产管理</span>
        <h1>生产任务单</h1>
        <p>
          从接单、备料、排单到生产、检验和交接，所有任务在同一张任务单内闭环办理。
        </p>
      </div>
      <div class="page-heading-actions">
        <button class="icon-button" type="button" :title="loading ? '正在刷新车间数据' : '刷新'" :aria-label="loading ? '正在刷新车间数据' : '刷新'" :disabled="loading" @click="load">
          <RefreshCcw :class="{ spinning: loading }" /></button
        ><button
          class="secondary-button"
          type="button"
          :disabled="
            busy || loading || (viewMode === 'tasks'
              ? !filteredTasks.length
              : viewMode === 'completed'
                ? !completedTasks.length
                : viewMode === 'schedule'
                  ? !scheduleRows.length
                  : !visibleResources.length)
          "
          data-ai-action="workshop.export"
          @click="exportWorkshopRows"
        >
          <Download /> 导出</button
        ><button class="primary-button" type="button" :disabled="busy || loading" @click="createTask">
          <Plus /> 新建生产任务单
        </button>
      </div>
    </div>
    <p v-if="loading" class="sr-only" role="status" aria-live="polite">正在加载车间数据</p>
    <WorkspaceTabs
      :model-value="workshop"
      :tabs="workshopTabs"
      aria-label="生产车间工作区"
      url-key="workshop"
      @update:model-value="selectWorkshop"
    />
    <div class="production-quick-select">
      <label
        ><span>新建任务车间</span
        ><select v-model="newTaskWorkshop">
          <option v-for="item in workshops" :key="item.id" :value="item.id">
            {{ item.label }}
          </option>
        </select></label
      >
    </div>
    <div
      class="production-view-switch"
      role="tablist"
      aria-label="车间数据视图"
    >
      <button
        :ref="(element) => setViewModeTabRef('tasks', element)"
        type="button"
        role="tab"
        aria-controls="workshop-data-panel"
        :aria-selected="viewMode === 'tasks'"
        :tabindex="viewMode === 'tasks' ? 0 : -1"
        :class="{ active: viewMode === 'tasks' }"
        @click="selectViewMode('tasks')"
        @keydown="handleViewModeTabKeydown($event, 'tasks')"
      >
        任务单视图</button
      ><button
        :ref="(element) => setViewModeTabRef('completed', element)"
        type="button"
        role="tab"
        aria-controls="workshop-data-panel"
        :aria-selected="viewMode === 'completed'"
        :tabindex="viewMode === 'completed' ? 0 : -1"
        :class="{ active: viewMode === 'completed' }"
        @click="selectViewMode('completed')"
        @keydown="handleViewModeTabKeydown($event, 'completed')"
      >
        完成查询</button
      ><button
        :ref="(element) => setViewModeTabRef('schedule', element)"
        type="button"
        role="tab"
        aria-controls="workshop-data-panel"
        :aria-selected="viewMode === 'schedule'"
        :tabindex="viewMode === 'schedule' ? 0 : -1"
        :class="{ active: viewMode === 'schedule' }"
        @click="selectViewMode('schedule')"
        @keydown="handleViewModeTabKeydown($event, 'schedule')"
      >
        排产看板</button
      ><button
        :ref="(element) => setViewModeTabRef('resources', element)"
        type="button"
        role="tab"
        aria-controls="workshop-data-panel"
        :aria-selected="viewMode === 'resources'"
        :tabindex="viewMode === 'resources' ? 0 : -1"
        :class="{ active: viewMode === 'resources' }"
        @click="selectViewMode('resources')"
        @keydown="handleViewModeTabKeydown($event, 'resources')"
      >
        资源与故障
      </button>
    </div>
    <template v-if="viewMode === 'tasks'">
      <div class="metric-strip production-metrics">
        <button
          type="button"
          class="metric-item"
          :class="{ active: !taskTab }"
          @click="taskTab = ''"
        >
          <span>全部任务</span><b>{{ taskMetrics.all }}</b></button
        ><button
          type="button"
          class="metric-item"
          :class="{ active: taskTab === 'queued' }"
          @click="taskTab = 'queued'"
        >
          <span>待排产</span><b>{{ taskMetrics.queued }}</b></button
        ><button
          type="button"
          class="metric-item"
          :class="{ active: taskTab === 'in_progress' }"
          @click="taskTab = 'in_progress'"
        >
          <span>生产中</span><b>{{ taskMetrics.in_progress }}</b></button
        ><button
          type="button"
          class="metric-item"
          :class="{ active: taskTab === 'inspection' }"
          @click="taskTab = 'inspection'"
        >
          <span>待检 / 返工</span><b>{{ taskMetrics.inspection }}</b></button
        ><button
          type="button"
          class="metric-item"
          :class="{ active: taskTab === 'completed' }"
          @click="taskTab = 'completed'"
        >
          <span>已完成 / 已交接</span><b>{{ taskMetrics.completed }}</b>
        </button>
      </div>
      <div class="list-toolbar production-task-toolbar">
        <label class="toolbar-search"
          ><span>搜索</span
          ><input
            v-model="taskSearch"
            type="search"
            placeholder="任务单号、客户、项目、产品、业务员" /></label
        ><label
          ><span>车间</span
          ><select v-model="workshopFilter">
            <option value="">全部车间</option>
            <option v-for="item in workshops" :key="item.id" :value="item.id">
              {{ item.label }}
            </option>
          </select></label
        ><label
          ><span>状态</span
          ><select v-model="statusFilter">
            <option value="">全部状态</option>
            <option v-for="item in statuses" :key="item.id" :value="item.id">
              {{ item.label }}
            </option>
          </select></label
        ><button
          type="button"
          class="secondary-button"
          @click="
            taskSearch = '';
            workshopFilter = '';
            statusFilter = '';
            taskTab = '';
          "
        >
          清除筛选
        </button>
      </div>
      <p v-if="loadError || error" class="inline-alert is-error" role="alert"><span>{{ loadError || error }}</span><button v-if="loadError" class="text-button" type="button" :disabled="loading" @click="load">{{ loading ? "重试中" : "重试" }}</button></p>
      <div
        class="table-scroll production-task-table-scroll"
        @pointerdown="startTableDrag"
      >
        <table class="data-table production-task-table">
          <thead>
            <tr>
              <th>排序</th>
              <th>任务单号</th>
              <th>客户 / 项目</th>
              <th>产品</th>
              <th>车间 / 工序</th>
              <th>数量</th>
              <th>纳期</th>
              <th>状态</th>
              <th>负责人</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(task, index) in filteredTasks"
              :key="task.taskNo"
              class="clickable-row workshop-task-summary-row"
              role="button"
              tabindex="0"
              :aria-disabled="busy || undefined"
              :data-task-no="task.taskNo"
              @click="openTaskFromRow($event, task)"
              @keydown="handleTaskRowKeydown($event, task)"
            >
              <td>
                <div class="queue-position">
                  <b>{{ index + 1 }}</b
                  ><span
                    ><button
                      class="icon-button"
                      type="button"
                      title="上移"
                      :disabled="busy || !taskCanOperate(task)"
                      @click.stop="move(task, -1)"
                    >
                      <ArrowUp /></button
                    ><button
                      class="icon-button"
                      type="button"
                      title="下移"
                      :disabled="busy || !taskCanOperate(task)"
                      @click.stop="move(task, 1)"
                    >
                      <ArrowDown /></button
                  ></span>
                </div>
              </td>
              <td>
                <strong>{{ task.taskNo }}</strong
                ><span>{{ task.orderNo || "文本任务单" }}</span>
              </td>
              <td>
                <strong>{{
                  task.productionTaskSheet?.customerName ||
                  task.detail?.productionTaskSheet?.customerName ||
                  "-"
                }}</strong
                ><span>{{
                  task.productionTaskSheet?.projectName ||
                  task.detail?.productionTaskSheet?.projectName ||
                  "-"
                }}</span>
              </td>
              <td>
                <strong>{{
                  task.productName || displayProduct(task).productName || "-"
                }}</strong
                ><span>{{
                  task.productNo || displayProduct(task).productCode || "-"
                }}</span>
              </td>
              <td>
                <strong>{{ task.workshopLabel }}</strong
                ><span>{{ task.processName }}</span>
              </td>
              <td>
                <strong
                  >{{ task.completedQuantity }} / {{ task.quantity }}</strong
                ><span>{{ task.unit }}</span>
              </td>
              <td>
                {{
                  displayDate(
                    displayProduct(task).dueDate || task.expectedFinish,
                  )
                }}
              </td>
              <td>
                <StatusBadge
                  :status="task.status"
                  :label="task.statusLabel"
                /><small v-if="!taskCanOperate(task)" class="task-hold-note">{{
                  taskHoldReason(task)
                }}</small>
              </td>
              <td>
                {{
                  task.owner ||
                  task.productionTaskSheet?.sales ||
                  task.detail?.productionTaskSheet?.sales ||
                  "未分配"
                }}
              </td>
              <td>
                <div class="row-actions">
                  <button
                    v-if="task.status === 'queued'"
                    class="icon-button"
                    type="button"
                    :title="
                      taskCanOperate(task) ? '预约资源' : taskHoldReason(task)
                    "
                    :disabled="busy || !taskCanOperate(task)"
                    @click.stop="openReservation(task)"
                  >
                    <CalendarClock /></button
                  ><button
                    v-if="task.status === 'queued'"
                    class="icon-button success"
                    type="button"
                    :title="
                      taskCanOperate(task) ? '开始生产' : taskHoldReason(task)
                    "
                    :disabled="busy || !taskCanOperate(task)"
                    @click.stop="simpleAction(task, 'start')"
                  >
                    <Play /></button
                  ><button
                    v-if="task.status === 'blocked'"
                    class="icon-button"
                    type="button"
                    :title="
                      taskCanOperate(task) ? '恢复任务' : taskHoldReason(task)
                    "
                    :disabled="busy || !taskCanOperate(task)"
                    @click.stop="simpleAction(task, 'resume')"
                  >
                    <RotateCcw /></button
                  ><button
                    v-if="task.status === 'in_progress'"
                    class="icon-button success"
                    type="button"
                    title="登记完工数量"
                    :disabled="busy || !taskCanOperate(task)"
                    @click.stop="openComplete(task)"
                  >
                    <CheckCircle2 /></button
                  ><button
                    v-if="task.status === 'inspection'"
                    class="icon-button success"
                    type="button"
                    title="登记检验"
                    :disabled="busy || !taskCanOperate(task)"
                    @click.stop="openInspection(task)"
                  >
                    <ClipboardCheck /></button
                  ><button
                    v-if="task.status === 'rework'"
                    class="icon-button danger"
                    type="button"
                    title="开始返工"
                    :disabled="busy || !taskCanOperate(task)"
                    @click.stop="
                      simpleAction(task, 'rework', {
                        note: '按检验意见重新生产',
                      })
                    "
                  >
                    <RotateCcw /></button
                  ><button
                    v-if="task.status === 'completed'"
                    class="icon-button success"
                    type="button"
                    title="完成交接"
                    :disabled="busy || !taskCanOperate(task)"
                    @click.stop="openHandoff(task)"
                  >
                    <ClipboardCheck /></button
                  ><button
                    class="icon-button"
                    type="button"
                    title="登记工资"
                    :disabled="busy"
                    @click.stop="openWage(task)"
                  >
                    <Banknote /></button
                  ><button
                    v-if="task.detail?.wage"
                    class="icon-button"
                    type="button"
                    title="申请工资变更"
                    :disabled="busy"
                    @click.stop="openWageChange(task)"
                  >
                    <Settings2 /></button
                  ><button
                    v-if="
                      canApproveWageChange &&
                      task.detail?.wageChangeRequest?.status === 'pending'
                    "
                    class="icon-button success"
                    type="button"
                    title="审批工资变更"
                    :disabled="busy"
                    @click.stop="approveWageChange(task)"
                  >
                    <CheckCircle2 /></button
                  ><button
                    class="icon-button"
                    type="button"
                    title="打开详情"
                    :disabled="busy"
                    @click.stop="openTask(task)"
                  >
                    <ClipboardCheck />
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-if="!loading && !loadError && !filteredTasks.length" class="empty-copy">
          暂无生产任务单，点击右上角新建。
        </p>
      </div>
    </template>
    <template v-else-if="viewMode === 'completed'">
      <div class="list-toolbar production-completed-toolbar">
        <label
          ><span>完成开始日期</span
          ><input
            v-model="completedFrom"
            type="date"
            data-ai-field="workshop.completed-from"
        /></label>
        <label
          ><span>完成结束日期</span
          ><input
            v-model="completedTo"
            type="date"
            data-ai-field="workshop.completed-to"
        /></label>
        <label
          ><span>生产人员</span
          ><select
            v-model="completedOwner"
            data-ai-field="workshop.completed-owner"
          >
            <option value="">全部生产人员</option>
            <option
              v-for="person in completedOwnerOptions"
              :key="person"
              :value="person"
            >
              {{ person }}
            </option>
          </select></label
        >
        <label class="completed-query-field"
          ><span>订单查询</span
          ><input
            v-model.trim="completedOrder"
            type="search"
            placeholder="订单号、客户或项目"
            data-ai-field="workshop.completed-order"
        /></label>
        <label class="completed-query-field"
          ><span>产品查询</span
          ><input
            v-model.trim="completedProduct"
            type="search"
            placeholder="产品编码或名称"
            data-ai-field="workshop.completed-product"
        /></label>
        <button
          type="button"
          class="secondary-button"
          data-ai-action="workshop.completed.clear"
          @click="
            completedFrom = '';
            completedTo = '';
            completedOwner = '';
            completedOrder = '';
            completedProduct = '';
          "
        >
          清除筛选
        </button>
        <span class="toolbar-description"
          >{{ workshop }}车间 · {{ completedTasks.length }} 条已完成 /
          已交接任务</span
        >
      </div>
      <p v-if="loadError || error" class="inline-alert is-error" role="alert"><span>{{ loadError || error }}</span><button v-if="loadError" class="text-button" type="button" :disabled="loading" @click="load">{{ loading ? "重试中" : "重试" }}</button></p>
      <div class="table-scroll production-completed-table-scroll">
        <table class="data-table production-completed-table">
          <thead>
            <tr>
              <th>完成时间</th>
              <th>生产人员</th>
              <th>订单 / 客户</th>
              <th>产品</th>
              <th>车间 / 工序</th>
              <th>完成数量</th>
              <th>状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="task in completedTasks"
              :key="task.taskNo"
              class="clickable-row"
              tabindex="0"
              :aria-disabled="busy || undefined"
              :aria-label="`打开生产任务单 ${task.taskNo}`"
              :data-task-no="task.taskNo"
              @click="openTaskFromRow($event, task)"
              @keydown="handleTaskRowKeydown($event, task)"
            >
              <td>{{ displayDate(completedTaskDate(task)) }}</td>
              <td>{{ completedTaskPerson(task) }}</td>
              <td>
                <strong>{{ task.orderNo || "文本任务单" }}</strong
                ><span>{{ taskSheetFor(task).customerName || "-" }}</span
                ><small>{{ taskSheetFor(task).projectName || "-" }}</small>
              </td>
              <td>
                <strong>{{
                  task.productName || displayProduct(task).productName || "-"
                }}</strong
                ><span>{{
                  task.productNo || displayProduct(task).productCode || "-"
                }}</span>
              </td>
              <td>
                <strong>{{ task.workshopLabel }}</strong
                ><span>{{ task.processName }}</span>
              </td>
              <td>
                {{ task.completedQuantity || task.quantity || 0 }}
                {{ task.unit || "" }}
              </td>
              <td>
                <StatusBadge :status="task.status" :label="task.statusLabel" />
              </td>
              <td>
                <button
                  class="icon-button"
                  type="button"
                  title="打开详情"
                  :disabled="busy"
                  @click.stop="openTask(task)"
                >
                  <ClipboardCheck />
                </button>
              </td>
            </tr>
            <tr v-if="!loading && !loadError && !completedTasks.length">
              <td colspan="8" class="empty-table">
                当前筛选条件下没有已完成任务
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
    <template v-else-if="viewMode === 'schedule'">
      <div class="list-toolbar production-task-toolbar">
        <label
          ><span>排产范围</span
          ><select v-model="scheduleScope">
            <option value="current">当前任务</option>
            <option value="completed">已完成 / 已交接</option>
            <option value="all">全部任务</option>
          </select></label
        ><label
          ><span>开始日期</span
          ><input v-model="scheduleFrom" type="date" /></label
        ><label
          ><span>结束日期</span
          ><input v-model="scheduleTo" type="date" /></label
        ><button
          class="secondary-button"
          type="button"
          @click="
            scheduleFrom = '';
            scheduleTo = '';
            scheduleScope = 'current';
          "
        >
          清除筛选</button
        ><span class="toolbar-description"
          >按计划开始时间排序；未预约任务会显示“待排产”，点击行可继续预约资源。</span
        >
      </div>
      <p v-if="loadError || error" class="inline-alert is-error" role="alert"><span>{{ loadError || error }}</span><button v-if="loadError" class="text-button" type="button" :disabled="loading" @click="load">{{ loading ? "重试中" : "重试" }}</button></p>
      <section
        v-if="workshop === 'sheet'"
        class="sheet-axis-workspace"
        aria-label="钣金车间工序轴"
      >
        <div class="sheet-axis-heading">
          <div>
            <h2>钣金工序轴</h2>
            <p>
              按下料、折弯、五金、焊接、抛光、喷塑顺序登记；数量达到前道可交付数后才能流转。
            </p>
          </div>
          <span class="form-hint">{{ sheetAxisTasks.length }} 个任务</span>
        </div>
        <div class="sheet-axis-flow" role="tablist" aria-label="钣金生产工序">
          <button
            v-for="node in sheetAxisNodes"
            :key="node"
            :ref="(element) => setSheetAxisTabRef(node, element)"
            type="button"
            role="tab"
            :class="{ active: sheetAxisNode === node }"
            :aria-selected="sheetAxisNode === node"
            :tabindex="sheetAxisNode === node ? 0 : -1"
            :aria-label="`${node}，进度 ${sheetAxisNodeProgressForTasks(sheetAxisTasks, node)}%`"
            @click="selectSheetAxisNode(node)"
            @keydown="handleSheetAxisTabKeydown($event, node)"
          >
            <span class="sheet-axis-dot"
              >{{ sheetAxisNodeProgressForTasks(sheetAxisTasks, node) }}%</span
            >
            <strong>{{ node }}</strong>
            <small>{{
              node === "订单"
                ? sheetAxisNodeProgressForTasks(sheetAxisTasks, node) >= 100
                  ? "订单已完成"
                  : sheetAxisNodeProgressForTasks(sheetAxisTasks, node) > 0
                    ? "加工进行中"
                    : "待推进"
                : sheetAxisNodeProgressForTasks(sheetAxisTasks, node) >= 100
                  ? "已完成"
                  : sheetAxisNodeProgressForTasks(sheetAxisTasks, node) > 0
                    ? "进行中"
                    : "待推进"
            }}</small>
          </button>
        </div>
        <p v-if="!loading && !loadError && !sheetAxisTasks.length" class="empty-copy">
          当前范围没有钣金生产任务，登记任务后会显示工序轴。
        </p>
        <div v-else-if="sheetAxisNode === '订单'" class="sheet-axis-order-list">
          <details
            v-for="(group, groupIndex) in sheetAxisOrderGroups"
            :key="group.key"
            open
          >
            <summary>
              <span class="sheet-axis-order-index">{{ groupIndex + 1 }}</span>
              <span class="sheet-axis-order-main"
                ><strong>{{ group.orderNo }} · {{ group.customer }}</strong
                ><small
                  >{{ group.project || "未填写项目" }} ·
                  {{ group.tasks.length }} 个生产任务</small
                ></span
              >
              <span class="sheet-axis-order-progress"
                >{{ sheetAxisNodeProgressForTasks(group.tasks, "订单") }}%</span
              >
            </summary>
            <div class="table-scroll sheet-axis-order-table">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>产品</th>
                    <th>工序任务</th>
                    <th>数量</th>
                    <th>当前节点</th>
                    <th>状态</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="task in group.tasks" :key="task.taskNo">
                    <td>
                      <strong>{{
                        task.productName ||
                        displayProduct(task).productName ||
                        "-"
                      }}</strong
                      ><span>{{
                        task.productNo ||
                        displayProduct(task).productCode ||
                        "-"
                      }}</span>
                    </td>
                    <td>
                      <strong>{{ task.taskNo }}</strong
                      ><span>{{ task.processName }}</span>
                    </td>
                    <td>{{ task.quantity }} {{ task.unit }}</td>
                    <td>
                      {{
                        sheetAxisSteps[sheetAxisTaskState(task).activeIndex] ||
                        "下料"
                      }}
                    </td>
                    <td>
                      <span
                        class="sheet-axis-status"
                        :class="
                          sheetAxisStatus(
                            task,
                            sheetAxisTaskState(task).activeIndex,
                          ).className
                        "
                        >{{
                          sheetAxisStatus(
                            task,
                            sheetAxisTaskState(task).activeIndex,
                          ).label
                        }}</span
                      >
                    </td>
                    <td>
                      <button
                        class="text-button"
                        type="button"
                        :disabled="busy"
                        data-ai-action="workshop.sheet-axis.task.open"
                        @click="openTask(task)"
                      >
                        <Eye /> 查看任务
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </details>
        </div>
        <div v-else class="table-scroll sheet-axis-process-table">
          <table class="data-table">
            <thead>
              <tr>
                <th>产品</th>
                <th>生产任务</th>
                <th>数量</th>
                <th>加工机器</th>
                <th>排单时间</th>
                <th>工序状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="task in sheetAxisTasks" :key="task.taskNo">
                <td>
                  <strong>{{
                    task.productName || displayProduct(task).productName || "-"
                  }}</strong
                  ><span>{{
                    task.productNo || displayProduct(task).productCode || "-"
                  }}</span>
                </td>
                <td>
                  <strong>{{ task.taskNo }}</strong
                  ><span>{{ task.orderNo || "文本任务单" }}</span>
                </td>
                <td>
                  {{ task.quantity }} {{ task.unit
                  }}<small
                    >可登记
                    {{
                      sheetAxisRemaining(
                        task,
                        sheetAxisSteps.indexOf(sheetAxisNode),
                      )
                    }}
                    {{ task.unit }}</small
                  >
                </td>
                <td>{{ task.device || "未预约设备" }}</td>
                <td>{{ displayDate(task.plannedStart) }}</td>
                <td>
                  <span
                    class="sheet-axis-status"
                    :class="
                      sheetAxisStatus(
                        task,
                        sheetAxisSteps.indexOf(sheetAxisNode),
                      ).className
                    "
                    >{{
                      sheetAxisStatus(
                        task,
                        sheetAxisSteps.indexOf(sheetAxisNode),
                      ).label
                    }}</span
                  >
                </td>
                <td>
                  <button
                    class="primary-button sheet-axis-action-button"
                    type="button"
                    :disabled="
                      busy ||
                      sheetAxisStatus(
                        task,
                        sheetAxisSteps.indexOf(sheetAxisNode),
                      ).disabled
                    "
                    :title="
                      sheetAxisStatus(
                        task,
                        sheetAxisSteps.indexOf(sheetAxisNode),
                      ).disabled
                        ? sheetAxisStatus(
                            task,
                            sheetAxisSteps.indexOf(sheetAxisNode),
                          ).actionLabel
                        : '登记当前工序完成数量'
                    "
                    data-ai-action="workshop.sheet-axis.process.complete"
                    @click="
                      openSheetAxisCompletion(
                        task,
                        sheetAxisSteps.indexOf(sheetAxisNode),
                      )
                    "
                  >
                    <CheckCircle2 />
                    {{
                      sheetAxisStatus(
                        task,
                        sheetAxisSteps.indexOf(sheetAxisNode),
                      ).actionLabel
                    }}
                  </button>
                </td>
              </tr>
              <tr v-if="!loading && !loadError && !sheetAxisTasks.length">
                <td colspan="7" class="empty-table">当前工序没有任务</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <div class="table-scroll production-schedule-table-scroll">
        <table class="data-table production-task-table">
          <thead>
            <tr>
              <th>排序</th>
              <th>任务单号</th>
              <th>客户 / 项目</th>
              <th>产品</th>
              <th>资源</th>
              <th>计划开始</th>
              <th>预计完成</th>
              <th>状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(task, index) in scheduleRows"
              :key="task.taskNo"
              class="clickable-row"
              tabindex="0"
              :aria-disabled="busy || undefined"
              :aria-label="`打开生产任务单 ${task.taskNo}`"
              :data-task-no="task.taskNo"
              @click="openTaskFromRow($event, task)"
              @keydown="handleTaskRowKeydown($event, task)"
            >
              <td>
                <b>{{ index + 1 }}</b>
              </td>
              <td>
                <strong>{{ task.taskNo }}</strong
                ><span>{{ task.orderNo || "文本任务单" }}</span>
              </td>
              <td>
                <strong>{{
                  task.productionTaskSheet?.customerName ||
                  task.detail?.productionTaskSheet?.customerName ||
                  "-"
                }}</strong
                ><span>{{
                  task.productionTaskSheet?.projectName ||
                  task.detail?.productionTaskSheet?.projectName ||
                  "-"
                }}</span>
              </td>
              <td>
                <strong>{{
                  task.productName || displayProduct(task).productName || "-"
                }}</strong
                ><span>{{
                  task.productNo || displayProduct(task).productCode || "-"
                }}</span>
              </td>
              <td>
                <strong>{{
                  task.device || task.assemblyGroup || "待预约"
                }}</strong
                ><span
                  >{{
                    task.reservations?.filter(
                      (item) => item.status !== "released",
                    ).length || 0
                  }}
                  条有效预约</span
                >
              </td>
              <td>{{ displayDate(task.plannedStart) }}</td>
              <td>{{ displayDate(task.expectedFinish) }}</td>
              <td>
                <StatusBadge
                  :status="task.status"
                  :label="task.statusLabel"
                /><small v-if="!taskCanOperate(task)" class="task-hold-note">{{
                  taskHoldReason(task)
                }}</small>
              </td>
              <td>
                <div class="row-actions">
                  <button
                    v-if="task.status === 'queued'"
                    class="icon-button"
                    type="button"
                    :title="
                      taskCanOperate(task) ? '预约资源' : taskHoldReason(task)
                    "
                    :disabled="busy || !taskCanOperate(task)"
                    @click.stop="openReservation(task)"
                  >
                    <CalendarClock /></button
                  ><button
                    class="icon-button"
                    type="button"
                    title="打开详情"
                    :disabled="busy"
                    @click.stop="openTask(task)"
                  >
                    <ClipboardCheck />
                  </button>
                </div>
              </td>
            </tr>
            <tr v-if="!loading && !loadError && !scheduleRows.length">
              <td colspan="9" class="empty-table">
                当前筛选条件下没有排产任务
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
    <template v-else>
      <div class="list-toolbar production-resource-toolbar">
        <div class="resource-toolbar-summary">
          <strong>资源与故障</strong
          ><span>预约锁定产能，故障处理会同步影响排产。</span>
        </div>
        <label
          ><span>资源状态</span
          ><select
            v-model="resourceStatusFilter"
            data-ai-field="workshop.resource-status"
          >
            <option
              v-for="item in resourceStatusOptions"
              :key="item.id"
              :value="item.id"
            >
              {{ item.label }}（{{ resourceStatusCount(item.id) }}）
            </option>
          </select></label
        >
        <button
          class="secondary-button"
          type="button"
          :disabled="busy"
          data-ai-action="workshop.resource.create"
          @click="openResource()"
        >
          <Plus /> 新增资源
        </button>
      </div>
      <p v-if="loadError || error" class="inline-alert is-error" role="alert"><span>{{ loadError || error }}</span><button v-if="loadError" class="text-button" type="button" :disabled="loading" @click="load">{{ loading ? "重试中" : "重试" }}</button></p>
      <div class="workshop-resource-strip" aria-live="polite">
        <article
          v-for="resource in visibleResources"
          :key="resource.resourceNo"
          :class="{
            'is-deleted': resourceLifecycleStatus(resource) === 'deleted',
            'is-inactive': resourceLifecycleStatus(resource) === 'inactive',
          }"
        >
          <div class="resource-card-main">
            <strong>{{ resource.name }}</strong
            ><span
              >{{ resource.resourceTypeLabel }} · 容量 {{ resource.capacity }} ·
              {{ resource.dailyHours }}h/日</span
            ><small
              >{{ resource.activeReservationCount || 0 }} 条有效预约</small
            >
          </div>
          <StatusBadge
            :status="
              resourceLifecycleStatus(resource) === 'active'
                ? 'completed'
                : resourceLifecycleStatus(resource) === 'inactive'
                  ? 'warning'
                  : 'blocked'
            "
            :label="
              resource.lifecycleStatusLabel ||
              (resourceLifecycleStatus(resource) === 'active'
                ? '可用'
                : resourceLifecycleStatus(resource) === 'inactive'
                  ? '已停用'
                  : resourceLifecycleStatus(resource) === 'deleted'
                    ? '已删除'
                    : '故障中')
            "
          />
          <div class="row-actions resource-card-actions">
            <button
              v-if="resourceLifecycleStatus(resource) !== 'deleted'"
              class="icon-button"
              type="button"
              title="编辑资源"
              :disabled="busy"
              data-ai-action="workshop.resource.edit"
              @click="openResource(resource)"
            >
              <Settings2 />
            </button>
            <button
              v-if="resourceLifecycleStatus(resource) === 'active'"
              class="icon-button"
              type="button"
              title="停用资源"
              :disabled="busy"
              data-ai-action="workshop.resource.deactivate"
              @click="openResourceConfirm('deactivate', resource)"
            >
              <Power />
            </button>
            <button
              v-else-if="resourceLifecycleStatus(resource) === 'inactive'"
              class="icon-button success"
              type="button"
              title="启用资源"
              :disabled="busy"
              data-ai-action="workshop.resource.activate"
              @click="openResourceConfirm('activate', resource)"
            >
              <Play />
            </button>
            <button
              v-if="resourceLifecycleStatus(resource) === 'deleted'"
              class="icon-button success"
              type="button"
              title="恢复已删除资源"
              :disabled="busy"
              data-ai-action="workshop.resource.restore"
              @click="openResourceConfirm('restore', resource)"
            >
              <RotateCcw />
            </button>
            <button
              v-if="resourceLifecycleStatus(resource) !== 'deleted'"
              class="icon-button danger"
              type="button"
              title="移入回收站"
              :disabled="busy"
              data-ai-action="workshop.resource.delete"
              @click="openResourceConfirm('delete', resource)"
            >
              <Trash2 />
            </button>
            <button
              v-if="resourceLifecycleStatus(resource) === 'active'"
              class="icon-button danger"
              type="button"
              title="登记故障"
              :disabled="busy || resource.hasActiveFault"
              data-ai-action="workshop.resource.fault"
              @click="openFault(resource)"
            >
              <AlertTriangle />
            </button>
          </div>
        </article>
        <p v-if="!loading && !loadError && !visibleResources.length" class="empty-copy">
          当前状态下没有资源。可切换资源状态或新增资源。
        </p>
      </div>
      <section class="unframed-section">
        <div class="section-title-row">
          <div>
            <h2>设备故障记录</h2>
            <p>故障影响与预约释放或顺延结果均由服务端保留。</p>
          </div>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>资源</th>
                <th>原因</th>
                <th>开始时间</th>
                <th>影响</th>
                <th>记录人</th>
                <th>恢复</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="fault in faults.filter(
                  (item) => item.workshop === workshop,
                )"
                :key="fault.id"
              >
                <td>
                  <strong>{{ fault.resourceName }}</strong
                  ><span>{{ fault.resourceNo }}</span>
                </td>
                <td>{{ fault.reason }}</td>
                <td>{{ displayDate(fault.startedAt) }}</td>
                <td>
                  {{
                    fault.impactDetail.action === "delay"
                      ? `顺延 ${fault.impactDetail.delayHours} 小时`
                      : "释放预约"
                  }}
                </td>
                <td>{{ fault.recordedBy }}</td>
                <td>
                  {{
                    fault.recoveredAt
                      ? displayDate(fault.recoveredAt)
                      : "未恢复"
                  }}
                </td>
                <td>
                  <button
                    v-if="!fault.recoveredAt"
                    class="text-button"
                    type="button"
                    :disabled="busy"
                    data-ai-action="workshop.fault.recover"
                    @click="recover(fault)"
                  >
                    <RotateCcw /> 恢复资源
                  </button>
                </td>
              </tr>
              <tr v-if="!loading && !loadError && !faults.some((item) => item.workshop === workshop)">
                <td colspan="7" class="empty-table">当前车间暂无故障记录</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <Teleport to="body"
      ><div v-if="taskDrawerOpen" class="production-task-drawer-layer">
        <button
          type="button"
          class="production-task-drawer-backdrop"
          aria-label="关闭生产任务单"
          tabindex="-1"
          v-backdrop-dismiss="requestTaskDrawerClose"
        />
        <aside
          ref="taskDrawerRef"
          class="production-task-drawer"
          role="dialog"
          aria-modal="true"
          :aria-labelledby="taskDrawerTitleId"
          :aria-busy="busy || undefined"
          tabindex="-1"
          @keydown="handleTaskDrawerKeydown"
        >
          <header class="production-task-drawer-header">
            <div>
              <span class="page-kicker">生产任务单</span>
              <h2 :id="taskDrawerTitleId">
                {{
                  taskCreateMode
                    ? "新建生产任务单"
                    : taskSheet.projectName ||
                      selectedTask?.taskNo ||
                      "生产任务单"
                }}
              </h2>
              <div class="detail-subline">
                <span>{{
                  taskCreateMode ? "待保存" : selectedTask?.taskNo
                }}</span
                ><StatusBadge
                  v-if="selectedTask"
                  :status="selectedTask.status"
                  :label="selectedTask.statusLabel"
                />
              </div>
            </div>
            <div class="row-actions">
              <button
                type="button"
                v-if="!taskCreateMode && !taskDrawerEditing"
                class="secondary-button"
                :disabled="busy"
                @click="beginTaskDrawerEdit"
              >
                编辑</button
              ><button
                type="button"
                class="icon-button"
                :title="busy ? '保存中，请稍候' : '关闭'"
                :aria-label="busy ? '保存中，请稍候' : '关闭生产任务单'"
                :disabled="busy"
                data-dialog-initial
                data-ai-action="workshop.task.close"
                @click="requestTaskDrawerClose"
              >
                <X />
              </button>
            </div>
          </header>
          <nav
            class="detail-tabs production-task-tabs"
            role="tablist"
            aria-label="生产任务页签"
          >
            <button
              type="button"
              v-for="tab in processTabs"
              :key="tab.id"
              :ref="(element) => setTaskDrawerTabRef(tab.id, element)"
              :id="'production-task-tab-' + tab.id"
              :aria-controls="'production-task-panel-' + tab.id"
              :aria-selected="taskDrawerTab === tab.id"
              :tabindex="taskDrawerTab === tab.id ? 0 : -1"
              role="tab"
              :class="{ active: taskDrawerTab === tab.id }"
              @keydown="handleTaskDrawerTabKeydown($event, tab)"
              @click="taskDrawerTab = tab.id"
            >
              {{ tab.label }}
            </button>
          </nav>
          <p v-if="taskDrawerError" class="inline-alert is-error" role="alert">
            {{ taskDrawerError }}
          </p>
          <div class="production-task-drawer-scroll">
            <section
              v-if="taskDrawerTab === 'basic'"
              id="production-task-panel-basic"
              class="form-section"
              role="tabpanel"
              aria-labelledby="production-task-tab-basic"
            >
              <div class="section-title-row">
                <div><h3>基础信息</h3></div>
              </div>
              <div class="form-grid columns-3 production-task-fields">
                <label
                  ><span>任务类型</span
                  ><select
                    :value="taskCustomerMode"
                    :disabled="
                      !taskDrawerEditing || Boolean(selectedTask?.orderNo)
                    "
                    @change="changeTaskCustomerMode($event.target.value)"
                  >
                    <option value="external">外部客户任务</option>
                    <option value="internal">内部任务</option>
                  </select></label
                >
                <div class="span-2">
                  <CrmCustomerPicker
                    v-if="taskCustomerMode === 'external'"
                    :model-value="taskSheetCrmCustomer"
                    :required="!selectedTask?.orderNo"
                    :disabled="
                      !taskDrawerEditing || Boolean(selectedTask?.orderNo)
                    "
                    label="客户名称"
                    @select="handleTaskSheetCustomerSelect"
                  /><label v-else
                    ><span>客户名称</span><input value="内部需求" disabled
                  /></label>
                </div>
                <label
                  ><span>合同</span
                  ><input
                    v-model="taskSheet.contract"
                    :disabled="!taskDrawerEditing" /></label
                ><label
                  ><span>日期</span
                  ><input
                    v-model="taskSheet.taskDate"
                    type="date"
                    :disabled="!taskDrawerEditing" /></label
                ><label
                  ><span>项目名称</span
                  ><input
                    v-model="taskSheet.projectName"
                    :disabled="!taskDrawerEditing" /></label
                ><label
                  ><span>业务员</span
                  ><input
                    v-model="taskSheet.sales"
                    :disabled="!taskDrawerEditing" /></label
                ><label
                  ><span>制单人</span
                  ><input
                    v-model="taskSheet.createdBy"
                    :disabled="!taskDrawerEditing" /></label
                ><label
                  ><span>订单类型</span
                  ><input
                    v-model="taskSheet.orderType"
                    :disabled="!taskDrawerEditing" /></label
                ><label
                  ><span>质保期</span
                  ><input
                    v-model="taskSheet.warrantyPeriod"
                    :disabled="!taskDrawerEditing" /></label
                ><label
                  ><span>包装方式</span
                  ><input
                    v-model="taskSheet.packagingMethod"
                    :disabled="!taskDrawerEditing" /></label
                ><label v-if="selectedTask"
                  ><span>车间</span
                  ><input :value="selectedTask.workshopLabel" disabled /></label
                ><label v-if="selectedTask"
                  ><span>工序</span
                  ><input :value="selectedTask.processName" disabled /></label
                ><label v-if="selectedTask"
                  ><span>任务状态</span
                  ><input :value="selectedTask.statusLabel" disabled
                /></label>
              </div>
              <section
                v-if="selectedTask"
                class="task-audit-panel data-subsection"
                aria-label="生产任务附件"
              >
                <div class="section-title-row">
                  <div>
                    <h4>任务附件</h4>
                    <p>图纸、照片和交接资料均从服务端保留。</p>
                  </div>
                  <span v-if="taskFiles(selectedTask).length" class="form-hint"
                    >{{ taskFiles(selectedTask).length }} 个文件</span
                  >
                </div>
                <div
                  v-if="taskFiles(selectedTask).length"
                  class="drawing-file-list"
                >
                  <div
                    v-for="(file, index) in taskFiles(selectedTask)"
                    :key="attachmentLabel(file, index) + '-' + index"
                    class="drawing-file-row"
                  >
                    <FileImage /><span>{{ attachmentLabel(file, index) }}</span
                    ><button
                      class="text-button"
                      type="button"
                      data-ai-action="workshop.task.attachment.open"
                      :aria-label="'查看 ' + attachmentLabel(file, index)"
                      @click="
                        openTaskAttachments(
                          selectedTask,
                          taskFiles(selectedTask),
                          file,
                        )
                      "
                    >
                      <Eye /> 查看
                    </button>
                  </div>
                </div>
                <p v-else class="empty-copy">暂无任务附件</p>
              </section>
            </section>
            <section
              v-else-if="taskDrawerTab === 'products'"
              id="production-task-panel-products"
              class="form-section"
              role="tabpanel"
              aria-labelledby="production-task-tab-products"
            >
              <div class="section-title-row">
                <div><h3>产品明细</h3></div>
                <button
                  type="button"
                  v-if="taskDrawerEditing"
                  class="secondary-button"
                  @click="addProduct"
                >
                  <Plus /> 新增产品
                </button>
              </div>
              <div class="table-scroll production-sheet-products">
                <table class="data-table">
                  <thead>
                    <tr>
                      <th>产品代码</th>
                      <th>自制外购</th>
                      <th>产品名称</th>
                      <th>规格型号</th>
                      <th>单位</th>
                      <th>数量</th>
                      <th>纳期</th>
                      <th>定制</th>
                      <th>发货方式</th>
                      <th>标签内容</th>
                      <th>品牌型号</th>
                      <th>定制内容</th>
                      <th>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr
                      v-for="(product, index) in taskSheet.products"
                      :key="index"
                    >
                      <td>
                        <input
                          v-model="product.productCode"
                          :disabled="!taskDrawerEditing"
                        />
                      </td>
                      <td>
                        <input
                          v-model="product.makeBuy"
                          :disabled="!taskDrawerEditing"
                        />
                      </td>
                      <td>
                        <input
                          v-model="product.productName"
                          :disabled="!taskDrawerEditing"
                        />
                      </td>
                      <td>
                        <input
                          v-model="product.specification"
                          :disabled="!taskDrawerEditing"
                        />
                      </td>
                      <td>
                        <input
                          v-model="product.unit"
                          :disabled="!taskDrawerEditing"
                        />
                      </td>
                      <td>
                        <input
                          v-model="product.quantity"
                          :disabled="!taskDrawerEditing"
                        />
                      </td>
                      <td>
                        <input
                          v-model="product.dueDate"
                          type="date"
                          :disabled="!taskDrawerEditing"
                        />
                      </td>
                      <td>
                        <input
                          v-model="product.customized"
                          :disabled="!taskDrawerEditing"
                        />
                      </td>
                      <td>
                        <input
                          v-model="product.shippingMethod"
                          :disabled="!taskDrawerEditing"
                        />
                      </td>
                      <td>
                        <input
                          v-model="product.labelContent"
                          :disabled="!taskDrawerEditing"
                        />
                      </td>
                      <td>
                        <input
                          v-model="product.brandModel"
                          :disabled="!taskDrawerEditing"
                        />
                      </td>
                      <td>
                        <input
                          v-model="product.customContent"
                          :disabled="!taskDrawerEditing"
                        />
                      </td>
                      <td>
                        <button
                          type="button"
                          v-if="taskDrawerEditing"
                          class="icon-button danger"
                          title="删除产品"
                          :disabled="taskSheet.products.length === 1"
                          @click="removeProduct(index)"
                        >
                          <X />
                        </button>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>
            <section
              v-else-if="taskDrawerTab === 'process'"
              id="production-task-panel-process"
              class="form-section"
              role="tabpanel"
              aria-labelledby="production-task-tab-process"
            >
              <div class="section-title-row">
                <div>
                  <h3>生产流程</h3>
                  <p>接单 → 备料 → 排单 → 生产 → 检验 → 交接</p>
                </div>
              </div>
              <div class="production-process-steps">
                <div
                  v-for="step in [
                    { id: 'accept', label: '接单' },
                    { id: 'material', label: '备料' },
                    { id: 'schedule', label: '排单' },
                    { id: 'produce', label: '生产' },
                    { id: 'quality', label: '检验' },
                    { id: 'handoff', label: '交接' },
                  ]"
                  :key="step.id"
                  class="production-process-step"
                  :class="{
                    active:
                      selectedTask &&
                      ((step.id === 'produce' &&
                        ['in_progress', 'inspection', 'rework'].includes(
                          selectedTask.status,
                        )) ||
                        (step.id === 'quality' &&
                          ['inspection', 'completed', 'handoff'].includes(
                            selectedTask.status,
                          )) ||
                        (step.id === 'handoff' &&
                          selectedTask.status === 'handoff')),
                  }"
                >
                  <span>{{ step.label }}</span
                  ><small>{{
                    selectedTask
                      ? step.id === "quality"
                        ? selectedTask.inspectionResult || "待处理"
                        : step.id === "handoff"
                          ? selectedTask.status === "handoff"
                            ? "已交接"
                            : "待交接"
                          : step.id === "produce"
                            ? selectedTask.statusLabel
                            : "已记录"
                      : "保存任务单后办理"
                  }}</small>
                </div>
              </div>
              <p
                v-if="selectedTask && !taskCanOperate(selectedTask)"
                class="inline-alert"
              >
                {{ taskHoldReason(selectedTask) }}，接单后可预约资源和推进生产。
              </p>
              <div v-if="selectedTask" class="process-action-bar">
                <button
                  type="button"
                  v-if="selectedTask.status === 'queued'"
                  class="secondary-button"
                  :disabled="busy || !taskCanOperate(selectedTask)"
                  :title="
                    taskCanOperate(selectedTask)
                      ? '预约资源'
                      : taskHoldReason(selectedTask)
                  "
                  @click="openReservation(selectedTask)"
                >
                  <CalendarClock /> 预约资源</button
                ><button
                  type="button"
                  v-if="selectedTask.status === 'queued'"
                  class="primary-button"
                  :disabled="busy || !taskCanOperate(selectedTask)"
                  :title="
                    taskCanOperate(selectedTask)
                      ? '开始生产'
                      : taskHoldReason(selectedTask)
                  "
                  @click="simpleAction(selectedTask, 'start')"
                >
                  <Play /> 开始生产</button
                ><button
                  type="button"
                  v-if="selectedTask.status === 'in_progress'"
                  class="primary-button"
                  :disabled="busy || !taskCanOperate(selectedTask)"
                  @click="openComplete(selectedTask)"
                >
                  <CheckCircle2 /> 登记完工</button
                ><button
                  type="button"
                  v-if="selectedTask.status === 'inspection'"
                  class="primary-button"
                  :disabled="busy || !taskCanOperate(selectedTask)"
                  @click="openInspection(selectedTask)"
                >
                  <ClipboardCheck /> 登记检验</button
                ><button
                  type="button"
                  v-if="selectedTask.status === 'rework'"
                  class="danger-button"
                  :disabled="busy || !taskCanOperate(selectedTask)"
                  @click="
                    simpleAction(selectedTask, 'rework', {
                      note: '按检验意见重新生产',
                    })
                  "
                >
                  <RotateCcw /> 开始返工</button
                ><button
                  type="button"
                  v-if="selectedTask.status === 'completed'"
                  class="primary-button"
                  :disabled="busy || !taskCanOperate(selectedTask)"
                  @click="simpleAction(selectedTask, 'handoff')"
                >
                  <ClipboardCheck /> 完成交接
                </button>
              </div>
              <div
                v-if="selectedTask"
                class="task-process-history data-subsection"
                aria-label="车间过程记录"
              >
                <div class="section-title-row">
                  <div>
                    <h4>过程记录</h4>
                    <p>生产、检验和交接操作由服务端留痕。</p>
                  </div>
                  <span class="form-hint"
                    >{{ taskHistory(selectedTask).length }} 条</span
                  >
                </div>
                <div v-if="taskHistory(selectedTask).length" class="timeline">
                  <article
                    v-for="(record, index) in taskHistory(selectedTask)"
                    :key="record.id || historyAction(record) + '-' + index"
                  >
                    <span aria-hidden="true"></span>
                    <div>
                      <strong>{{ historyAction(record) }}</strong>
                      <p v-if="historyNote(record)">
                        {{ historyNote(record) }}
                      </p>
                      <small
                        >{{ record.actorName || record.actor || "系统" }} ·
                        {{
                          displayDate(record.createdAt || record.time)
                        }}</small
                      >
                      <div v-if="historyFiles(record).length" class="file-list">
                        <button
                          v-for="(file, fileIndex) in historyFiles(record)"
                          :key="
                            attachmentLabel(file, fileIndex) + '-' + fileIndex
                          "
                          class="text-button"
                          type="button"
                          data-ai-action="workshop.task.history.attachment.open"
                          :aria-label="
                            '查看 ' + attachmentLabel(file, fileIndex)
                          "
                          @click="
                            openTaskAttachments(
                              selectedTask,
                              historyFiles(record),
                              file,
                            )
                          "
                        >
                          <Eye /> {{ attachmentLabel(file, fileIndex) }}
                        </button>
                      </div>
                    </div>
                  </article>
                </div>
                <p v-else class="empty-copy">暂无车间过程记录</p>
              </div>
            </section>
            <section
              v-else
              id="production-task-panel-resources"
              class="form-section"
              role="tabpanel"
              aria-labelledby="production-task-tab-resources"
            >
              <div class="section-title-row">
                <div><h3>资源与排产</h3></div>
              </div>
              <div class="form-grid columns-2">
                <label
                  ><span>资源</span
                  ><input
                    :value="
                      selectedTask?.device ||
                      selectedTask?.assemblyGroup ||
                      '待预约'
                    "
                    disabled /></label
                ><label
                  ><span>计划开始</span
                  ><input
                    :value="displayDate(selectedTask?.plannedStart)"
                    disabled /></label
                ><label
                  ><span>预计完成</span
                  ><input
                    :value="displayDate(selectedTask?.expectedFinish)"
                    disabled /></label
                ><label
                  ><span>完成数量</span
                  ><input
                    :value="`${selectedTask?.completedQuantity || 0} / ${selectedTask?.quantity || 0} ${selectedTask?.unit || ''}`"
                    disabled
                /></label>
              </div>
              <div
                v-if="selectedTask?.reservations?.length"
                class="reservation-tags"
              >
                <button
                  type="button"
                  v-for="reservation in selectedTask.reservations.filter(
                    (item) => item.status !== 'released',
                  )"
                  :key="reservation.id"
                  class="text-button"
                  @click="releaseReservation(reservation.id)"
                >
                  {{ reservation.resourceName }} ·
                  {{ reservation.statusLabel }} <Unlock />
                </button>
              </div>
            </section>
          </div>
          <footer class="production-task-drawer-footer">
            <button
              type="button"
              class="secondary-button"
              :disabled="busy"
              @click="requestTaskDrawerClose"
            >
              关闭</button
            ><button
              type="button"
              v-if="taskDrawerEditing"
              class="primary-button"
              :disabled="busy"
              @click="saveTaskSheet"
            >
              <Save /> {{ busy ? "保存中" : "保存任务单" }}
            </button>
          </footer>
        </aside>
      </div></Teleport
    >
    <UnsavedChangesDialog
      :open="taskDiscardConfirmOpen"
      message="当前生产任务单尚未保存，离开后本次修改不会保留。"
      fallback-focus-selector="[data-ai-action='workshop.task.close']"
      @cancel="continueTaskDrawerEditing"
      @confirm="confirmTaskDrawerDiscard"
    />
    <ContractScanViewer
      v-if="taskAttachmentViewer"
      :open="Boolean(taskAttachmentViewer)"
      :order="taskAttachmentOrder(taskAttachmentViewer.task)"
      :files="taskAttachmentViewer.files"
      :initial-file="taskAttachmentViewer.initialFile"
      title="生产任务附件"
      empty-title="暂无任务附件"
      empty-description="该任务当前没有登记可查看的附件。"
      @close="taskAttachmentViewer = null"
    />

    <ModalDialog
      v-if="resourceOpen"
      :title="resourceDialogTitle"
      :busy="busy"
      @close="closeResourceEditor"
      ><p v-if="resourceEditorError" class="inline-alert is-error" role="alert">
        {{ resourceEditorError }}
      </p>
      <div class="form-grid columns-2">
        <label
          ><span>所属车间</span
          ><select
            v-model="resourceForm.workshop"
            :disabled="Boolean(resourceEditTarget?.activeReservationCount)"
          >
            <option v-for="item in workshops" :key="item.id" :value="item.id">
              {{ item.label }}
            </option>
          </select></label
        ><label
          ><span>资源类型</span
          ><select v-model="resourceForm.resourceType">
            <option value="device">设备</option>
            <option value="group">班组</option>
            <option value="staff">人员池</option>
          </select></label
        ><label class="span-2"
          ><span>资源名称</span
          ><select
            v-if="
              resourceForm.workshop === 'assembly' &&
              resourceAssemblyGroups.length
            "
            v-model="resourceForm.name"
          >
            <option v-for="name in resourceAssemblyGroups" :key="name">
              {{ name }}
            </option></select
          ><input v-else v-model.trim="resourceForm.name" /></label
        ><label
          ><span>并行容量</span
          ><input
            v-model.number="resourceForm.capacity"
            type="number"
            min="1" /></label
        ><label
          ><span>每日工时</span
          ><input
            v-model.number="resourceForm.dailyHours"
            type="number"
            min="0.01"
            max="24"
            step="0.5"
        /></label>
        <p v-if="resourceEditTarget" class="form-hint span-2">
          资源编号：{{
            resourceEditTarget.resourceNo
          }}。已有有效预约时不能切换所属车间。
        </p>
      </div>
      <template #footer
        ><button
          class="secondary-button"
          type="button"
          @click="closeResourceEditor"
        >
          取消</button
        ><button
          class="primary-button"
          type="button"
          :disabled="busy || !resourceForm.name"
          data-ai-action="workshop.resource.save"
          @click="saveResource"
        >
          <Save /> {{ busy ? "保存中" : "保存资源" }}
        </button></template
      ></ModalDialog
    >
    <ModalDialog
      v-if="resourceConfirm"
      :title="resourceConfirmTitle"
      :busy="busy"
      @close="closeResourceConfirm"
      ><p
        v-if="resourceConfirmError"
        class="inline-alert is-error"
        role="alert"
      >
        {{ resourceConfirmError }}
      </p>
      <p class="confirm-copy">
        {{
          resourceConfirm.action === "deactivate"
            ? `确认停用资源“${resourceConfirm.resource.name}”？停用后不会出现在新的预约选择中。`
            : resourceConfirm.action === "activate"
              ? `确认启用资源“${resourceConfirm.resource.name}”？启用后可继续预约。`
              : resourceConfirm.action === "delete"
                ? `确认将资源“${resourceConfirm.resource.name}”移入回收站？历史预约和故障记录会保留。`
                : `确认恢复资源“${resourceConfirm.resource.name}”？恢复后资源会重新启用。`
        }}
      </p>
      <template #footer
        ><button
          class="secondary-button"
          type="button"
          :disabled="busy"
          @click="closeResourceConfirm"
        >
          取消</button
        ><button
          :class="
            resourceConfirm.action === 'delete' ||
            resourceConfirm.action === 'deactivate'
              ? 'danger-button'
              : 'primary-button'
          "
          type="button"
          :disabled="busy"
          data-ai-action="workshop.resource.confirm"
          @click="confirmResourceAction"
        >
          {{
            busy
              ? "处理中"
              : resourceConfirm.action === "delete"
                ? "确认移入回收站"
                : resourceConfirm.action === "deactivate"
                  ? "确认停用"
                  : resourceConfirm.action === "activate"
                    ? "确认启用"
                    : "确认恢复"
          }}
        </button></template
      ></ModalDialog
    >
    <ModalDialog
      v-if="reservationTarget"
      title="预约车间资源"
      :busy="busy"
      @close="reservationTarget = null"
      ><p
        v-if="modalErrors.reservation"
        class="inline-alert is-error"
        role="alert"
      >
        {{ modalErrors.reservation }}
      </p>
      <div class="form-grid columns-2">
        <label class="span-2"
          ><span>车间资源</span
          ><select v-model="reservationForm.resourceNo">
            <option value="">选择可用资源</option>
            <option
              v-for="resource in visibleResources.filter(
                (item) => !item.hasActiveFault,
              )"
              :key="resource.resourceNo"
              :value="resource.resourceNo"
            >
              {{ resource.name }} · {{ resource.resourceTypeLabel }}
            </option>
          </select></label
        ><label
          ><span>计划开始</span
          ><input
            v-model="reservationForm.plannedStart"
            type="datetime-local" /></label
        ><label
          ><span>计划结束</span
          ><input
            v-model="reservationForm.plannedEnd"
            type="datetime-local" /></label
        ><label
          ><span>占用容量</span
          ><input
            v-model.number="reservationForm.quantity"
            type="number"
            min="1"
        /></label>
      </div>
      <template #footer
        ><button
          type="button"
          class="secondary-button"
          :disabled="busy"
          @click="reservationTarget = null"
        >
          取消</button
        ><button
          type="button"
          class="primary-button"
          :disabled="
            busy ||
            !reservationForm.resourceNo ||
            !reservationForm.plannedStart ||
            !reservationForm.plannedEnd
          "
          @click="reserve"
        >
          {{ busy ? "预约中" : "锁定预约" }}
        </button></template
      ></ModalDialog
    >
    <ModalDialog
      v-if="sheetAxisCompletionTarget"
      :title="`钣金车间 · ${sheetAxisSteps[sheetAxisCompletionTarget.processIndex] || '工序'}登记`"
      :busy="busy"
      @close="sheetAxisCompletionTarget = null"
      ><p
        v-if="modalErrors.sheetAxis"
        class="inline-alert is-error"
        role="alert"
      >
        {{ modalErrors.sheetAxis }}
      </p>
      <div class="sheet-axis-completion-modal">
        <div class="sheet-axis-completion-summary">
          <div>
            <span>生产任务</span
            ><strong>{{ sheetAxisCompletionTarget.task.taskNo }}</strong>
          </div>
          <div>
            <span>产品</span
            ><strong>{{
              sheetAxisCompletionTarget.task.productName ||
              displayProduct(sheetAxisCompletionTarget.task).productName ||
              "-"
            }}</strong>
          </div>
          <div>
            <span>需求数量</span
            ><strong
              >{{ sheetAxisCompletionTarget.task.quantity }}
              {{ sheetAxisCompletionTarget.task.unit }}</strong
            >
          </div>
          <div>
            <span>当前可登记</span
            ><strong
              >{{
                sheetAxisRemaining(
                  sheetAxisCompletionTarget.task,
                  sheetAxisCompletionTarget.processIndex,
                )
              }}
              {{ sheetAxisCompletionTarget.task.unit }}</strong
            >
          </div>
        </div>
        <div class="form-grid columns-2">
          <label
            ><span>实际完成数量</span
            ><input
              v-model.number="sheetAxisCompletionForm.quantity"
              type="number"
              min="1"
              step="1"
              :max="
                sheetAxisRemaining(
                  sheetAxisCompletionTarget.task,
                  sheetAxisCompletionTarget.processIndex,
                )
              "
              data-ai-field="workshop.sheet-axis.quantity" /></label
          ><label class="span-2"
            ><span>过程说明</span
            ><textarea
              v-model.trim="sheetAxisCompletionForm.note"
              rows="3"
              placeholder="填写本节点操作摘要、异常或返工原因（可选）"
            />
          </label>
        </div>
        <p class="form-hint">
          数量达到当前节点可交付数后自动流转到下一道工序；最后一道完成后标记为已移交。
        </p>
      </div>
      <template #footer
        ><button
          class="secondary-button"
          type="button"
          :disabled="busy"
          @click="sheetAxisCompletionTarget = null"
        >
          取消</button
        ><button
          class="primary-button"
          type="button"
          :disabled="busy"
          data-ai-action="workshop.sheet-axis.quantity.save"
          @click="saveSheetAxisCompletion"
        >
          <Save /> {{ busy ? "保存中" : "保存完成登记" }}
        </button></template
      ></ModalDialog
    >
    <ModalDialog
      v-if="faultTarget"
      title="登记资源故障"
      :busy="busy"
      @close="faultTarget = null"
      ><p v-if="modalErrors.fault" class="inline-alert is-error" role="alert">
        {{ modalErrors.fault }}
      </p>
      <div class="form-grid columns-2">
        <label class="span-2"
          ><span>故障原因</span
          ><textarea v-model.trim="faultForm.reason" rows="3" /></label
        ><label
          ><span>故障开始时间</span
          ><input v-model="faultForm.startedAt" type="datetime-local" /></label
        ><label
          ><span>预约处理</span
          ><select v-model="faultForm.impactAction">
            <option value="delay">顺延关联预约</option>
            <option value="release">释放关联预约</option>
          </select></label
        ><label v-if="faultForm.impactAction === 'delay'"
          ><span>顺延小时</span
          ><input
            v-model.number="faultForm.delayHours"
            type="number"
            min="0.01"
            step="0.5"
        /></label>
      </div>
      <template #footer
        ><button
          type="button"
          class="secondary-button"
          :disabled="busy"
          @click="faultTarget = null"
        >
          取消</button
        ><button
          type="button"
          class="danger-button"
          :disabled="busy || !faultForm.reason"
          @click="createFault"
        >
          <AlertTriangle />{{ busy ? "提交中" : "确认故障" }}
        </button></template
      ></ModalDialog
    >
    <ModalDialog
      v-if="completeTarget"
      title="登记车间完工"
      :busy="busy"
      @close="completeTarget = null"
      ><p
        v-if="modalErrors.complete"
        class="inline-alert is-error"
        role="alert"
      >
        {{ modalErrors.complete }}
      </p>
      <div class="form-grid columns-2">
        <label
          ><span>累计完成数量</span
          ><input
            v-model.number="completeForm.completedQuantity"
            type="number"
            min="0.001"
            :max="completeTarget.quantity"
            step="0.001" /></label
        ><label class="span-2"
          ><span>完工说明</span
          ><textarea v-model.trim="completeForm.note" rows="3" />
        </label>
      </div>
      <template #footer
        ><button
          type="button"
          class="secondary-button"
          :disabled="busy"
          @click="completeTarget = null"
        >
          取消</button
        ><button
          type="button"
          class="primary-button"
          :disabled="busy || completeForm.completedQuantity <= 0"
          @click="complete"
        >
          {{ busy ? "保存中" : "保存完工数量" }}
        </button></template
      ></ModalDialog
    >
    <ModalDialog
      v-if="inspectionTarget"
      title="登记车间检验"
      :busy="busy"
      @close="inspectionTarget = null"
      ><p
        v-if="modalErrors.inspection"
        class="inline-alert is-error"
        role="alert"
      >
        {{ modalErrors.inspection }}
      </p>
      <div class="form-grid columns-2">
        <label
          ><span>检验结论</span
          ><select v-model="inspectionForm.conclusion">
            <option>检验合格</option>
            <option>检验不合格，返工处理</option>
          </select></label
        ><label class="span-2"
          ><span>检验说明 / 返工原因</span
          ><textarea v-model.trim="inspectionForm.note" rows="3" /></label
        ><label class="span-2"
          ><span>检验照片或报告（每行一项）</span
          ><textarea v-model="inspectionForm.attachmentsText" rows="3" />
        </label>
      </div>
      <template #footer
        ><button
          type="button"
          class="secondary-button"
          :disabled="busy"
          @click="inspectionTarget = null"
        >
          取消</button
        ><button
          type="button"
          class="primary-button"
          :disabled="
            busy ||
            !inspectionForm.attachmentsText.trim() ||
            (inspectionForm.conclusion.includes('不合格') &&
              !inspectionForm.note)
          "
          @click="inspect"
        >
          {{ busy ? "保存中" : "保存检验结果" }}
        </button></template
      ></ModalDialog
    >
    <ModalDialog
      v-if="handoffTarget"
      title="完成生产交接"
      :busy="busy"
      @close="handoffTarget = null"
      ><p v-if="modalErrors.handoff" class="inline-alert is-error" role="alert">
        {{ modalErrors.handoff }}
      </p>
      <div class="form-stack">
        <p class="form-hint">
          交接只对已检验合格的任务开放；提交后会同步订单节点并保留交接历史。
        </p>
        <div class="form-grid columns-2">
          <label
            ><span>交接时间</span
            ><input
              v-model="handoffForm.handoffAt"
              type="datetime-local" /></label
          ><label
            ><span>交接人员</span
            ><input v-model.trim="handoffForm.handoffBy" required /></label
          ><label
            ><span>检验结果</span
            ><select v-model="handoffForm.conclusion">
              <option>检验合格</option>
            </select></label
          ><label class="span-2"
            ><span>交接说明</span
            ><textarea v-model.trim="handoffForm.note" rows="3" /></label
          ><label class="span-2"
            ><span>交接附件（每行一项）</span
            ><textarea v-model="handoffForm.attachmentsText" rows="2" />
          </label>
        </div>
      </div>
      <template #footer
        ><button
          type="button"
          class="secondary-button"
          :disabled="busy"
          @click="handoffTarget = null"
        >
          取消</button
        ><button
          type="button"
          class="primary-button"
          :disabled="
            busy || !handoffForm.handoffBy.trim() || !handoffForm.handoffAt
          "
          @click="handoff"
        >
          <ClipboardCheck />{{ busy ? "提交中" : "确认交接" }}
        </button></template
      ></ModalDialog
    >
    <ModalDialog
      v-if="wageTarget"
      title="登记车间工资"
      :busy="busy"
      @close="wageTarget = null"
      ><p v-if="modalErrors.wage" class="inline-alert is-error" role="alert">
        {{ modalErrors.wage }}
      </p>
      <div class="form-grid columns-2">
        <label
          ><span>计算方式</span
          ><select v-model="wageForm.method">
            <option>计件</option>
            <option>计时</option>
            <option>固定任务</option>
          </select></label
        ><label
          ><span>工资金额</span
          ><input
            v-model.number="wageForm.value"
            type="number"
            min="0.01"
            step="0.01"
        /></label>
      </div>
      <template #footer
        ><button
          type="button"
          class="secondary-button"
          :disabled="busy"
          @click="wageTarget = null"
        >
          取消</button
        ><button
          type="button"
          class="primary-button"
          :disabled="busy"
          @click="setWage"
        >
          {{ busy ? "保存中" : "保存工资" }}
        </button></template
      ></ModalDialog
    >
    <ModalDialog
      v-if="wageChangeTarget"
      title="申请工资变更"
      :busy="busy"
      @close="wageChangeTarget = null"
      ><p
        v-if="modalErrors.wageChange"
        class="inline-alert is-error"
        role="alert"
      >
        {{ modalErrors.wageChange }}
      </p>
      <label
        ><span>变更原因</span
        ><textarea v-model.trim="wageChangeForm.reason" rows="3" /></label
      ><template #footer
        ><button
          type="button"
          class="secondary-button"
          :disabled="busy"
          @click="wageChangeTarget = null"
        >
          取消</button
        ><button
          type="button"
          class="primary-button"
          :disabled="busy || !wageChangeForm.reason"
          @click="requestWageChange"
        >
          {{ busy ? "提交中" : "提交申请" }}
        </button></template
      ></ModalDialog
    >
  </div>
</template>

<style scoped>
.production-completed-toolbar {
  align-items: flex-end;
  flex-wrap: wrap;
}
.production-completed-toolbar > label {
  display: grid;
  min-width: 142px;
  gap: 4px;
}
.production-completed-toolbar > label > span {
  color: #475569;
  font-size: 10px;
  font-weight: 700;
}
.production-completed-toolbar .completed-query-field {
  min-width: min(220px, 28vw);
  flex: 1 1 190px;
}
.production-completed-toolbar .toolbar-description {
  align-self: center;
  min-width: 180px;
}
.production-completed-table {
  min-width: 1060px;
}
.production-completed-table td {
  vertical-align: top;
}
.production-completed-table td > strong,
.production-completed-table td > span,
.production-completed-table td > small {
  display: block;
  margin-bottom: 3px;
}
.production-completed-table td > small {
  color: #64748b;
  font-size: 10px;
}
@media (max-width: 760px) {
  .production-completed-toolbar > label,
  .production-completed-toolbar .completed-query-field {
    min-width: 100%;
    flex-basis: 100%;
  }
}
</style>
