export const API = "/api/prototype-management";
export const STATUSES = [
  { value: "prototype", label: "原型阶段" },
  { value: "developed", label: "已开发" },
  { value: "abandoned", label: "已放弃" },
];
export const FILE_ACCEPT = ".pdf,.html,.htm,.zip,.txt,.md,.png,.jpg,.jpeg,.gif,.webp,.svg,.doc,.docx,.xls,.xlsx,.csv,.ppt,.pptx,.json,.css,.js";
export const ARCHITECTURE_ACCEPT = ".png,.jpg,.jpeg,.gif,.webp,.svg";
export const MAX_FILE_SIZE = 50 * 1024 * 1024;
export const MAX_VERSION_SIZE = 100 * 1024 * 1024;
export const MAX_FILES = 20;
export const ACTION_LABELS = {
  create: "新建原型", update: "编辑原型", delete: "删除原型", restore: "恢复原型",
  version_create: "上传版本", version_update: "修改版本", version_delete: "删除版本", version_restore: "恢复版本",
  architecture_update: "维护版本架构图",
};
export function attachmentValidationMessage(files, { imagesOnly = false, existing = [] } = {}) {
  const allowed = (imagesOnly ? ARCHITECTURE_ACCEPT : FILE_ACCEPT).split(",");
  const invalid = files.find((file) => file.size <= 0 || file.size > MAX_FILE_SIZE || !allowed.includes(`.${file.name.split(".").at(-1).toLowerCase()}`));
  if (invalid) return `${imagesOnly ? '请选择 PNG、JPG/JPEG、GIF、WEBP 或 SVG 图片' : '请使用支持的文件类型'}，文件不能为空且单文件不超过 50MB：${invalid.name}`;
  const all = [...files, ...existing];
  return all.length > MAX_FILES || all.reduce((sum, file) => sum + file.size, 0) > MAX_VERSION_SIZE
    ? "每个版本最多 20 个文件，合计不超过 100MB（包含原型附件、其他附件和架构图）" : "";
}
const formatter = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
});
export function formatTime(value) {
  const date = new Date(value);
  return value && !Number.isNaN(date.getTime()) ? formatter.format(date).replaceAll("/", "-") : "—";
}
export function formatSize(bytes) {
  return bytes < 1024 ? `${bytes} B` : bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
export function fieldsOf(item = {}) {
  return { name: item.name || "", customer: item.customer || "", description: item.description || "", remarks: item.remarks || "", status: item.status || "prototype", ownerUserId: item.ownerUserId || "" };
}
