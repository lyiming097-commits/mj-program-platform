export const MATTER_GROUP_COLORS = ["blue", "teal", "violet", "amber", "rose", "slate"];

export function matterGroupFor(groups, item) {
  return (groups || []).find(group => group.id === item?.matterGroupId);
}

export function matterGroupNameError(name, groups, editingId = "") {
  const value = name.trim();
  if (!value || [...value].length > 40) return "事项名称请填写 1 至 40 个字符。";
  if (groups.some(group => group.id !== editingId && group.name.trim().toLowerCase() === value.toLowerCase())) return "已有同名事项，请换一个名称。";
  return "";
}

export function createExpenseMatterGroup(name, groups) {
  if (groups.length >= 50 || matterGroupNameError(name, groups)) return null;
  return {
    id: `matter-${crypto.randomUUID()}`,
    name: name.trim(),
    color: MATTER_GROUP_COLORS[groups.length % MATTER_GROUP_COLORS.length],
  };
}

export function matterGroupsCompatibilityError(form, version) {
  if (!(version >= 1) && (form.matterGroups?.length || form.items.some(item => item.matterGroupId))) {
    return "事项分组正在预览，配套后端发布后可保存；当前分组会保留在此页面。";
  }
  return "";
}
