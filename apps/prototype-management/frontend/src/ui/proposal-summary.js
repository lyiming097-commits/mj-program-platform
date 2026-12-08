// Display metadata only. Summary examples never read or analyze proposal bodies.
export function proposalSummaryFilters(query = {}, options = {}) {
  const result = [];
  const add = (label, value) => { if (value) result.push({ label, value: String(value) }); };
  const selected = (items, id, fallback) => items?.find(item => String(item.id ?? item.value) === String(id))?.name
    || items?.find(item => String(item.id ?? item.value) === String(id))?.label || fallback;
  const statuses = { pending: '待受理', returned: '已退回', processing: '处理中', review: '完成待确认', completed: '已完成' };
  const scopes = { all: '全部提议', mine: '我提交的', assigned: '我负责的', confirm: '待我确认', pending: '待受理' };
  add('范围', scopes[query.scope || 'all'] || '当前范围');
  add('版本', options.versionLabel || '全部版本');
  if (query.q) add('搜索', query.q);
  if (query.project) add('项目', selected(options.projects, query.project, '所选项目'));
  if (query.school) add('学校', selected(options.schools, query.school, '所选学校'));
  if (query.status) add('阶段', statuses[query.status] || '所选阶段');
  if (query.attention) add('待办', query.attention === 'accept' ? '待我受理' : query.attention === 'confirm' ? '待我确认' : '当前待办');
  if (query.proposal_type) add('类型', query.proposal_type === 'annotation' ? '标注提议' : '普通提议');
  if (query.creator) add('提议人', selected(options.people, query.creator, '所选提议人'));
  if (query.assignee) add('负责人', selected(options.assignees, query.assignee, '所选负责人'));
  return result;
}
