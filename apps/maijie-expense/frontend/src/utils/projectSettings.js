import { accountingBearersLabel } from './accountingDepartment.js';

export function projectBearers(project = {}) {
  const rows = Array.isArray(project.bearers) ? project.bearers
    : project.bearerId ? [{ id: project.bearerId, name: project.bearerName || '' }] : [];
  return rows.map(person => ({ id: String(person.id), name: String(person.name || '') }));
}

export function projectBearerNames(project, employees = []) {
  const people = projectBearers(project);
  return people.length ? accountingBearersLabel({ expenseAttribution: 'project', projectBearers: people }, employees) : '';
}

export function selectEngineeringProject(item, project) {
  return { ...item, accountingDepartment: null, projectId: project?.id || '', projectName: project?.name || '',
    projectBearers: project ? projectBearers(project) : [] };
}
