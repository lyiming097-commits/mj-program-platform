export const CRM_SALES_GRADES = ['高级业务员', '中级业务员', '初级业务员'];

export const CRM_SALES_GRADE_BADGES = {
  高级业务员: 'border-blue-200 bg-blue-50 text-blue-700',
  中级业务员: 'border-amber-200 bg-amber-50 text-amber-700',
  初级业务员: 'border-emerald-200 bg-emerald-50 text-emerald-700',
};

export function normalizeSalesGrade(value) {
  const grade = String(value || '').trim();
  return CRM_SALES_GRADES.includes(grade) ? grade : '';
}
