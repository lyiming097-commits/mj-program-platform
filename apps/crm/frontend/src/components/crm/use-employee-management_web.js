import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue';
import { apiGet, apiPost } from '@/api';
import { loadAttendanceGroupSettings, loadCrmSalespersonInfo, loadVisitStats } from './crm-api_web.js';
import { createDepartmentOrderMap, normalizeDepartmentId, sortDepartmentsByOrder } from './department-order_web.js';
import { loadRegionDirectory } from './region-directory.js';
import { normalizeSalesGrade } from './sales-grades.js';
import { territoryDirectory, territoryProvinceSummaries } from './sales-territories.js';
import { expandVisitParticipants, uniqueDailyCustomerVisits } from './visit-counting_web.js';

const rows = value => Array.isArray(value) ? value : [];
const id = value => String(value ?? '').trim();
const userId = person => id(person?.userId ?? person?.id);
const levelOrder = { 组长: 0, 副组长: 1, 组员: 2 };
const normalizedCodes = codes => [...new Set(rows(codes).map(id).filter(Boolean))].sort();
const sameCodes = (left, right) => JSON.stringify(normalizedCodes(left)) === JSON.stringify(normalizedCodes(right));
const emptyCodes = Object.freeze([]);
const employeeName = person => id(person.name || person.displayName || person.userId);
const jobCategory = person => id(person.organizationJobCategory);

function monthInChina() {
  const parts = new Intl.DateTimeFormat('en', { timeZone: 'Asia/Shanghai', year: 'numeric', month: 'numeric' })
    .formatToParts(new Date());
  return Object.fromEntries(parts.filter(part => ['year', 'month'].includes(part.type)).map(part => [part.type, Number(part.value)]));
}

export function formalEmployeeCount(people) {
  if (!people.every(person => jobCategory(person))) return null;
  return new Set(people.filter(person => jobCategory(person) === '正式员工')
    .map(person => id(person.organizationPersonId) || userId(person)).filter(Boolean)).size;
}

function summarizeAttendance(response) {
  const summaries = new Map();
  for (const row of rows(response?.items)) {
    const key = userId(row);
    if (!key) continue;
    const previous = summaries.get(key) || { enabled: null, target: null };
    const enabled = row.noAttendance || row.isBuiltinGroup ? false : row.attendanceEnabled;
    if (typeof enabled === 'boolean') previous.enabled = previous.enabled === true || enabled;
    if (row.requiredVisitCount != null && id(row.requiredVisitCount) && Number.isFinite(Number(row.requiredVisitCount))) {
      previous.target = Math.max(previous.target ?? 0, Number(row.requiredVisitCount));
    }
    summaries.set(key, previous);
  }
  return summaries;
}

function summarizeVisits(response) {
  const people = rows(response?.visitStatsEmployees);
  // Only fill in a zero for people listed in the stats endpoint's authorised scope.
  const counts = new Map(people.map(person => [userId(person), 0]).filter(([key]) => key));
  const visits = rows(response?.items).filter(visit => !visit.deleted && !visit.deletedAt);
  for (const visit of uniqueDailyCustomerVisits(expandVisitParticipants(visits, people))) {
    const key = id(visit.visitorUserId || visit.visitorId);
    if (counts.has(key)) counts.set(key, counts.get(key) + 1);
  }
  return counts;
}

export function useEmployeeManagement({ canManage }) {
  const payload = shallowRef(null);
  const territory = shallowRef(null);
  const regionDirectory = shallowRef([]);
  const assignments = shallowRef(new Map());
  const attendance = shallowRef(new Map());
  const visitCounts = shallowRef(new Map());
  const selectedUserId = ref('');
  const loading = ref(false);
  const saving = ref(false);
  const error = ref('');
  const regionError = ref('');
  const saveError = ref('');
  let loadNumber = 0;

  const directory = computed(() => territoryDirectory(regionDirectory.value));
  const people = computed(() => rows(payload.value?.employees).filter(person => userId(person))
    .map(person => ({ ...person, userId: userId(person), name: employeeName(person) })));
  const configured = computed(() => rows(payload.value?.salesOrgSettings).flatMap(region => rows(region.departments)
    .map(department => ({ ...department, regionName: id(region.name) }))));

  const groups = computed(() => {
    const departments = rows(payload.value?.departments);
    const departmentsById = new Map(departments.map(row => [normalizeDepartmentId(row), row]));
    const byId = new Map();
    for (const person of people.value) {
      const memberships = rows(person.departments);
      for (const membership of memberships.length ? memberships : [{}]) {
        const departmentId = normalizeDepartmentId(membership);
        const department = departmentsById.get(departmentId) || membership;
        const name = id(department.name) || '未分配部门';
        const regionName = id(department.regionName || membership.regionName);
        const key = departmentId || JSON.stringify([regionName, name]);
        if (!byId.has(key)) byId.set(key, { ...department, key, id: departmentId, name, regionName, members: [] });
        const group = byId.get(key);
        if (group.members.some(row => row.person.userId === person.userId)) continue;
        const settings = configured.value.filter(row => row.name === name && (!regionName || row.regionName === regionName));
        const grades = new Set(settings.map(row => normalizeSalesGrade(row.memberSalesGrades?.[person.userId])).filter(Boolean));
        group.members.push({ person, membership, grade: grades.size === 1 ? [...grades][0] : '' });
      }
    }
    const result = [...byId.values()];
    for (const group of result) {
      group.members.sort((left, right) => {
        const order = row => Number(row.membership.memberLevelOrder ?? levelOrder[row.membership.memberLevel] ?? 99);
        return order(left) - order(right) || Number(left.membership.memberOrder || 0) - Number(right.membership.memberOrder || 0)
          || left.person.name.localeCompare(right.person.name, 'zh-Hans-CN');
      });
      group.formalCount = formalEmployeeCount(group.members.map(row => row.person));
    }
    return sortDepartmentsByOrder(result, createDepartmentOrderMap(departments.length ? departments : result));
  });

  const selectedPerson = computed(() => people.value.find(person => person.userId === selectedUserId.value) || null);
  const authorizedAssignments = computed(() => new Map(rows(territory.value?.items)
    .map(row => [userId(row), normalizedCodes(row.regionCodes)]).filter(([key]) => key)));
  const editablePeople = computed(() => new Set(rows(territory.value?.employees).map(userId)
    .filter(key => key && authorizedAssignments.value.has(key))));
  const canEditPage = computed(() => canManage() && people.value.some(person => editablePeople.value.has(person.userId)));
  const canEditSelected = computed(() => canManage() && editablePeople.value.has(selectedUserId.value));
  const dirty = computed(() => assignments.value.size > 0);

  const readOnlyAssignments = computed(() => {
    const byPath = new Map(directory.value.rows.map(row => [row.path, row.code]));
    const result = new Map();
    const visible = new Set(people.value.map(person => person.userId));
    for (const department of configured.value) {
      for (const [key, paths] of Object.entries(department.memberTerritorySummaries || {})) {
        if (!visible.has(key)) continue;
        const codes = rows(paths).map(path => byPath.get(id(path).replace(/\s*·\s*全[省市]$/, ''))).filter(Boolean);
        result.set(key, normalizedCodes([...(result.get(key) || emptyCodes), ...codes]));
      }
    }
    return result;
  });

  function codesFor(key) {
    return assignments.value.get(key) || authorizedAssignments.value.get(key) || readOnlyAssignments.value.get(key) || emptyCodes;
  }

  const selectedCodes = computed(() => codesFor(selectedUserId.value));
  const provinceSummaries = computed(() => new Map(people.value.map(person => {
    const codes = codesFor(person.userId);
    return [person.userId, codes.length ? territoryProvinceSummaries(codes, directory.value) : emptyCodes];
  })));

  watch(groups, value => {
    if (!selectedPerson.value) selectedUserId.value = value[0]?.members[0]?.person.userId || '';
  });

  async function load() {
    if (saving.value) return;
    const current = ++loadNumber;
    const month = monthInChina();
    loading.value = true;
    error.value = '';
    regionError.value = '';
    saveError.value = '';
    attendance.value = new Map();
    visitCounts.value = new Map();

    const staffRequest = loadCrmSalespersonInfo();
    const territoryRequest = canManage()
      ? apiGet('/api/crm/sales-territories').then(loaded => ({ territory: loaded, items: rows(loaded.regions) }), async failure => ({
        territory: null,
        items: (await loadRegionDirectory()).items,
        ...(Number(failure?.status) === 403 ? {} : { warning: failure?.message || '区域编辑暂不可用' }),
      }))
      : loadRegionDirectory().then(loaded => ({ territory: null, items: loaded.items }));

    // Optional metrics fill in independently so a slow visit request does not block the roster.
    loadAttendanceGroupSettings(month).then(data => {
      if (current === loadNumber) attendance.value = summarizeAttendance(data);
    }, () => {});
    loadVisitStats(month).then(data => {
      if (current === loadNumber) visitCounts.value = summarizeVisits(data);
    }, () => {});

    await Promise.allSettled([
      staffRequest.then(data => {
        if (current === loadNumber) payload.value = data;
      }, failure => {
        if (current === loadNumber) error.value = failure?.message || '员工名单加载失败';
      }),
      territoryRequest.then(result => {
        if (current !== loadNumber) return;
        territory.value = result.territory;
        regionDirectory.value = result.items;
        regionError.value = result.warning || '';
      }, failure => {
        if (current !== loadNumber) return;
        territory.value = null;
        regionError.value = failure?.message || '区域加载失败';
      }),
    ]);
    if (current === loadNumber) loading.value = false;
  }

  function editCodes(codes) {
    if (!canEditSelected.value || loading.value || saving.value) return;
    const next = new Map(assignments.value);
    const key = selectedUserId.value;
    if (sameCodes(codes, authorizedAssignments.value.get(key))) next.delete(key);
    else next.set(key, normalizedCodes(codes));
    assignments.value = next;
    saveError.value = '';
  }

  function discardEdits() {
    assignments.value = new Map();
    saveError.value = '';
  }

  async function save() {
    if (saving.value || !dirty.value || !territory.value || !canManage()) return false;
    saving.value = true;
    saveError.value = '';
    try {
      const { revision, salesOrgRevision, orgRevision, regionRevision } = territory.value;
      const items = [...assignments.value].map(([userId, regionCodes]) => ({ userId, regionCodes }));
      const updated = await apiPost('/api/crm/sales-territories', { items, revision, salesOrgRevision, orgRevision, regionRevision });
      territory.value = updated;
      // Saving does not reset the column being inspected when the directory stayed the same.
      if (updated.regionRevision !== regionRevision) regionDirectory.value = rows(updated.regions);
      discardEdits();
      return true;
    } catch (failure) {
      saveError.value = failure?.message || '保存失败，修改内容已保留';
      return false;
    } finally {
      saving.value = false;
    }
  }

  watch(canManage, () => {
    if (!dirty.value && !saving.value) load();
  });
  onScopeDispose(() => { loadNumber++; });
  return {
    people, groups, attendance, visitCounts, directory, selectedUserId, selectedPerson, selectedCodes,
    provinceSummaries, canEditPage, canEditSelected, loading, saving, dirty, error, regionError, saveError, load, save, discardEdits, editCodes,
  };
}
