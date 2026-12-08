export const uniqueMemberIds = ids => [...new Set((ids || []).map(String))];

export function accessMemberIds(item, field) {
  return uniqueMemberIds(field === 'readers' ? [...(item?.readers || []), ...(item?.writers || [])] : item?.[field]);
}

export function memberSummary(ids, employees = []) {
  const unique = uniqueMemberIds(ids);
  if (!unique.length) return '未配置';
  const names = new Map(employees.map(person => [String(person.userId ?? person.id), person.name]));
  const text = unique.slice(0, 2).map(id => names.get(id) || id).join('、');
  return unique.length > 2 ? `${text} 等 ${unique.length} 人` : `${text}（${unique.length} 人）`;
}
