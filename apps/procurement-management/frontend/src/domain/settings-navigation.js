// Presentation groups are independent of the persisted settings snapshot.
const tab = (id, label, path) => ({ id, label, path });

const SETTING_DEFINITIONS = [
  { id: 'options', label: '采购基础资料', tabs: [
    tab('demandTypes', '需求类型', 'options.demandTypes'),
    tab('materialTypes', '采购物料类型', 'options.materialTypes'),
  ] },
  { id: 'productRules', label: '产品与采购分工', tabs: [
    tab('seriesPurchasers', '分类采购负责人', 'productRules.categoryPurchasers'),
  ] },
  { id: 'workflow', label: '流程与时间', tabs: [
    tab('nodeDays', '采购节点工期', 'workflow.nodeDays'),
    tab('reminderRules', '提醒规则', 'workflow.reminderRules'),
    tab('targetDateRules', '目标到货倒排规则', 'workflow.targetDateRules'),
  ] },
  { id: 'supplier', label: '供应商与匹配', tabs: [
    tab('supplierStatuses', '供应商状态', 'supplier.statuses'),
    tab('supplierMatching', '供应商匹配规则', 'supplier.matching'),
  ] },
];

const tabsById = new Map(SETTING_DEFINITIONS.flatMap(group => group.tabs).map(item => [item.id, item]));
tabsById.set('materialPurchasers', tab('materialPurchasers','固定物料采购分工','productRules.materialPurchasers'));
const desktopLabels = {
  seriesPurchasers: '分类采购负责人',
  nodeDays: '节点标准工期',
  reminderRules: '到期与逾期提醒',
};
const desktopHelp = {
  seriesPurchasers: '按产品档案一级、二级、三级分类分别设置采购负责人；具体产品按三级、二级、一级顺序回退，同名分类按稳定 ID 隔离。',
  nodeDays: '各节点的标准耗时，单位为天；实际进入节点时冻结工期与截止日期，仅影响后续计划。',
  reminderRules: '仅控制站内临期、宽限期与逾期标识，不自动创建催办。',
  targetDateRules: '根据交付或使用日期，扣除生产时间与采购预留天数，计算目标到货日期。',
};
const desktopGroup = (id, label, ids) => ({
  id, label,
  tabs: ids.map(id => ({ ...tabsById.get(id), label: desktopLabels[id] || tabsById.get(id).label, help: desktopHelp[id] })),
});

export const DESKTOP_SETTINGS_GROUPS = [
  desktopGroup('options', '基础资料', ['demandTypes', 'materialTypes']),
  desktopGroup('productRules', '产品与采购分工', ['seriesPurchasers', 'materialPurchasers']),
  desktopGroup('workflow', '流程与时效', ['nodeDays', 'reminderRules', 'targetDateRules']),
  desktopGroup('supplier', '供应商', ['supplierStatuses', 'supplierMatching']),
  { id: 'commerceIntegration', label: '商务订单对接', tabs: [tab('commerceIntegration', '商务订单对接', null)] },
  { id: 'ledgerMaintenance', label: '账套维护', tabs: [tab('ledgerMaintenance', '账套维护', null)] },
  { id: 'permissions', label: '应用权限设置', tabs: [tab('permissions', '应用权限设置', null)] },
];

export const SETTINGS_PAGES = ['settings', 'procurementSettings', 'ledgerMaintenance', 'permissions'];
export const SETTINGS_MANAGEMENT_PATHS = {
  ledgerMaintenance: '/procurement-management/settings/ledgers/',
  permissions: '/procurement-management/settings/permissions/',
};

export const settingsGroupsFor = () => DESKTOP_SETTINGS_GROUPS;

export function resolveSettingsSelection(query) {
  const params = new URLSearchParams(query || '');
  const groups = settingsGroupsFor();
  const groupId = params.get('group');
  const tabId = params.get('tab');
  const owner = groups.find(group => group.tabs.some(item => item.id === tabId));
  if (owner) return { group: owner.id, tab: tabId };
  const group = groups.find(item => item.id === groupId);
  if (group) return { group: group.id, tab: group.tabs[0].id };
  return { group: groups[0].id, tab: groups[0].tabs[0].id };
}


export function settingsTabValue(snapshot, id) {
  if (id === 'seriesPurchasers') {
    return {
      categoryPurchasers: snapshot?.productRules?.categoryPurchasers,
    };
  }
  const path = tabsById.get(id)?.path;
  return path ? path.split('.').reduce((value, key) => value?.[key], snapshot) : undefined;
}
