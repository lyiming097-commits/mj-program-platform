const text = value => String(value || '').trim();

export function visitPersonMatches(visit, person) {
  const visitId = text(visit.visitorUserId || visit.visitorId || visit.userId);
  const personId = text(person.userId || person.id);
  const visitName = text(visit.visitor || visit.name);
  const personName = text(person.name || person.rawName);
  return visitId && personId ? visitId === personId : Boolean(visitName && personName && visitName === personName);
}

export function visitPersonDepartments(person, employees = []) {
  const userId = text(person.userId || person.visitorUserId || person.visitorId);
  const name = text(person.visitor || person.rawName || person.name);
  const matches = employees.filter(employee => userId
    ? text(employee.userId || employee.id) === userId
    : name && [text(employee.name), text(employee.rawName)].includes(name));
  // Never guess another employee's departments from a shared name.
  const source = (userId ? matches[0] : matches.length === 1 && matches[0]) || person;
  const rows = Array.isArray(source.departments) ? source.departments
    : Array.isArray(source.visitorDepartments) ? source.visitorDepartments
    : [{ name: source.group || source.department || source.dept, id: source.departmentId || source.deptId }];
  const seen = new Set();
  return rows.map(row => ({ ...row, id: text(row.deptId || row.id || row.name), name: text(row.name || row.deptName || row.department) }))
    .filter(row => row.name && !seen.has(row.name) && seen.add(row.name));
}

export function visitPeopleLabel(visit) {
  return (visit.visitParticipants || []).map(person => person.name).filter(Boolean).join('、') || visit.visitor || '-';
}

export function expandVisitParticipants(visits = [], employees = []) {
  return visits.flatMap(visit => {
    const people = Array.isArray(visit.visitParticipants) ? visit.visitParticipants : [];
    if (!people.length) return [{ ...visit, departments: visitPersonDepartments(visit, employees) }];
    const seen = new Set();
    return people.filter(person => {
      const key = text(person.userId) || text(person.name);
      if (!key || seen.has(key)) return false;
      seen.add(key);
      return true;
    }).map(person => {
      const isRegistrar = visitPersonMatches(visit, person);
      const departments = visitPersonDepartments(isRegistrar ? { ...visit, ...person } : person, employees);
      const first = departments[0];
      return {
        ...visit,
        registrar: visit.visitor,
        registrarUserId: visit.visitorUserId,
        visitor: person.name,
        visitorUserId: person.userId,
        // All department aliases belong to this participant, never the registrar.
        departments,
        visitorDepartments: departments,
        department: first?.name || '',
        dept: first?.name || '',
        group: first?.name || '',
        departmentId: first?.id || '',
        deptId: first?.id || '',
        visitorSearch: isRegistrar ? visit.visitorSearch : {},
        dailyCustomerVisitKey: person.dailyCustomerVisitKey || '',
      };
    });
  });
}

export function visitMatchesDepartment(visit, department, employees = [], visitorName = '') {
  return expandVisitParticipants([visit], employees).some(person => (
    (!visitorName || text(person.visitor).includes(text(visitorName)))
    && (!department || (person.departments.length
      ? person.departments.some(row => row.name === department)
      : department === '未分配部门'))
  ));
}

export function visitCustomerKey(visit) {
  if (text(visit.customerId)) return ['id', text(visit.customerId)];
  if (text(visit.customerName)) return ['name', text(visit.customerName)];
  return ['visit', text(visit.sourceVisitId || visit.visitId || visit.id)];
}

export function dailyCustomerVisitKey(visit) {
  if (text(visit.dailyCustomerVisitKey)) return visit.dailyCustomerVisitKey;
  const userId = text(visit.visitorUserId || visit.visitorId);
  return JSON.stringify([
    userId ? ['id', userId] : ['name', text(visit.visitor)],
    text(visit.startTime || visit.date).slice(0, 10),
    visitCustomerKey(visit),
  ]);
}

export function groupDailyCustomerVisits(visits = []) {
  const groups = new Map();
  for (const visit of visits) {
    const key = dailyCustomerVisitKey(visit);
    if (!groups.has(key)) groups.set(key, { key, items: [] });
    groups.get(key).items.push(visit);
  }
  return [...groups.values()];
}

export function uniqueDailyCustomerVisits(visits = []) {
  return groupDailyCustomerVisits(visits).map(group => group.items[0]);
}
