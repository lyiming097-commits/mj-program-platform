<script setup>
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import {
  ArrowUp,
  ChevronRight,
  Copy,
  Download,
  File,
  Folder,
  FolderInput,
  FolderPlus,
  Pencil,
  RefreshCw,
  Scissors,
  Search,
  Trash2,
  Upload,
  ClipboardPaste,
  Eye,
} from "@lucide/vue";
import { API_BASE_URL } from "@/config";
import {
  listDevelopmentMaterialEntries,
  listDevelopmentMaterials,
  createDevelopmentMaterialFolder,
  updateDevelopmentMaterialFolder,
  runDevelopmentMaterialBatch,
  ensureDevelopmentMaterialDirectories,
  renameDevelopmentMaterialFile,
  uploadDevelopmentMaterialFile,
} from "@/api/dev-management";
import { createAttachmentUploadQueue } from "./attachment-upload-queue";
import {
  attachmentUploadError,
  isTextEditingTarget,
} from "./attachment-upload";
import {
  downloadAttachmentFile,
  formatAttachmentSize,
} from "./attachment-preview";
import {
  MATERIAL_UPLOAD_ACCEPT,
  entryKey,
  itemRefs,
  readMaterialLocation,
  materialLocationUrl,
  materialDescendants,
  legacyMaterialEntries,
  materialTypeError,
  collectDirectoryHandle,
  collectInputFiles,
  collectDroppedItems,
} from "./material-file-manager";
import ProductAttachmentPreview from "./ProductAttachmentPreview.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import NameEditDialog from "@/components/NameEditDialog.vue";
import MaterialUploadRecords from "./MaterialUploadRecords.vue";
import { materialUploaderName } from "./material-upload-history";

const props = defineProps({
  product: { type: Object, default: null },
  productSource: { type: String, default: "archive" },
  canView: Boolean,
  readOnly: Boolean,
  active: Boolean,
  sessionIdentity: { type: String, default: "" },
  collectionId: { type: Number, default: null },
  materialArea: { type: String, default: null },
  workspaceName: { type: String, default: "开发资料" },
  externalUploadRecords: Boolean,
  session: { type: Object, default: null },
});
const emit = defineEmits(["notify", "changed", "unavailable"]);
const productScope = computed(() =>
  props.productSource === "custom"
    ? {
        productSource: "custom",
        customProductId: Number(
          props.product?.customProductId || props.product?.id,
        ),
      }
    : {
        productSource: "archive",
        productArchiveId: Number(
          props.product?.productArchiveId || props.product?.id,
        ),
      },
);
const scope = computed(() => ({ ...productScope.value, ...(props.materialArea ? { materialArea: props.materialArea } : {}), ...(props.collectionId ? { collectionId: props.collectionId } : {}) }));
const productIdentity = computed(() => `${props.productSource}:${productScope.value.customProductId || productScope.value.productArchiveId || 0}`);
const identity = computed(
  () =>
    `${productIdentity.value}:${props.materialArea || "legacy"}:${props.collectionId || "development"}`,
);
const location = ref({ folderId: null, search: "", sort: "name-asc" }),
  searchInput = ref("");
const records = ref({
  entries: [],
  folders: [],
  revision: 0,
  capabilities: {},
});
const loaded = ref(false),
  loading = ref(false),
  busy = ref(false),
  preparing = ref(false),
  compatible = ref(false),
  error = ref("");
const selection = ref(new Set()),
  clipboard = ref(null),
  editor = ref(null),
  name = ref(""),
  destination = ref(""),
  editorError = ref("");
const dialog = ref(null),
  nameEditor = ref(null),
  rootElement = ref(null),
  filesInput = ref(null),
  folderInput = ref(null);
const deletion = ref(null),
  deleteDialog = ref(null),
  discard = ref(false),
  preview = ref(null);
const conflict = ref(null),
  conflictDialog = ref(null),
  applyAll = ref(false);
const menu = ref(null),
  menuRef = ref(null),
  cancelled = ref([]),
  preparation = ref(null);
let readSerial = 0,
  epoch = 0,
  anchorKey = null,
  pendingLeave = null,
  trigger = null,
  conflictResolve = null,
  disposed = false;
const writable = computed(
  () =>
    compatible.value &&
    records.value.capabilities?.write &&
    !props.readOnly &&
    props.product?.isActive !== false,
);
const queue = createAttachmentUploadQueue({
  scheduleRemoval: () => null,
  upload: async (_type, _id, file, _category, options) => {
    const { targetScope, folderId, operationId, batchState, startedEpoch } =
      options;
    const values = {
      ...targetScope,
      folderId,
      operationId,
      conflict: options.conflict,
    };
    while (true) {
      if (options.signal.aborted || startedEpoch !== epoch)
        throw new DOMException("上传已取消", "AbortError");
      try {
        const result = await uploadDevelopmentMaterialFile(
          file,
          { ...values, expectedRevision: records.value.revision },
          options,
        );
        if (startedEpoch === epoch) {
          records.value.revision = result.revision;
          await load();
        }
        return result;
      } catch (e) {
        if (startedEpoch !== epoch || disposed)
          throw new DOMException("上传已取消", "AbortError");
        if (e.code === "DEVELOPMENT_MATERIAL_NAME_CONFLICT") {
          const decision =
            batchState.choice || (await askConflict(e, options.signal));
          if (!decision) throw new DOMException("上传已取消", "AbortError");
          values.conflict = decision.choice;
          options.conflict = decision.choice;
          if (decision.all) batchState.choice = decision;
          continue;
        }
        if (
          e.code === "DEVELOPMENT_MATERIAL_REVISION_CONFLICT" &&
          startedEpoch === epoch
        )
          await load();
        throw e;
      }
    }
  },
});
const uploadTasks = computed(() => queue.tasks.value);
const temporaryUploads = computed(() => [...uploadTasks.value, ...cancelled.value].map(task => ({ ...task, canRetry: canEdit.value })));
const uploadRecordsRef = ref(null);
const uploadRecordScope = computed(() => ({ ...productScope.value, materialArea: props.materialArea || "development" }));
function clearUploads() {
  queue.tasks.value.forEach(task => queue.dismiss(task.id));
  cancelled.value = [];
}
const canEdit = computed(
  () =>
    writable.value &&
    !busy.value &&
    !loading.value &&
    !preparing.value &&
    !queue.hasPendingUploads.value,
);
const selected = computed(() =>
  records.value.entries.filter((e) => selection.value.has(entryKey(e))),
);
const folderMap = computed(
  () => new Map(records.value.folders.map((f) => [f.id, f])),
);
const currentFolder = computed(() =>
  folderMap.value.get(location.value.folderId),
);
const crumbs = computed(() => {
  const result = [],
    seen = new Set();
  let f = currentFolder.value;
  while (f && !seen.has(f.id)) {
    seen.add(f.id);
    result.unshift(f);
    f = folderMap.value.get(f.parentFolderId);
  }
  return result;
});
const dirty = computed(
  () =>
    editor.value &&
    (name.value !== editor.value.initialName ||
      destination.value !== editor.value.initialDestination),
);
function hasPendingChanges() {
  return Boolean(
    busy.value ||
      preparing.value ||
      queue.hasPendingUploads.value ||
      preparation.value ||
      dirty.value,
  );
}
function requestLeave(action) {
  closeMenu();
  if (busy.value || preparing.value || queue.hasPendingUploads.value) {
    emit("notify", "资料正在保存或上传，请等待完成或取消上传后再离开");
    return true;
  }
  if (dirty.value || preparation.value) {
    pendingLeave = action;
    discard.value = true;
    dialog.value?.close();
    return true;
  }
  closeEditor();
  deletion.value = null;
  return false;
}
function abandon() {
  discard.value = false;
  preparation.value = null;
  closeEditor();
  const go = pendingLeave;
  pendingLeave = null;
  go?.();
}
function continueEditing() {
  discard.value = false;
  pendingLeave = null;
  nextTick(() => editor.value?.mode === "move" && dialog.value?.showModal());
}
async function load() {
  if (!props.active || !props.canView || !props.product) return;
  const serial = ++readSerial,
    started = epoch,
    params = {
      ...scope.value,
      folderId: location.value.folderId ?? "",
      search: location.value.search,
      sort: location.value.sort,
    };
  loading.value = true;
  try {
    let data;
    try {
      data = await listDevelopmentMaterialEntries(params);
    } catch (e) {
      if (
        props.collectionId || e.status !== 404 ||
        e.code === "DEVELOPMENT_MATERIAL_FOLDER_NOT_FOUND"
      )
        throw e;
      data = legacyMaterialEntries(
        await listDevelopmentMaterials(scope.value),
        location.value,
      );
    }
    if (disposed || serial !== readSerial || started !== epoch) return;
    records.value = data;
    if (props.collectionId) emit("changed");
    compatible.value = data.fileManagerVersion === 1;
    loaded.value = true;
    selection.value = new Set(
      [...selection.value].filter((key) =>
        data.entries.some((e) => entryKey(e) === key),
      ),
    );
  } catch (e) {
    if (serial !== readSerial || started !== epoch) return;
    if (
      e.code === "DEVELOPMENT_MATERIAL_FOLDER_NOT_FOUND" &&
      location.value.folderId != null
    ) {
      location.value.folderId = null;
      writeUrl(true);
      void load();
    } else {
      error.value = e.message || `${props.workspaceName}加载失败`;
      if (e.code === "MATERIAL_COLLECTION_NOT_FOUND") emit("unavailable");
    }
  } finally {
    if (serial === readSerial && started === epoch) loading.value = false;
  }
}
function writeUrl(replace = false) {
  const url = materialLocationUrl(
    window.location.href,
    productIdentity.value,
    location.value,
    props.collectionId,
    props.materialArea,
  );
  if (url.href === window.location.href) return;
  const key = "__dev_managementHistoryIndex",
    index = Number(window.history.state?.[key] || 0) + (replace ? 0 : 1);
  window.history[replace ? "replaceState" : "pushState"](
    { ...window.history.state, [key]: index },
    "",
    url,
  );
  if (!replace)
    window.dispatchEvent(
      new CustomEvent("dev-management:history-push", { detail: { index } }),
    );
}
function navigate(folderId, search = "") {
  const go = () => {
    location.value = { ...location.value, folderId, search };
    searchInput.value = search;
    selection.value = new Set();
    error.value = "";
    writeUrl();
    void load();
  };
  if (!requestLeave(go)) go();
}
function search() {
  navigate(location.value.folderId, searchInput.value.trim());
}
function sortChanged(event) {
  location.value.sort = event.target.value;
  writeUrl();
  void load();
}
function historyChanged() {
  if (!props.active || hasPendingChanges()) return;
  closeMenu();
  location.value = readMaterialLocation(window.location.href, productIdentity.value, props.collectionId, props.materialArea);
  searchInput.value = location.value.search;
  selection.value = new Set();
  void load();
}
function select(item, event = {}) {
  const key = entryKey(item),
    rows = records.value.entries;
  if (event.shiftKey && anchorKey) {
    const from = rows.findIndex((e) => entryKey(e) === anchorKey),
      to = rows.findIndex((e) => entryKey(e) === key);
    selection.value = new Set(
      event.ctrlKey || event.metaKey ? selection.value : [],
    );
    rows
      .slice(Math.max(0, Math.min(from, to)), Math.max(from, to) + 1)
      .forEach((e) => selection.value.add(entryKey(e)));
  } else if (event.ctrlKey || event.metaKey) {
    const next = new Set(selection.value);
    next.has(key) ? next.delete(key) : next.add(key);
    selection.value = next;
  } else selection.value = new Set([key]);
  anchorKey = key;
}
function toggleCheck(item) {
  select(item, { ctrlKey: true });
}
function selectAll() {
  selection.value =
    selection.value.size === records.value.entries.length
      ? new Set()
      : new Set(records.value.entries.map(entryKey));
}
function open(item) {
  if (item.kind === "folder") navigate(item.id);
  else preview.value = item;
}
function copySelection(mode) {
  if (!selected.value.length || (mode === "move" && !canEdit.value)) return;
  clipboard.value = {
    mode,
    items: itemRefs(selected.value),
    identity: identity.value,
  };
  emit(
    "notify",
    mode === "copy"
      ? "已复制，进入目标目录后粘贴"
      : "已剪切，进入目标目录后粘贴",
  );
}
async function execute(operation, success) {
  if (!canEdit.value) return false;
  const started = epoch;
  busy.value = true;
  error.value = "";
  editorError.value = "";
  try {
    await operation();
    if (started !== epoch || disposed) return false;
    await load();
    emit("notify", success);
    return true;
  } catch (e) {
    if (started !== epoch || disposed) return false;
    error.value = e.message;
    editorError.value = e.message;
    if (e.code === "DEVELOPMENT_MATERIAL_REVISION_CONFLICT") await load();
    return false;
  } finally {
    if (started === epoch) busy.value = false;
  }
}
function askConflict(e, signal) {
  return new Promise((resolve) => {
    if (signal?.aborted || disposed) {
      resolve(null);
      return;
    }
    applyAll.value = false;
    const finish = (value) => {
      signal?.removeEventListener("abort", abort);
      conflictResolve = null;
      conflict.value = null;
      resolve(value);
    };
    const abort = () => finish(null);
    conflictResolve = finish;
    signal?.addEventListener("abort", abort, { once: true });
    conflict.value = e.data?.conflicts?.[0] || {
      name: e.message,
      key: "upload",
    };
  });
}
function decideConflict(choice) {
  conflictResolve?.(choice ? { choice, all: applyAll.value } : null);
}
async function batchAction(action, items, targetFolderId, extra = {}) {
  const startedEpoch = epoch;
  const values = {
    ...scope.value,
    action,
    items,
    targetFolderId,
    operationId: crypto.randomUUID(),
    choices: {},
    ...extra,
  };
  let all = null;
  while (true) {
    if (startedEpoch !== epoch || disposed)
      throw new DOMException("操作已取消", "AbortError");
    try {
      return await runDevelopmentMaterialBatch({
        ...values,
        expectedRevision: records.value.revision,
      });
    } catch (e) {
      if (startedEpoch !== epoch || disposed) throw e;
      if (e.code !== "DEVELOPMENT_MATERIAL_NAME_CONFLICT") throw e;
      const collision = e.data?.conflicts?.[0];
      const choice = all || (await askConflict(e));
      if (!choice) throw new Error("已取消本次操作");
      values.choices[collision.key] = choice.choice;
      if (choice.all) all = choice;
    }
  }
}
async function paste(target = location.value.folderId) {
  if (!clipboard.value || clipboard.value.identity !== identity.value) return;
  const value = clipboard.value;
  if (
    await execute(
      () => batchAction(value.mode, value.items, target),
      value.mode === "copy" ? "已复制到目标目录" : "已移动到目标目录",
    )
  ) {
    if (value.mode === "move") clipboard.value = null;
    selection.value = new Set();
  }
}
function openEditor(mode) {
  if (!canEdit.value || (mode !== "create" && !selected.value.length)) return;
  trigger = document.activeElement;
  const item = selected.value[0];
  const initialName = mode === "rename" ? item.name : "";
  const initialDestination = String(location.value.folderId || "");
  editor.value = {
    mode,
    item,
    items: itemRefs(selected.value),
    initialName,
    initialDestination,
  };
  name.value = initialName;
  destination.value = initialDestination;
  editorError.value = "";
}
function closeEditor() {
  editor.value = null;
  editorError.value = "";
  nextTick(() => trigger?.isConnected && trigger.focus());
}
function requestCloseEditor() {
  if (!requestLeave(closeEditor)) closeEditor();
}
const editorTitle = computed(
  () =>
    ({ create: "新建文件夹", rename: "重命名", move: "移动到" })[
      editor.value?.mode
    ] || "文件操作",
);
const moveCandidates = computed(() => {
  const excluded = new Set();
  if (editor.value?.mode === "move")
    for (const item of editor.value.items || [])
      if (item.kind === "folder")
        materialDescendants(records.value.folders, item.id).forEach((id) =>
          excluded.add(id),
        );
  return records.value.folders
    .filter((f) => !excluded.has(f.id))
    .map((f) => ({ ...f, label: folderPath(f.id) }))
    .sort((a, b) => a.label.localeCompare(b.label, "zh-CN"));
});
function folderPath(id) {
  const names = [],
    seen = new Set();
  while (folderMap.value.has(id) && !seen.has(id)) {
    seen.add(id);
    const f = folderMap.value.get(id);
    names.unshift(f.name);
    id = f.parentFolderId;
  }
  return names.join(" / ");
}
async function saveEditor() {
  const draft = editor.value;
  if (!draft || !canEdit.value) return;
  if (draft.mode !== "move" && !name.value.trim()) {
    editorError.value = "请输入名称";
    nameEditor.value?.focusName();
    return;
  }
  const success = await execute(
    () =>
      draft.mode === "create"
        ? createDevelopmentMaterialFolder({
            ...scope.value,
            parentFolderId: location.value.folderId,
            name: name.value.trim(),
            expectedRevision: records.value.revision,
          })
        : draft.mode === "rename"
          ? draft.item.kind === "folder"
            ? updateDevelopmentMaterialFolder(draft.item.id, {
                ...(props.collectionId ? { collectionId: props.collectionId } : {}),
                ...(props.materialArea ? { materialArea: props.materialArea } : {}),
                name: name.value.trim(),
                expectedRevision: records.value.revision,
              })
            : renameDevelopmentMaterialFile(draft.item.id, {
                ...scope.value,
                name: name.value.trim(),
                expectedRevision: records.value.revision,
              })
          : batchAction(
              "move",
              draft.items,
              destination.value ? Number(destination.value) : null,
            ),
    "资料已保存",
  );
  if (success) closeEditor();
}
function startDelete() {
  if (!canEdit.value || !selected.value.length) return;
  const folderIds = new Set();
  selected.value
    .filter((e) => e.kind === "folder")
    .forEach((e) =>
      materialDescendants(records.value.folders, e.id).forEach((id) =>
        folderIds.add(id),
      ),
    );
  let fileCount = 0;
  records.value.folders
    .filter((f) => folderIds.has(f.id))
    .forEach((f) => {
      fileCount += Number(f.fileCount || 0);
    });
  fileCount += selected.value.filter(
    (e) => e.kind === "file" && !folderIds.has(e.parentFolderId),
  ).length;
  deletion.value = {
    items: itemRefs(selected.value),
    folderCount: folderIds.size,
    fileCount,
    nonempty: selected.value.some(
      (e) => e.kind === "folder" && (e.childCount || e.fileCount),
    ),
    stage: 1,
  };
}
async function confirmDelete() {
  const value = deletion.value;
  if (!value || !canEdit.value) return;
  if (value.nonempty && value.stage === 1) {
    value.stage = 2;
    return;
  }
  if (
    await execute(
      () => batchAction("delete", value.items, null, { confirmed: true }),
      "已删除所选资料",
    )
  ) {
    deletion.value = null;
    selection.value = new Set();
    clipboard.value = null;
  }
}
function download() {
  if (!selected.value.length) return;
  if (selected.value.length === 1 && selected.value[0].kind === "file") {
    downloadAttachmentFile(selected.value[0], API_BASE_URL);
    return;
  }
  if (!compatible.value) {
    emit("notify", "当前后端尚未支持文件夹打包下载");
    return;
  }
  const url = new URL(
    "/api/dev-management/development-materials/download",
    API_BASE_URL,
  );
  Object.entries(scope.value).forEach(([k, v]) => url.searchParams.set(k, v));
  url.searchParams.set("items", JSON.stringify(itemRefs(selected.value)));
  if (location.value.folderId != null)
    url.searchParams.set("folderId", location.value.folderId);
  downloadAttachmentFile(
    { name: `${props.workspaceName}.zip`, downloadUrl: url.href },
    API_BASE_URL,
  );
}
async function chooseFolder() {
  if (!canEdit.value) return;
  if (!window.showDirectoryPicker) {
    emit(
      "notify",
      "当前浏览器的文件夹选择方式无法读取空目录，空目录请手动新建",
    );
    folderInput.value?.click();
    return;
  }
  const startedEpoch = epoch,
    targetFolderId = location.value.folderId;
  preparing.value = true;
  try {
    const handle = await window.showDirectoryPicker({ mode: "read" });
    const manifest = await collectDirectoryHandle(handle);
    if (startedEpoch !== epoch || disposed) return;
    preparing.value = false;
    await prepareUploads(manifest, false, targetFolderId);
  } catch (e) {
    if (startedEpoch === epoch && e.name !== "AbortError")
      error.value = e.message || "读取文件夹失败";
  } finally {
    if (startedEpoch === epoch) preparing.value = false;
  }
}
async function filesChanged(event) {
  const manifest = collectInputFiles([...event.target.files]);
  event.target.value = "";
  await prepareUploads(manifest);
}
async function prepareUploads(
  manifest,
  retry = false,
  targetFolderId = location.value.folderId,
) {
  if (!retry && !canEdit.value) return;
  const startedEpoch = epoch;
  const value = retry
    ? preparation.value
    : {
        manifest,
        operationId: crypto.randomUUID(),
        targetScope: { ...scope.value },
        parentFolderId: targetFolderId,
      };
  if (!value) return;
  preparation.value = value;
  preparing.value = true;
  error.value = "";
  try {
    let mapping = {};
    if (value.manifest.paths.length) {
      const result = await ensureDevelopmentMaterialDirectories({
        ...value.targetScope,
        paths: value.manifest.paths,
        parentFolderId: value.parentFolderId,
        operationId: value.operationId,
        expectedRevision: records.value.revision,
      });
      if (startedEpoch !== epoch) return;
      records.value.revision = result.revision;
      mapping = result.folders;
    }
    const batchState = {};
    for (const { file, path } of value.manifest.files) {
      const validation = attachmentUploadError(file) || materialTypeError(file);
      if (validation) {
        cancelled.value.push({
          id: crypto.randomUUID(),
          name: path,
          status: "failed",
          batchId: value.operationId,
          error: validation,
          uploadedBy: props.session?.userId || "",
          uploadedByName: props.session?.name || "",
          createdAt: new Date().toISOString(),
        });
        continue;
      }
      const parentPath = path.includes("/")
        ? path.slice(0, path.lastIndexOf("/"))
        : "";
      queue.enqueue({
        entityType: "developmentMaterialFile",
        entityId: identity.value,
        file,
        targetLabel: path,
        batchId: value.operationId,
        materialScope: { ...uploadRecordScope.value },
        uploadedBy: props.session?.userId || "",
        uploadedByName: props.session?.name || "",
        uploadOptions: {
          targetScope: value.targetScope,
          folderId: parentPath ? mapping[parentPath] : value.parentFolderId,
          operationId: crypto.randomUUID(),
          batchState,
          startedEpoch,
        },
      });
    }
    preparation.value = null;
    await load();
    if (!value.manifest.files.length) emit("notify", "文件夹已上传");
  } catch (e) {
    if (startedEpoch === epoch) {
      error.value = e.message || "创建上传目录失败";
      await load();
    }
  } finally {
    if (startedEpoch === epoch) preparing.value = false;
  }
}
function cancelUpload(task) {
  if (queue.cancel(task.id)) {
    void load();
  }
}
function retryTask(task) {
  if (canEdit.value) queue.retry(task.id);
}
function dragStart(item, event) {
  if (!canEdit.value || isTextEditingTarget(event.target)) {
    event.preventDefault();
    return;
  }
  if (!selection.value.has(entryKey(item))) select(item);
  event.dataTransfer.setData(
    "application/x-dev-materials",
    JSON.stringify({
      identity: identity.value,
      items: itemRefs(selected.value),
    }),
  );
  event.dataTransfer.effectAllowed = "move";
}
async function drop(event, targetFolderId = location.value.folderId) {
  event.preventDefault();
  event.stopPropagation();
  if (!canEdit.value) return;
  const internal = event.dataTransfer.getData("application/x-dev-materials");
  if (internal) {
    try {
      const data = JSON.parse(internal);
      if (data.identity !== identity.value) return;
      await execute(
        () => batchAction("move", data.items, targetFolderId),
        "已移动到目标目录",
      );
    } catch (e) {
      error.value = e.message;
    }
  } else {
    const startedEpoch = epoch;
    const pending = collectDroppedItems(event.dataTransfer);
    preparing.value = true;
    try {
      const manifest = await pending;
      if (startedEpoch !== epoch || disposed) return;
      preparing.value = false;
      await prepareUploads(manifest, false, targetFolderId);
    } catch (e) {
      if (startedEpoch === epoch) error.value = e.message;
    } finally {
      if (startedEpoch === epoch) preparing.value = false;
    }
  }
}
const menuActions = computed(() => {
  if (!menu.value) return [];
  const row = menu.value.item,
    count = selected.value.length,
    actions = [];
  if (row && count === 1)
    actions.push({
      id: "open",
      label: row.kind === "folder" ? "打开" : "预览",
      icon: row.kind === "folder" ? Folder : Eye,
    });
  if (row && count)
    actions.push({ id: "download", label: "下载", icon: Download });
  if (writable.value) {
    if (row && count) {
      if (count === 1)
        actions.push({
          id: "rename",
          label: "重命名",
          icon: Pencil,
          section: true,
        });
      actions.push(
        { id: "copy", label: "复制", icon: Copy },
        { id: "cut", label: "剪切", icon: Scissors },
        { id: "move", label: "移动到…", icon: FolderInput },
      );
    } else
      actions.push(
        { id: "upload", label: "上传文件", icon: Upload },
        { id: "upload-folder", label: "上传文件夹", icon: Upload },
        { id: "create", label: "新建文件夹", icon: FolderPlus, section: true },
      );
    actions.push({
      id: "paste",
      label: "粘贴",
      icon: ClipboardPaste,
      disabled: !clipboard.value,
    });
    if (row && count)
      actions.push({ id: "delete", label: "删除", icon: Trash2, danger: true });
  }
  if (!row)
    actions.push({
      id: "refresh",
      label: "刷新",
      icon: RefreshCw,
      section: true,
    });
  return actions;
});
let menuTrigger = null;
async function openMenu(item, event, keyboard = false) {
  if (busy.value || preparing.value) return;
  event.preventDefault();
  event.stopPropagation();
  if (item && !selection.value.has(entryKey(item))) select(item);
  if (!item) selection.value = new Set();
  menuTrigger = event.currentTarget;
  const rect = menuTrigger.getBoundingClientRect();
  menu.value = {
    item,
    x: keyboard ? rect.left : event.clientX,
    y: keyboard ? rect.bottom : event.clientY,
  };
  await nextTick();
  if (!menu.value || !menuRef.value) return;
  const bounds = menuRef.value.getBoundingClientRect();
  menu.value.x = Math.max(
    8,
    Math.min(menu.value.x, innerWidth - bounds.width - 8),
  );
  menu.value.y = Math.max(
    8,
    Math.min(menu.value.y, innerHeight - bounds.height - 8),
  );
  menuRef.value.querySelector("button:not(:disabled)")?.focus();
}
function closeMenu(focus = false) {
  menu.value = null;
  if (focus) nextTick(() => menuTrigger?.isConnected && menuTrigger.focus());
}
async function runMenu(action) {
  if (action.disabled) return;
  const item = menu.value?.item;
  closeMenu(true);
  await nextTick();
  ({
    open: () => open(item),
    download,
    rename: () => openEditor("rename"),
    copy: () => copySelection("copy"),
    cut: () => copySelection("move"),
    move: () => openEditor("move"),
    paste: () => paste(),
    delete: startDelete,
    upload: () => filesInput.value?.click(),
    "upload-folder": chooseFolder,
    create: () => openEditor("create"),
    refresh: refresh,
  })[action.id]?.();
}
function menuKeys(event) {
  if (["Escape", "Tab"].includes(event.key)) {
    if (event.key === "Escape") event.preventDefault();
    event.stopPropagation();
    closeMenu(true);
    return;
  }
  if (!["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const buttons = [...menuRef.value.querySelectorAll("button:not(:disabled)")],
    index = buttons.indexOf(document.activeElement);
  buttons[
    event.key === "Home"
      ? 0
      : event.key === "End"
        ? buttons.length - 1
        : (index + (event.key === "ArrowDown" ? 1 : -1) + buttons.length) %
          buttons.length
  ]?.focus();
}
function rowKeys(item, event) {
  if (event.target.matches("input")) return;
  if (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10"))
    return void openMenu(item, event, true);
  if (event.key === "Enter") {
    event.preventDefault();
    open(item);
  }
  if (event.key === " ") {
    event.preventDefault();
    select(
      item,
      event.ctrlKey || event.metaKey || event.shiftKey
        ? event
        : { ctrlKey: true },
    );
  }
}
function keys(event) {
  if (
    isTextEditingTarget(event.target) ||
    event.target.closest('dialog, [role="dialog"], [role="alertdialog"]') ||
    menu.value
  )
    return;
  if (
    ["ArrowDown", "ArrowUp"].includes(event.key) &&
    event.target.closest("tbody tr")
  ) {
    event.preventDefault();
    const rows = [...rootElement.value.querySelectorAll("tbody tr")],
      index = rows.indexOf(event.target.closest("tr"));
    rows[
      Math.max(
        0,
        Math.min(rows.length - 1, index + (event.key === "ArrowDown" ? 1 : -1)),
      )
    ]?.focus();
    return;
  }
  if (
    (event.ctrlKey || event.metaKey) &&
    ["a", "c", "x", "v"].includes(event.key.toLowerCase())
  ) {
    event.preventDefault();
    const key = event.key.toLowerCase();
    if (key === "a") selectAll();
    if (key === "c") copySelection("copy");
    if (key === "x") copySelection("move");
    if (key === "v") void paste();
  } else if (event.key === "Delete") {
    event.preventDefault();
    startDelete();
  } else if (event.key === "F2" && selected.value.length === 1) {
    event.preventDefault();
    openEditor("rename");
  } else if (
    (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10")) &&
    !event.target.closest("tbody tr")
  )
    openMenu(null, event, true);
}
function clearBlankSelection(event) {
  if (event.target === event.currentTarget) selection.value = new Set();
}
function outside(event) {
  if (menu.value && !menuRef.value?.contains(event.target)) closeMenu();
}
function viewportChanged(event) {
  if (!menuRef.value?.contains(event.target)) closeMenu(true);
}
function beforeUnload(event) {
  if (hasPendingChanges()) {
    event.preventDefault();
    event.returnValue = "";
  }
}
function refresh() {
  if (!busy.value && !preparing.value && !queue.hasPendingUploads.value) {
    error.value = "";
    void load();
  }
}
watch(
  () => [identity.value, props.canView, props.sessionIdentity],
  () => {
    epoch++;
    readSerial++;
    queue.cancelAll();
    cancelled.value = [];
    clipboard.value = null;
    selection.value = new Set();
    closeMenu();
    closeEditor();
    deletion.value = null;
    preview.value = null;
    conflictResolve?.(null);
    preparation.value = null;
    preparing.value = false;
    busy.value = false;
    loaded.value = false;
    error.value = "";
    location.value = readMaterialLocation(window.location.href, productIdentity.value, props.collectionId, props.materialArea);
    searchInput.value = location.value.search;
    void load();
  },
  { immediate: true },
);
watch(
  () => props.active,
  (active) => {
    closeMenu();
    if (active) historyChanged();
    else preview.value = null;
  },
);
watch(editor, async (value) => {
  await nextTick();
  if (value?.mode === "move") {
    dialog.value?.showModal();
  } else dialog.value?.close();
});
watch(deletion, async (value) => {
  await nextTick();
  if (value) {
    deleteDialog.value?.showModal();
    deleteDialog.value?.querySelector("button")?.focus();
  } else deleteDialog.value?.close();
});
watch(conflict, async (value) => {
  await nextTick();
  if (value) {
    conflictDialog.value?.showModal();
    conflictDialog.value?.querySelector("button")?.focus();
  } else conflictDialog.value?.close();
});
onMounted(() => {
  document.addEventListener("pointerdown", outside, true);
  window.addEventListener("scroll", viewportChanged, true);
  window.addEventListener("resize", viewportChanged);
  window.addEventListener("popstate", historyChanged);
  window.addEventListener("beforeunload", beforeUnload);
});
onBeforeUnmount(() => {
  disposed = true;
  epoch++;
  readSerial++;
  conflictResolve?.(null);
  queue.cancelAll();
  document.removeEventListener("pointerdown", outside, true);
  window.removeEventListener("scroll", viewportChanged, true);
  window.removeEventListener("resize", viewportChanged);
  window.removeEventListener("popstate", historyChanged);
  window.removeEventListener("beforeunload", beforeUnload);
});
defineExpose({ requestLeave, hasPendingChanges, refresh: load, temporaryUploads, cancelUpload, retryTask, clearUploads });
</script>

<template>
  <section
    ref="rootElement"
    class="materials-workspace"
    :aria-label="`${workspaceName}工作区`"
    :aria-busy="loading || busy || preparing"
    @keydown="keys"
  >
    <div v-if="error" role="alert" class="materials-error">
      {{ error
      }}<button
        type="button"
        class="materials-text-button"
        :disabled="busy"
        @click="refresh"
      >
        刷新资料
      </button>
    </div>
    <p v-if="!canView" class="materials-empty" role="status">
      暂无{{ workspaceName }}查看权限
    </p>
    <p v-else-if="!product" class="materials-empty" role="status">
      选择产品后查看{{ workspaceName }}
    </p>
    <template v-else>
      <p v-if="loaded && !compatible" class="materials-notice" role="status">
        网盘式文件管理需要配套后端更新。当前可浏览已有资料，新建、上传和维护操作将在后端发布后启用。
      </p>
      <header class="materials-toolbar">
        <div class="materials-primary-actions">
          <button
            v-if="writable"
            type="button"
            class="materials-button primary"
            :disabled="!canEdit"
            @click="filesInput.click()"
          >
            <Upload :size="14" />上传文件
          </button>
          <button
            v-if="writable"
            type="button"
            class="materials-button"
            :disabled="!canEdit"
            @click="chooseFolder"
          >
            <Upload :size="14" />上传文件夹
          </button>
          <button
            v-if="writable"
            type="button"
            class="materials-button"
            :disabled="!canEdit"
            @click="openEditor('create')"
          >
            <FolderPlus :size="14" />新建文件夹
          </button>
          <button
            type="button"
            class="materials-button"
            :disabled="
              loading || busy || preparing || queue.hasPendingUploads.value
            "
            :aria-label="`刷新${workspaceName}`"
            @click="refresh"
          >
            <RefreshCw :size="14" />
          </button>
          <small v-if="loaded && !records.capabilities.write">只读</small>
          <button v-if="!externalUploadRecords" type="button" class="materials-button" data-material-upload-records-trigger @click="uploadRecordsRef?.show()">上传记录<span v-if="uploadRecordsRef?.pendingCount">（{{ uploadRecordsRef.pendingCount }}）</span></button>
        </div>
        <form class="materials-search" role="search" @submit.prevent="search">
          <Search :size="14" /><input
            v-model="searchInput"
            aria-label="搜索当前目录及子目录"
            placeholder="搜索文件和文件夹"
            type="search"
          /><button type="submit" class="materials-text-button">搜索</button>
        </form>
        <select
          :value="location.sort"
          aria-label="资料排序"
          class="materials-sort"
          @change="sortChanged"
        >
          <option value="name-asc">名称升序</option>
          <option value="name-desc">名称降序</option>
          <option value="updatedAt-desc">最近修改</option>
          <option value="updatedAt-asc">最早修改</option>
          <option value="size-desc">大小降序</option>
          <option value="size-asc">大小升序</option>
        </select>
      </header>
      <div class="materials-navigation">
        <button
          type="button"
          class="materials-button"
          :disabled="location.folderId == null"
          aria-label="返回上级目录"
          @click="navigate(currentFolder?.parentFolderId || null)"
        >
          <ArrowUp :size="14" />
        </button>
        <nav aria-label="资料目录路径">
          <button
            type="button"
            @click="navigate(null)"
            @dragover.prevent
            @drop="drop($event, null)"
          >
            {{ collectionId ? workspaceName : "全部文件" }}</button
          ><template v-for="folder in crumbs" :key="folder.id"
            ><ChevronRight :size="13" /><button
              type="button"
              :aria-current="
                folder.id === location.folderId ? 'page' : undefined
              "
              @click="navigate(folder.id)"
              @dragover.prevent
              @drop="drop($event, folder.id)"
            >
              {{ folder.name }}
            </button></template
          >
        </nav>
        <span v-if="location.search"
          >搜索“{{ location.search }}”<button
            type="button"
            class="materials-text-button"
            @click="navigate(location.folderId)"
          >
            清除
          </button></span
        >
      </div>
      <div
        v-if="selected.length"
        class="materials-selection"
        role="toolbar"
        aria-label="所选资料操作"
      >
        <span>已选 {{ selected.length }} 项</span
        ><button type="button" class="materials-button" @click="download">
          <Download :size="14" />下载</button
        ><template v-if="writable"
          ><button
            type="button"
            class="materials-button"
            :disabled="!canEdit"
            @click="copySelection('copy')"
          >
            复制</button
          ><button
            type="button"
            class="materials-button"
            :disabled="!canEdit"
            @click="copySelection('move')"
          >
            剪切</button
          ><button
            type="button"
            class="materials-button"
            :disabled="!canEdit"
            @click="openEditor('move')"
          >
            移动到</button
          ><button
            v-if="selected.length === 1"
            type="button"
            class="materials-button"
            :disabled="!canEdit"
            @click="openEditor('rename')"
          >
            重命名</button
          ><button
            type="button"
            class="materials-button danger"
            :disabled="!canEdit"
            @click="startDelete"
          >
            删除
          </button></template
        >
      </div>
      <div v-else class="materials-selection">
        <span>{{ records.entries.length }} 项</span
        ><button
          v-if="clipboard && writable"
          type="button"
          class="materials-button"
          :disabled="!canEdit"
          @click="paste()"
        >
          <ClipboardPaste :size="14" />粘贴 {{ clipboard.items.length }} 项
        </button>
      </div>
      <div
        class="materials-list-surface"
        tabindex="0"
        aria-label="文件列表区域，右键打开操作菜单"
        @contextmenu.self="openMenu(null, $event)"
        @dragover.prevent
        @drop="drop($event)"
        @click="clearBlankSelection"
      >
        <p v-if="loading && !loaded" class="materials-empty" role="status">
          正在加载{{ workspaceName }}…
        </p>
        <table v-else class="materials-file-table" aria-label="资料文件列表">
          <caption class="sr-only">
            {{
              location.search ? "资料搜索结果" : "当前目录内容"
            }}
          </caption>
          <thead>
            <tr>
              <th scope="col" class="materials-check">
                <input
                  type="checkbox"
                  aria-label="选择当前列表全部资料"
                  :checked="
                    !!records.entries.length &&
                    selection.size === records.entries.length
                  "
                  :indeterminate="
                    selection.size > 0 &&
                    selection.size < records.entries.length
                  "
                  @change="selectAll"
                />
              </th>
              <th scope="col">名称</th>
              <th scope="col" class="materials-type">类型</th>
              <th scope="col" class="materials-size">大小</th>
              <th scope="col" class="materials-uploader">上传人</th>
              <th scope="col" class="materials-date">修改时间</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in records.entries"
              :key="entryKey(item)"
              tabindex="0"
              :aria-label="`${item.kind === 'folder' ? '文件夹' : '文件'}：${item.name}`"
              :aria-selected="selection.has(entryKey(item))"
              :class="{
                selected: selection.has(entryKey(item)),
                cut:
                  clipboard?.mode === 'move' &&
                  clipboard.items.some(
                    (i) => i.kind === item.kind && i.id === item.id,
                  ),
              }"
              :draggable="canEdit"
              @click="select(item, $event)"
              @dblclick="open(item)"
              @keydown="rowKeys(item, $event)"
              @contextmenu="openMenu(item, $event)"
              @dragstart="dragStart(item, $event)"
              @dragover="item.kind === 'folder' && $event.preventDefault()"
              @drop="item.kind === 'folder' ? drop($event, item.id) : null"
            >
              <td class="materials-check" @click.stop @dblclick.stop>
                <input
                  type="checkbox"
                  :aria-label="`选择${item.name}`"
                  :checked="selection.has(entryKey(item))"
                  @change="toggleCheck(item)"
                />
              </td>
              <td>
                <div class="materials-file-name">
                  <Folder
                    v-if="item.kind === 'folder'"
                    :size="19"
                    class="materials-folder-icon"
                  /><File v-else :size="18" /><button
                    type="button"
                    :title="item.name"
                    @click.stop="select(item, $event)"
                    @dblclick.stop="open(item)"
                    @keydown.enter.stop="open(item)"
                  >
                    {{ item.name }}
                  </button>
                </div>
                <div v-if="location.search" class="materials-result-path">
                  {{ item.path?.join(" / ") || "全部文件"
                  }}<button
                    type="button"
                    class="materials-text-button"
                    @click.stop="navigate(item.parentFolderId || null)"
                  >
                    所在目录
                  </button>
                </div>
              </td>
              <td class="materials-type">
                {{
                  item.kind === "folder"
                    ? "文件夹"
                    : item.name.split(".").length > 1
                      ? item.name.split(".").pop().toUpperCase()
                      : "文件"
                }}
              </td>
              <td class="materials-size">
                {{
                  item.kind === "folder" ? "—" : formatAttachmentSize(item.size)
                }}
              </td>
              <td class="materials-uploader" :title="item.uploadedBy">{{ item.kind === "folder" ? "—" : materialUploaderName(item) }}</td>
              <td class="materials-date">
                {{
                  item.updatedAt || item.uploadedAt
                    ? new Date(
                        item.updatedAt || item.uploadedAt,
                      ).toLocaleString("zh-CN", {
                        timeZone: "Asia/Shanghai",
                        hour12: false,
                      })
                    : "—"
                }}
              </td>
            </tr>
          </tbody>
        </table>
        <div
          v-if="loaded && !records.entries.length"
          class="materials-empty"
          role="status"
          @contextmenu="openMenu(null, $event)"
        >
          <Folder :size="32" /><span>{{
            location.search ? "没有匹配的文件或文件夹" : "此目录为空"
          }}</span
          ><small v-if="writable && !location.search"
            >上传文件、文件夹，或右键新建文件夹</small
          >
        </div>
        <p v-if="records.restrictedFileCount" class="materials-notice">
          此目录还有
          {{ records.restrictedFileCount }} 个受限文件，当前账号无权查看或处理。
        </p>
      </div>
      <input
        ref="filesInput"
        class="sr-only"
        type="file"
        multiple
        :accept="MATERIAL_UPLOAD_ACCEPT"
        aria-label="选择上传文件"
        :disabled="!canEdit"
        @change="filesChanged"
      /><input
        ref="folderInput"
        class="sr-only"
        type="file"
        webkitdirectory
        multiple
        aria-label="选择上传文件夹"
        :disabled="!canEdit"
        @change="filesChanged"
      />
      <p v-if="preparing" role="status">正在读取并创建上传目录…</p>
      <div v-if="preparation && !preparing" class="materials-notice">
        上传目录准备失败，已保留本次选择。<button
          type="button"
          class="materials-text-button"
          :disabled="busy"
          @click="prepareUploads(null, true)"
        >
          重试</button
        ><button
          type="button"
          class="materials-text-button"
          @click="preparation = null"
        >
          取消本批
        </button>
      </div>
      <MaterialUploadRecords v-if="!externalUploadRecords" ref="uploadRecordsRef" :scope="uploadRecordScope" :session-identity="sessionIdentity" :active="active" :tasks="temporaryUploads" @cancel="cancelUpload" @retry="retryTask" @clear="clearUploads" />
    </template>
    <NameEditDialog
      ref="nameEditor"
      v-model="name"
      :open="Boolean(editor) && editor.mode !== 'move' && !discard"
      :title="editorTitle"
      close-label="关闭文件操作"
      :error-message="editorError"
      :busy="busy"
      :submit-disabled="!canEdit"
      :restore-focus="false"
      @close="requestCloseEditor"
      @submit="saveEditor"
    />
    <dialog
      ref="dialog"
      class="materials-dialog"
      :aria-label="editorTitle"
      @cancel.prevent="requestCloseEditor"
    >
      <form @submit.prevent="saveEditor">
        <header>
          <h3>{{ editorTitle }}</h3>
          <button
            type="button"
            :disabled="busy"
            aria-label="关闭文件操作"
            @click="requestCloseEditor"
          >
            ×
          </button>
        </header>
        <template v-if="editor?.mode === 'move'"
          ><label
            >目标文件夹<select v-model="destination" :disabled="busy">
              <option value="">全部文件（根目录）</option>
              <option
                v-for="folder in moveCandidates"
                :key="folder.id"
                :value="String(folder.id)"
              >
                {{ folder.label }}
              </option>
            </select></label
          ></template
        >
        <p
          v-if="editorError"
          id="materials-editor-error"
          role="alert"
          class="materials-error"
        >
          {{ editorError }}
        </p>
        <footer>
          <button
            type="button"
            class="materials-button"
            :disabled="busy"
            @click="requestCloseEditor"
          >
            取消</button
          ><button
            type="submit"
            class="materials-button primary"
            :disabled="!canEdit"
          >
            {{ busy ? "保存中…" : "保存" }}
          </button>
        </footer>
      </form>
    </dialog>
    <dialog
      ref="deleteDialog"
      class="materials-dialog"
      aria-label="删除资料确认"
      @cancel.prevent="!busy && (deletion = null)"
    >
      <template v-if="deletion"
        ><h3>
          {{ deletion.stage === 2 ? "再次确认删除非空文件夹" : "删除所选资料" }}
        </h3>
        <p>
          将删除 {{ deletion.folderCount }} 个文件夹和
          {{ deletion.fileCount }}
          个文件。删除后无法恢复，其他业务仍引用的附件内容会保留。
        </p>
        <footer>
          <button
            type="button"
            class="materials-button"
            :disabled="busy"
            @click="deletion = null"
          >
            取消</button
          ><button
            type="button"
            class="materials-button danger"
            :disabled="!canEdit"
            @click="confirmDelete"
          >
            {{
              deletion.stage === 1 && deletion.nonempty ? "继续" : "确认删除"
            }}
          </button>
        </footer></template
      >
    </dialog>
    <dialog
      ref="conflictDialog"
      class="materials-dialog"
      aria-label="同名文件处理"
      @cancel.prevent="decideConflict(null)"
    >
      <template v-if="conflict"
        ><h3>同名文件处理</h3>
        <p>
          目标目录已存在“{{
            conflict.name
          }}”。替换只影响此处文件，其他关联保持原样。
        </p>
        <label class="materials-checkbox-label"
          ><input
            v-model="applyAll"
            type="checkbox"
          />应用到本批其他同名文件</label
        >
        <footer>
          <button
            type="button"
            class="materials-button"
            @click="decideConflict(null)"
          >
            取消操作</button
          ><button
            type="button"
            class="materials-button"
            @click="decideConflict('skip')"
          >
            跳过</button
          ><button
            type="button"
            class="materials-button"
            @click="decideConflict('keep')"
          >
            保留两份</button
          ><button
            type="button"
            class="materials-button danger"
            @click="decideConflict('replace')"
          >
            替换
          </button>
        </footer></template
      >
    </dialog>
    <UnsavedChangesDialog
      :open="discard"
      @cancel="continueEditing"
      @confirm="abandon"
    />
    <ProductAttachmentPreview
      :open="!!preview"
      :attachment="preview || {}"
      @close="preview = null"
      @error="error = $event"
    />
    <Teleport to="body"
      ><div
        v-if="menu"
        ref="menuRef"
        role="menu"
        aria-label="资料操作"
        class="product-catalog-context-menu"
        :style="{ left: `${menu.x}px`, top: `${menu.y}px` }"
        @keydown="menuKeys"
        @contextmenu.prevent
      >
        <button
          v-for="action in menuActions"
          :key="action.id"
          type="button"
          role="menuitem"
          :disabled="
            action.disabled ||
            (action.id !== 'open' &&
              action.id !== 'download' &&
              action.id !== 'refresh' &&
              !canEdit)
          "
          :class="{
            'is-section-start': action.section,
            'is-danger-action': action.danger,
          }"
          @click="runMenu(action)"
        >
          <component :is="action.icon" :size="15" /><span>{{
            action.label
          }}</span>
        </button>
      </div></Teleport
    >
  </section>
</template>

<style scoped src="./development-materials.css"></style>
<style src="./product-catalog-context-menu.css"></style>
