// Version candidates come from the authorized project response, never a global directory.
export function proposalVersionLabel(version) {
  return version.versionLabel || version.version_label || (version.semver ? `V${version.semver}` : version.number ? `V${version.number}` : '草稿');
}

export function proposalVersionFilter(versions, selection = 'latest') {
  const seen = new Set();
  const published = (versions || []).filter(version => {
    if (!version.id || version.status !== 'published' || version.deletedAt || version.deleted_at || seen.has(version.id)) return false;
    seen.add(version.id); return true;
  }).slice().sort((a, b) => Number(b.number || 0) - Number(a.number || 0)
    || String(b.publishedAt || b.published_at || b.createdAt || b.created_at || '').localeCompare(String(a.publishedAt || a.published_at || a.createdAt || a.created_at || '')));
  const value = selection || 'latest';
  const latest = published[0];
  const selected = value === 'latest' ? latest : published.find(version => version.id === value);
  const valid = !!latest && (value === 'all' || !!selected);
  const options = latest ? [
    { value: 'latest', label: `${proposalVersionLabel(latest)}（最新）` },
    { value: 'all', label: '全部版本' },
    ...published.map(version => ({ value: version.id, label: proposalVersionLabel(version) })),
  ] : [];
  if (latest && !valid) options.push({ value, label: '所选版本已失效' });
  return {
    options, valid, value,
    versionId: valid && value !== 'all' ? selected.id : undefined,
    label: value === 'all' ? '全部版本' : selected ? proposalVersionLabel(selected) : '',
    error: valid ? '' : latest ? '所选版本已删除或不再可见，请重新选择版本。' : '暂无可见的已发布版本。',
  };
}

export function proposalRowVersionLabel(row, versions = []) {
  const version = versions.find(item => item.id === (row.versionId || row.version_id));
  return version ? proposalVersionLabel(version) : row.versionLabel || row.version_label || '未关联版本';
}
