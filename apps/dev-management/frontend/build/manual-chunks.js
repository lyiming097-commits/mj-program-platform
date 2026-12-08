const APPLICATION_CHUNKS = new Map([
  ["/src/components/product-development/RequirementsBoard.vue", "workspace-requirements"],
  ["/src/components/product-development/ProjectsBoard.vue", "workspace-projects"],
  ["/src/components/product-development/TasksBoard.vue", "workspace-tasks"],
  ["/src/components/product-development/VersionsBoard.vue", "workspace-versions"],
  ["/src/components/product-development/ScheduleBoard.vue", "workspace-schedule"],
  ["/src/components/product-development/ProjectTemplatesBoard.vue", "workspace-templates"],
  ["/src/components/GeneralSettingsBoard.vue", "settings-general"],
  ["/src/components/AdminPermissionSettings.vue", "settings-permissions"],
  ["/src/components/AuditLogBoard.vue", "settings-audit"],
  ["/src/components/MallStatisticsBoard.vue", "statistics"],
]);

const DOCX_ARCHIVE_PACKAGES = new Set([
  "core-util-is",
  "immediate",
  "inherits",
  "isarray",
  "jszip",
  "lie",
  "pako",
  "process-nextick-args",
  "readable-stream",
  "safe-buffer",
  "setimmediate",
  "string_decoder",
  "util-deprecate",
]);

const DOCX_SUPPORT_PACKAGES = new Set([
  "@xmldom/xmldom",
  "argparse",
  "base64-js",
  "bluebird",
  "dingbat-to-unicode",
  "duck",
  "lop",
  "option",
  "path-is-absolute",
  "sprintf-js",
  "underscore",
  "xmlbuilder",
]);

export function normalizeModuleId(moduleId) {
  return String(moduleId || "").replaceAll("\\", "/").split("?", 1)[0];
}

function packageNameFromModuleId(moduleId) {
  const marker = "/node_modules/";
  const markerIndex = moduleId.lastIndexOf(marker);
  if (markerIndex === -1) return "";

  const segments = moduleId.slice(markerIndex + marker.length).split("/");
  if (segments[0]?.startsWith("@")) return segments.slice(0, 2).join("/");
  return segments[0] || "";
}

function applicationChunk(moduleId) {
  for (const [suffix, chunkName] of APPLICATION_CHUNKS) {
    if (moduleId.endsWith(suffix)) return chunkName;
  }
  return undefined;
}

export function createManualChunks(rawModuleId) {
  const moduleId = normalizeModuleId(rawModuleId);
  const pageChunk = applicationChunk(moduleId);
  if (pageChunk) return pageChunk;

  const packageName = packageNameFromModuleId(moduleId);
  if (!packageName) return undefined;

  if (packageName === "@vue-flow/core"
    || packageName.startsWith("@vueuse/")
    || packageName.startsWith("d3-")) {
    return "vendor-canvas";
  }

  if (packageName === "vue" || packageName === "vue-demi" || packageName.startsWith("@vue/")) {
    return "vendor-vue";
  }

  if (packageName === "@lucide/vue") return "vendor-icons";
  if (packageName === "mammoth") return "preview-docx";
  if (DOCX_ARCHIVE_PACKAGES.has(packageName)) return "preview-docx-archive";
  if (DOCX_SUPPORT_PACKAGES.has(packageName)) return "preview-docx-support";

  return undefined;
}
