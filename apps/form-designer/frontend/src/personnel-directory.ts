import type { AuthUser, SupervisorDirectory } from './types'

export type PersonOption = Pick<AuthUser, 'username' | 'displayName' | 'department' | 'departments'> & {
  pinyin?: string | string[]
  pinyinInitials?: string | string[]
  searchIds?: string[]
  note?: string
  nameOnly?: boolean
}

export function supervisorPeople(employees: SupervisorDirectory['employees']): PersonOption[] {
  return employees.map(person => ({
    username: person.userId, displayName: person.name,
    pinyin: person.pinyin, pinyinInitials: person.pinyinInitials,
    department: person.departments.map(dept => dept.name || dept.deptId).join('、'),
    departments: person.departments.map(dept => ({ ...dept, deptId: String(dept.deptId), name: dept.name || String(dept.deptId) })),
  }))
}

// These older record APIs expose an applicant display name, not an identity ID.
// Keep their name-based contract and group duplicate names rather than guessing an account.
export function peopleForRecordNames(names: string[], users: AuthUser[]): PersonOption[] {
  return [...new Set(names.filter(Boolean))].map(name => {
    const matches = users.filter(user => user.displayName === name || user.username === name)
    const departments = [...new Map(matches.flatMap(user => user.departments || []).map(dept => [dept.deptId, dept])).values()]
    return {
      username: name, displayName: name, departments, nameOnly: true,
      department: departments.map(dept => dept.name).join('、'),
      pinyin: matches.map(user => user.pinyin || ''), pinyinInitials: matches.map(user => user.pinyinInitials || ''),
      searchIds: matches.map(user => user.username),
      note: matches.length > 1 ? '同名记录按姓名筛选' : matches.length ? undefined : '历史记录人员',
    }
  })
}
