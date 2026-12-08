const text = value => String(value ?? '').trim();
export const CONTACT_TAGS = ['决策人', '关键人', '骨干', '普通人员', '其他'];
export const GAIN_TYPES = ['商机信息', '竞品信息', '行业信息', '产品信息', '其他'];
export const VISIT_SUMMARY_FIELDS = [
  { key: 'otherContent', label: '补充内容', section: 'summary_other_content' },
  { key: 'problems', label: '问题记录', section: 'summary_problems' },
  { key: 'result', label: '实际结果', section: 'summary_result' },
  { key: 'nextActions', label: '下一步动作', section: 'summary_next_actions' },
];
export function visitSummaryValue(item, key) {
  return key === 'otherContent' ? item?.entryDetails?.otherContent : item?.[key];
}
export function newEntryId(prefix) { return `${prefix}-${crypto.randomUUID()}`; }
export function normalizeContact(value = {}) {
  const fields = ['id', 'customerContactId', 'name', 'department', 'position', 'phone', 'tag', 'note', 'incompleteDueDate', 'collectedAt'];
  return { ...Object.fromEntries(fields.map(key => [key, text(value[key])])),
    ...(Object.hasOwn(value, 'wechat') ? { wechat: text(value.wechat) } : {}),
    ...(value.original && typeof value.original === 'object' ? { original: { ...value.original } } : {}) };
}
export function normalizeGain(value = {}) {
  return Object.fromEntries(['id', 'type', 'title', 'product', 'amount', 'stage', 'note'].map(key => [key, text(value[key])]));
}
export function gainContentText(gain = {}) {
  return [gain.note, gain.title, gain.product, gain.amount && `金额/规模：${gain.amount}`, gain.stage && `阶段：${gain.stage}`]
    .map(text)
    .filter(Boolean)
    .join('\n');
}
export function normalizeEntry(value = {}) {
  return {
    city: text(value.city), companions: text(value.companions), otherContent: text(value.otherContent),
    contacts: (Array.isArray(value.contacts) ? value.contacts : []).map(normalizeContact),
    ...(Array.isArray(value.contactUpdates) ? { contactUpdates: value.contactUpdates.map(normalizeContact) } : {}),
    gains: (Array.isArray(value.gains) ? value.gains : []).map(normalizeGain),
  };
}
export function contactMissing(person) {
  return [!text(person.name) && '姓名', !text(person.phone) && '电话',
    !(text(person.department) || text(person.position)) && '职位'].filter(Boolean);
}

export function sameContact(left, right) {
  return Boolean((left.customerContactId && right.customerContactId && left.customerContactId === right.customerContactId)
    || (left.id && left.id === right.id)
    || (left.name && left.name === right.name && left.phone === right.phone));
}

export function visitCompleteness(item) {
  const skip = new Set(['id', 'slotKey', 'customerContactId', 'collectedAt', 'original', 'detailOpen']);
  const values = value => Array.isArray(value) ? value.flatMap(values) : value && typeof value === 'object'
    ? Object.entries(value).filter(([key]) => !skip.has(key)).flatMap(([, child]) => values(child))
    : text(value) && value !== false ? [value] : [];
  const entry = item.entryDetails || {};
  const filled = values([item.customerName, item.objectType, item.place, item.purpose, item.result,
    item.objectRecord, item.discoveries, item.problems, item.nextActions, item.people, entry.otherContent,
    entry.contacts, entry.gains, item.currentYearProjects, item.historicalRelatedProjects,
    item.dealerUserRelations, item.products, item.salesRating, item.ratingReason, item.dealerOrg,
    item.ratingScores, item.customDimensions,
    item.cooperationProducts?.filter(row => row.status !== 'unknown' || row.reason || row.localCompetitor)]).length;
  return Math.round(Math.min(24, filled) / 24 * 100);
}
