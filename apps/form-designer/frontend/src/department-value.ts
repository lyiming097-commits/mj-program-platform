import type { DepartmentValue } from './types'

export function isDepartmentValue(value: unknown): value is DepartmentValue {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false
  const row = value as Record<string, unknown>
  return typeof row.deptId === 'string' && Boolean(row.deptId.trim())
    && typeof row.name === 'string' && Boolean(row.name.trim())
    && (row.departmentPathText === undefined || typeof row.departmentPathText === 'string')
}

// Historical free text remains text; never guess an ID from a department name.
export function departmentLabel(value: unknown): string {
  return isDepartmentValue(value) ? value.name : typeof value === 'string' ? value : ''
}

export function departmentDisplay(value: unknown): string {
  return isDepartmentValue(value) ? value.departmentPathText || value.name : departmentLabel(value)
}
