// Keep historical proposal links available through the desktop navigation adapter.
export async function resolveLegacyProposal({ state, api, profile, canCreate, signal }) {
  const value = key => Array.isArray(state[key]) ? String(state[key][0] || '') : String(state[key] || '');
  const internal = profile === 'internal';
  const proposal = value('proposal');
  const creating = value(internal ? 'proposal_mode' : 'mode') === 'new';
  let project = proposal ? '' : value(internal ? 'proposal_project' : 'project') || value(internal ? 'filter_project' : 'projectFilter') || value('project');
  signal?.throwIfAborted();
  if (proposal) {
    const record = await api.proposal(proposal, signal);
    signal?.throwIfAborted();
    project = String(record.projectId || record.project_id || '');
    if (!project) throw new Error('提议不存在或已不可访问。');
  }
  if (!project) return {};
  const record = await api.project(project, signal);
  signal?.throwIfAborted();
  const query = { project, tab: 'proposals' };
  const type = value('proposal_type') || value(internal ? 'pt' : 'proposalType');
  if (['annotation', 'normal'].includes(type)) query[internal ? 'pt' : 'proposalType'] = type;
  if (proposal) query.proposal = proposal;
  else if (creating && canCreate) {
    query[internal ? 'proposal_mode' : 'proposalMode'] = 'new';
    const version = value(internal ? 'proposal_version' : 'version');
    if (internal) query.proposal_project = project;
    if (version) query[internal ? 'proposal_version' : 'proposalVersion'] = version;
  }
  return query;
}

export function legacyProposalError(error) {
  const status = Number(error?.status || error?.code || 0);
  if (status === 404) return '提议或所属项目不存在、已删除或已不可访问。';
  if (status === 403) return '无权查看该提议或所属项目。';
  if (status === 401) return '登录已失效，请重新登录。';
  return error?.message || '暂时无法定位提议，请重试。';
}
