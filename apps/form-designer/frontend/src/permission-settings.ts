import type { SupervisorDirectory } from './types'

export type PermissionRule = { permission: string; scopeType: string; targetId: string; targetName: string; sortOrder?: number }
export type PermissionDepartment = SupervisorDirectory['departments'][number]
export type PermissionEmployee = SupervisorDirectory['employees'][number]

export function flattenPermissionDepartments(nodes: PermissionDepartment[], ancestors: string[] = []): Array<PermissionDepartment & { ancestors: string[] }> {
  return nodes.flatMap(node => [{ ...node, ancestors }, ...flattenPermissionDepartments(node.children || [], [...ancestors, node.id])])
}

export function permissionSources(employee: PermissionEmployee, rules: PermissionRule[], departments: ReturnType<typeof flattenPermissionDepartments>) {
  return rules.filter(rule => rule.permission === 'admin' && (
    rule.scopeType === 'employee' && rule.targetId === employee.userId
    || rule.scopeType === 'department' && employee.departments.some(dept => String(dept.deptId) === rule.targetId)
    || rule.scopeType === 'departmentSub' && employee.departments.some(dept => {
      const row = departments.find(item => item.id === String(dept.deptId))
      return row?.id === rule.targetId || row?.ancestors.includes(rule.targetId)
    })
  ))
}
