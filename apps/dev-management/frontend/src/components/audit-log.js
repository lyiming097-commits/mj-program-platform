const fieldLabels = new Map(Object.entries({
  requirementNo: "硬件需求编号",
  defectNo: "软件需求编号",
  projectNo: "项目编号",
  taskNo: "任务编号",
  attachmentNo: "附件编号",
  catalogNo: "目录编号",
  branchNo: "分支编号",
  logNo: "版本记录编号",
  title: "标题",
  name: "名称",
  description: "描述",
  detail: "任务详情",
  summary: "说明",
  acceptanceCriteria: "验收标准",
  customer: "客户",
  company: "公司",
  productCamp: "产品阵营",
  productArchiveId: "产品档案 ID",
  productDomain: "产品域",
  productCategoryA: "二级分类",
  productCategoryB: "产品分类",
  kingdeeCode: "金蝶编码",
  product: "产品",
  productType: "适用类型",
  requirementType: "硬件需求类型",
  source: "硬件需求类型",
  defectType: "软件需求类型",
  owner: "负责人",
  assignee: "执行人",
  author: "版本作者",
  priority: "优先级",
  status: "状态",
  stage: "所属阶段",
  risk: "风险等级",
  score: "综合评分",
  valueScore: "价值评分",
  effortScore: "工作量评分",
  riskScore: "风险评分",
  progress: "项目进度",
  progressLog: "进度记录",
  projectProgress: "项目进度",
  projectStatus: "项目状态",
  createdDate: "创建日期",
  targetDate: "目标日期",
  developmentMonth: "开发月份",
  startDate: "开始日期",
  dueDate: "截止日期",
  releaseDate: "发布日期",
  completedAt: "完成时间",
  completedByUserId: "完成人用户 ID",
  projectType: "项目类型",
  project: "所属项目",
  projects: "关联项目",
  affectedRequirement: "受影响硬件需求",
  requirements: "关联硬件需求",
  softwareDefects: "关联软件需求",
  participants: "项目参与人",
  template: "项目模板",
  templateKey: "模板标识",
  revision: "模板修订号",
  stages: "阶段配置",
  stage: "所属阶段",
  currentStage: "当前阶段",
  stageKey: "阶段标识",
  sequenceNo: "阶段顺序",
  lifecyclePeriod: "生命周期周期",
  estimatedDays: "预计天数",
  gateStatus: "关卡状态",
  gateNote: "关卡说明",
  plannedStartDate: "计划开始日期",
  plannedDueDate: "计划完成日期",
  actualStartDate: "实际开始日期",
  actualEndDate: "实际完成日期",
  outputKey: "产出标识",
  required: "是否必填",
  result: "产出结果",
  submittedByUserId: "提交人用户 ID",
  submittedAt: "提交时间",
  fixed: "是否固定任务",
  sortOrder: "排序",
  extension: "扩展信息",
  attachments: "关联附件",
  active: "是否启用",
  branch: "所属分支",
  parentBranch: "父分支",
  baseVersion: "来源版本",
  branchType: "分支类型",
  versionType: "版本类型",
  version: "版本号",
  initialRequirement: "初始硬件需求",
  updates: "更新内容",
  catalogMode: "目录模式",
  catalogCompany: "目录公司",
  catalogCamp: "目录产品阵营",
  contentType: "文件类型",
  sizeBytes: "文件大小",
  category: "附件分类",
  uploadedByUserId: "上传人用户 ID",
  metadata: "附件元数据",
  links: "附件关联对象",
  catalogType: "目录类型",
  paths: "目录节点",
  rules: "权限规则",
  versionAttachmentRetention: "滑动保留附件数",
  enabled: "是否启用",
  retainedVersionCount: "保留版本数",
  softDeleteDays: "历史清理期限",
  restoredAttachmentCount: "恢复附件数",
  purgeStatus: "清理状态",
}));

const permissionLabels = new Map(Object.entries({
  admin: "总管理",
  project_admin: "项目管理",
  project_participant: "项目参与者",
  requester: "需求方（历史）",
  executor: "个人执行者（历史）",
}));

const permissionScopeLabels = new Map(Object.entries({
  department: "部门",
  departmentSub: "部门及下级",
  employee: "成员",
  excludedEmployee: "排除成员",
}));

export const AUDIT_TEXT_FILTER_DEBOUNCE_MS = 300;

export function createAuditTextFilterScheduler(
  callback,
  {
    delay = AUDIT_TEXT_FILTER_DEBOUNCE_MS,
    setTimer = globalThis.setTimeout,
    clearTimer = globalThis.clearTimeout,
  } = {},
) {
  let timer = null;

  function cancel() {
    if (timer === null) return;
    clearTimer(timer);
    timer = null;
  }

  function run() {
    timer = null;
    callback();
  }

  return {
    schedule() {
      cancel();
      timer = setTimer(run, delay);
    },
    flush() {
      cancel();
      callback();
    },
    cancel,
  };
}

function optionLabel(value, options) {
  const normalized = String(value || "");
  return (Array.isArray(options) ? options : []).find((item) => item.value === normalized)?.label || "";
}

export function auditObjectTypeLabel(value, options = []) {
  return optionLabel(value, options) || "其他业务对象";
}

export function auditActionLabel(value, options = []) {
  return optionLabel(value, options) || "其他操作";
}

export function auditFieldLabel(value, objectType = "") {
  const key = String(value || "");
  const type = String(objectType || "");
  if (key === "stage" && type === "requirement") return "硬件需求阶段";
  if (key === "stage" && type === "software_defect") return "软件需求阶段";
  if (key === "priority" && type === "requirement") return "硬件需求优先级";
  if (key === "priority" && type === "software_defect") return "软件需求优先级";
  return fieldLabels.get(key) || "其他信息";
}

export function formatAuditDateTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  const pad = (number) => String(number).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

export function formatAuditJson(value) {
  if (!value || typeof value !== "object" || !Object.keys(value).length) return "无";
  return JSON.stringify(value, null, 2);
}

function owns(object, key) {
  return Boolean(object && typeof object === "object" && Object.prototype.hasOwnProperty.call(object, key));
}

function canonicalValue(value) {
  if (Array.isArray(value)) return `[${value.map(canonicalValue).join(",")}]`;
  if (value && typeof value === "object") {
    return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${canonicalValue(value[key])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

function referenceLabel(value) {
  if (!value || Array.isArray(value) || typeof value !== "object" || !("label" in value)) return "";
  const label = String(value.label || "未命名业务内容");
  return value.kingdeeCode ? `${label}（金蝶编码：${value.kingdeeCode}）` : label;
}

function summarizeComplexValue(value) {
  if (!value || Array.isArray(value) || typeof value !== "object") return "";
  if (value.permission) {
    const role = permissionLabels.get(String(value.permission)) || "历史权限";
    const scope = permissionScopeLabels.get(String(value.scopeType || "")) || "授权范围";
    const target = referenceLabel(value.target);
    return target ? `${role} · ${scope}：${target}` : `${role} · ${scope}`;
  }
  const reference = referenceLabel(value);
  if (reference) return reference;
  if (value.title) return String(value.title);
  if (value.name) return String(value.name);
  if (value.company || value.productCamp || value.product) {
    const path = [value.company, value.productCamp, value.product].filter(Boolean).join(" / ");
    if (path) return path;
  }
  if (value.target && typeof value.target === "object" && value.target.label) {
    return `面向${value.target.label}的权限规则`;
  }
  return "内容已调整";
}

export function formatAuditValue(value, present = true) {
  if (!present || value === null || value === undefined || value === "") return "未填写";
  if (typeof value === "boolean") return value ? "是" : "否";
  if (typeof value === "number") return Number.isFinite(value) ? String(value) : "未填写";
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.length ? `${value.length} 项内容` : "未填写";
  if (value && typeof value === "object") return summarizeComplexValue(value);
  return "未填写";
}

export function formatAuditChangeValue(row, value, present = true) {
  if (!row?.businessKnown) return present ? "内容已调整" : "未填写";
  if (row.key === "productType") {
    return value === "software" ? "软件" : value === "hardware" ? "硬件" : formatAuditValue(value, present);
  }
  return formatAuditValue(value, present);
}

export function diffAuditCollection(before, after) {
  const remainingAfter = (Array.isArray(after) ? after : []).map((value) => ({
    signature: canonicalValue(value),
    value,
    matched: false,
  }));
  const removed = [];
  for (const value of Array.isArray(before) ? before : []) {
    const signature = canonicalValue(value);
    const match = remainingAfter.find((item) => !item.matched && item.signature === signature);
    if (match) match.matched = true;
    else removed.push(value);
  }
  return {
    added: remainingAfter.filter((item) => !item.matched).map((item) => item.value),
    removed,
  };
}

export function buildAuditChangeRows(log = {}) {
  const before = log.beforeValues && typeof log.beforeValues === "object" ? log.beforeValues : {};
  const after = log.afterValues && typeof log.afterValues === "object" ? log.afterValues : {};
  const keys = [...new Set([
    ...(Array.isArray(log.changedFields) ? log.changedFields : []),
    ...Object.keys(before),
    ...Object.keys(after),
  ])].filter((key) => !String(key).endsWith("UserId"));
  return keys.map((key) => {
    const beforePresent = owns(before, key);
    const afterPresent = owns(after, key);
    const beforeValue = before[key];
    const afterValue = after[key];
    const collection = Array.isArray(beforeValue) || Array.isArray(afterValue);
    const collectionDiff = collection ? diffAuditCollection(beforeValue, afterValue) : { added: [], removed: [] };
    return {
      key,
      label: auditFieldLabel(key, log.objectType),
      businessKnown: fieldLabels.has(key),
      beforePresent,
      afterPresent,
      beforeValue,
      afterValue,
      collection,
      added: collectionDiff.added,
      removed: collectionDiff.removed,
      changeType: !beforePresent ? "created" : !afterPresent ? "deleted" : "updated",
    };
  });
}

export function isLegacyAuditLog(log = {}) {
  return Number(log.detailVersion || 0) < 1;
}

export function auditChangeSummary(log = {}) {
  if (isLegacyAuditLog(log)) return "旧日志未记录具体内容";
  const fields = Array.isArray(log.changedFields) ? log.changedFields : [];
  const count = Math.max(0, Number(log.changeCount ?? fields.length) || 0);
  if (!count) return "未记录具体变化";
  const labels = fields.slice(0, 3).map((field) => auditFieldLabel(field, log.objectType));
  return `${labels.join("、")}${count > labels.length ? `等 ${count} 项变化` : `，共 ${count} 项变化`}`;
}

export function buildAuditQuery(filters = {}, page = 1, pageSize = 20) {
  const query = {
    page: Math.max(1, Number(page) || 1),
    pageSize: Math.max(1, Number(pageSize) || 20),
  };
  for (const key of ["search", "actor", "objectType", "action", "createdFrom", "createdTo"]) {
    const value = String(filters[key] || "").trim();
    if (value) query[key] = value;
  }
  return query;
}
