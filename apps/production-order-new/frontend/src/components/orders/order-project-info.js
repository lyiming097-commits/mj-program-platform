export const integrationWorkOptions = [
  { value: '工程', field: 'integrationEngineeringArea', label: '工程施工面积（㎡）' },
  { value: '布线', field: 'integrationWiringClassrooms', label: '布线教室（间）' },
  { value: '设备', field: 'integrationEquipmentClassrooms', label: '设备教室（间）' },
  { value: '家具', field: 'integrationFurnitureClassrooms', label: '家具教室（间）' },
];
export const integrationPresets = ['工程+设备+家具', '工程+设备', '工程+家具', '布线+设备', '布线+家具', '工程'];
// Keep historical CRM snapshot values when saving the simplified order form.
const legacySnapshotKeys = ['purchaseNeed', 'classroomCount', 'canParticipate', 'cannotParticipate'];
const stringKeys = ['orderType', 'totalAmount', 'projectTime', 'customerId', 'customerName', 'dealerCustomerId',
  'dealerCustomerName', 'solutionOwnerUserId', 'solutionOwnerName', 'expectedCompletionStartDate',
  'expectedCompletionEndDate', ...integrationWorkOptions.map(item => item.field), ...legacySnapshotKeys];

export function normalizeProjectInfo(value = {}) {
  const source = value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  return {
    version: 1,
    ...Object.fromEntries(stringKeys.map(key => [key, String(source[key] ?? '').trim()])),
    integrationWorkTypes: Array.isArray(source.integrationWorkTypes)
      ? integrationWorkOptions.map(item => item.value).filter(value => source.integrationWorkTypes.includes(value)) : [],
    deadlineMustFinish: typeof source.deadlineMustFinish === 'boolean' ? source.deadlineMustFinish : null,
    participants: Array.isArray(source.participants) ? source.participants.map(String).filter(Boolean) : [],
    participantUserIds: Array.isArray(source.participantUserIds) ? source.participantUserIds.map(String).filter(Boolean) : [],
  };
}

export function projectInfoFromOpportunity(opportunity = {}) {
  return normalizeProjectInfo({ ...opportunity,
    projectTime: String(opportunity.projectTime || opportunity.expectedCloseDate || '').slice(0, 7),
    totalAmount: opportunity.totalAmount ?? opportunity.projectTotalAmount ?? opportunity.amount ?? '',
  });
}

function validDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith('0000')) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

export function validateProjectInfo(value = {}) {
  const info = normalizeProjectInfo(value);
  const missing = [];
  const add = (key, label) => missing.push({ key: `projectInfo.${key}`, label });
  for (const [key, label] of [['customerId', '终端用户'], ['projectTime', '项目时间']]) {
    if (!info[key]) add(key, label);
  }
  if (!['产品销售', '项目销售'].includes(info.orderType)) add('orderType', '订单类型');
  if (info.projectTime && (!/^\d{4}-(0[1-9]|1[0-2])$/.test(info.projectTime) || info.projectTime.startsWith('0000'))) add('projectTime', '项目时间');
  return missing;
}
