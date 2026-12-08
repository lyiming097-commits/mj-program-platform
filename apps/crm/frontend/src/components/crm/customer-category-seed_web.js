export function isUnchangedCustomerCategory(draft, original) {
  if (!original?.categoryLevel1?.trim() || !original?.categoryLevel2?.trim()) return false;
  return ['categoryLevel1Id', 'categoryLevel2Id', 'categoryLevel1', 'categoryLevel2'].every(
    key => String(draft?.[key] || '').trim() === String(original?.[key] || '').trim(),
  );
}

export function isUnclassifiedCustomerCategory(category) {
  return category?.isSystem === true || String(category?.name || '').trim() === '未分类';
}

export function customerCategoryEditOptions(parent, original, creating) {
  return (parent?.children || []).filter(child => !isUnclassifiedCustomerCategory(child) || (
    !creating && original?.categoryLevel1Id === parent.id && original?.categoryLevel2Id === child.id
  )).map(child => ({ value: child.id, label: child.name }));
}

export const CRM_CUSTOMER_CATEGORY_SEED = [
  {
    id: 'cat-school',
    name: '学校',
    code: 'school',
    remark: '各类学校及教育机构',
    children: [
      { id: 'cat-school-undergraduate', name: '本科院校', code: 'undergraduate', remark: '本科院校' },
      { id: 'cat-school-vocational-college', name: '高职', description: '高等职业院校 / 大专', code: 'vocational_college' },
      { id: 'cat-school-open-university', name: '开放大学', description: '原电大', code: 'open_university' },
      { id: 'cat-school-senior-university', name: '老年大学', code: 'senior_university', remark: '老年大学' },
      { id: 'cat-school-party-school', name: '党校', description: '行政学院', code: 'party_school' },
      { id: 'cat-school-technician-college', name: '技师学院', code: 'technician_college', remark: '技师学院' },
      { id: 'cat-school-technical-school', name: '技工学校', description: '技校', code: 'technical_school' },
      { id: 'cat-school-secondary-vocational', name: '中职学校', description: '中专、职业中专、职高', code: 'secondary_vocational' },
      { id: 'cat-school-special-education', name: '特殊教育学校', description: '盲校、聋校、培智学校', code: 'special_education' },
      { id: 'cat-school-specialized', name: '专门学校', description: '原工读学校', code: 'specialized_school' },
      { id: 'cat-school-youth-palace', name: '少年宫', description: '青少年活动中心', code: 'youth_palace' },
      { id: 'cat-school-senior-high', name: '普通高中', description: '普高', code: 'senior_high' },
      { id: 'cat-school-junior-high', name: '初级中学', description: '初中', code: 'junior_high' },
      { id: 'cat-school-primary', name: '小学', code: 'primary_school', remark: '小学' },
      { id: 'cat-school-preschool', name: '幼儿园', description: '学前教育', code: 'preschool' },
    ],
  },
  {
    id: 'cat-dealer',
    name: '经销商',
    code: 'dealer',
    remark: '经销商分类',
    children: [
      { id: 'cat-dealer-core', name: '核心经销商', code: 'core_dealer', remark: '核心经销商' },
      { id: 'cat-dealer-important', name: '重要经销商', code: 'important_dealer', remark: '重要经销商' },
      { id: 'cat-dealer-ordinary', name: '普通经销商', code: 'ordinary_dealer', remark: '普通经销商' },
    ],
  },
  {
    id: 'cat-management-department',
    name: '管理部门',
    code: 'management_department',
    remark: '教育、人社及相关管理部门',
    children: [
      { id: 'cat-management-ministry', name: '教育部', code: 'ministry', remark: '教育部' },
      { id: 'cat-management-province', name: '教育厅', code: 'province_department', remark: '教育厅' },
      { id: 'cat-terminal-bureau', name: '教育局', code: 'education_bureau', remark: '教育局' },
      { id: 'cat-management-equipment-center', name: '装备中心', code: 'equipment_center', remark: '装备中心' },
      { id: 'cat-management-street', name: '街道', code: 'street', remark: '街道' },
      { id: 'cat-management-human-resources', name: '人社部门', code: 'human_resources', remark: '人社部门' },
      { id: 'cat-management-party-school', name: '党校管理部门', code: 'party_school_department', remark: '党校管理部门' },
      { id: 'cat-management-youth-palace', name: '少年宫管理部门', code: 'youth_palace_department', remark: '少年宫管理部门' },
      { id: 'cat-management-senior-university', name: '老年大学管理部门', code: 'senior_university_department', remark: '老年大学管理部门' },
    ],
  },
  {
    id: 'cat-terminal',
    name: '大客户',
    code: 'terminal',
    remark: '运营商及重点合作企业',
    children: [
      { id: 'cat-terminal-school', name: '运营商', code: 'operator', remark: '运营商' },
      { id: 'cat-terminal-state-owned', name: '大国企', code: 'large_state_owned', remark: '大国企' },
      { id: 'cat-terminal-strategic-partner', name: '战略合作企业', code: 'strategic_partner', remark: '战略合作企业' },
      { id: 'cat-terminal-custom-partner', name: '定制合作企业', code: 'custom_partner', remark: '定制合作企业' },
      { id: 'cat-terminal-foreign-trade', name: '外贸客户', code: 'foreign_trade', remark: '外贸客户' },
    ],
  },
  {
    id: 'cat-channel',
    name: '友商',
    code: 'channel',
    remark: '强用户或弱用户友商',
    children: [
      { id: 'cat-channel-dealer', name: '强用户友商', code: 'strong_user_competitor', remark: '强用户友商' },
      { id: 'cat-channel-integrator', name: '弱用户友商', code: 'weak_user_competitor', remark: '弱用户友商' },
    ],
  },
].map(parent => ({
  ...parent,
  children: [...parent.children, { id: `${parent.id}-unclassified`, name: '未分类', isSystem: true, selectableForNew: false }],
}));
