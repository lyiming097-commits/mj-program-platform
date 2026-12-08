// Project audience is a union of departments and explicitly selected people.
// This is a display helper only; authorization always remains on the server.
export function projectVisibilitySummary(project) {
  if (!project) return '—';
  if ((project.setupState || project.setup_state) === 'pending') return '待设置可见范围';
  const departments = project.departments || [];
  const names = departments.map(department => departments.filter(other => other.name === department.name).length > 1
    ? `${department.name}（${department.id}）` : department.name).join('、') || project.departmentName || project.department_name || '';
  const people = (project.visiblePeople || project.visible_people || []).map(person =>
    person.name + (person.active === false ? '（已停用）' : '')).join('、');
  return [names && `部门：${names}`, people && `人员：${people}`].filter(Boolean).join('；')
    || (project.visiblePeople === undefined && project.visible_people === undefined ? '仅指定人员' : '未设置可见范围');
}

export function openSchoolSummary(project) {
  return (project.openSchools || project.open_schools || []).map(s => s.name + (s.active === false ? '（已停用）' : '')).join('、') || '未向学校开放';
}
