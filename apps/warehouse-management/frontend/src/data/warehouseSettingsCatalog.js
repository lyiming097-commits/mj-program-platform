import { SCREENSHOT_FIELDS } from './finance/screenshotFields.js';

export const SETTINGS_GROUPS = [
  {
    id: "common",
    label: "通用设置",
    title: "通用基础参数",
    note: "所有模块都会共用的主数据、仓库、库位和条码规则。",
    tabs: [
      { id: "materials", label: "物料档案", note: "物料及科目来自产品档案，只读查询；默认仓库在具体公司下独立配置。" },
      { id: "companies", label: "公司管理", note: "公司资料由应用管理员维护；有业务引用的公司只能停用。采购对接按当前公司单独配置，公司范围不改变 App 权限。" },
      { id: "warehouses", label: "仓库设置", note: "维护仓库分类、负责人、库容和仓库级条码。" },
      { id: "locations", label: "库位设置", note: "维护具体库位、库位分类、路径标签和智能仓储能力。" },
      { id: "barcodes", label: "条码管理", note: "维护物料、批次、库位和单据条码规则、模板和打印记录。" },
    ],
  },
  {
    id: "overview",
    label: "仓储总览",
    title: "仓储总览参数",
    note: "维护库龄分析使用的天数、变动次数和金额阈值。",
    tabs: [
      { id: "agingRules", label: "库龄规则", note: "配置短库龄高频、长库龄低频和异常关注规则。" },
    ],
  },
  {
    id: "movement",
    label: "出入库管理",
    title: "出入库管理参数",
    note: "维护出入库清单字段的显隐与顺序。",
    tabs: [
      { id: "movementList", label: "清单字段", note: "配置出入库日期展开清单里默认显示的主要字段。" },
    ],
  },
  {
    id: "permissions",
    label: "权限分配",
    title: "权限分配",
    note: "按部门和人员配置仓储 App 管理员权限，权限为整个 App 范围。",
    tabs: [
      { id: "permissions", label: "权限分配", note: "权限分配属于整个仓储 App，不按公司范围切换；只有应用管理员可以维护。" },
    ],
  },
];

export const AGING_RULE_NAMES = ["短库龄高频", "长库龄低频", "高金额异常"];

export function isSupportedParameter(row) {
  return row.moduleKey === 'agingRules' && AGING_RULE_NAMES.includes(row.name);
}

export const MOVEMENT_FIELD_SOURCE_OPTIONS = [
  { value: "party", label: "往来方 / 去向" },
  { value: "warehouse", label: "仓库 / 库位" },
  { value: "quantity", label: "数量" },
  { value: "status", label: "状态" },
  { value: "source", label: "来源单据" },
  { value: "owner", label: "负责人" },
  { value: "itemCount", label: "物料数" },
  { value: "date", label: "业务日期" },
  { value: "priority", label: "优先级" },
  { value: "note", label: "备注" },
  ...SCREENSHOT_FIELDS.map(field=>({value:field.key,label:field.label})),
];

export const SETTINGS_TAB_ACTIONS = {
  companies: { type: "company", label: "新增公司" },
  warehouses: { type: "warehouse", label: "新增仓库" },
  locations: { type: "location", label: "新增库位" },
  barcodes: { type: "barcodeRule", label: "新增条码规则" },
  movementList: { type: "movementField", label: "新增清单字段" },
};

export function settingsTabDescription(tab) {
  const descriptions = {
    agingRules: "维护短库龄高频、长库龄低频和高金额异常的判定阈值。请保留现有规则文字格式；停用后使用系统默认阈值。",
    movementList: "调整出入库清单字段的显隐与顺序；单据号、业务类型和查看操作始终保留。",
    barcodes: "维护物料、批次、库位和单据条码的规则、模板及打印记录；库位码用于上架、拣货和盘点，单据码用于收发复核。",
    permissions: "权限分配属于整个仓储 App，不按公司范围切换；只有应用管理员可以维护。",
  };
  return descriptions[tab.id] || tab.note;
}

export function resolveSettingsTarget(search = "") {
  const params = new URLSearchParams(search);
  return normalizeSettingsTarget(params.get("group"), params.get("tab"));
}

export function normalizeSettingsTarget(groupId, tabId) {
  const retired = {
    initialData: ['common', 'materials'],
    overviewMetrics: ['overview', 'agingRules'],
    movementProcess: ['movement', 'movementList'],
    query: ['common', 'materials'],
    inventoryRules: ['common', 'materials'],
    workRules: ['common', 'materials'],
  };
  if (Object.hasOwn(retired, tabId)) [groupId, tabId] = retired[tabId];
  const group = SETTINGS_GROUPS.find((item) => item.id === groupId) || SETTINGS_GROUPS[0];
  const tab = group.tabs.find((item) => item.id === tabId) || group.tabs[0];
  return { group, tab };
}
