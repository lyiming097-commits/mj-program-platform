// Map filters are mandatory and independent of the optional customer-list filters.
export function normalizeMapCategorySelection(categories, level1Id = '', level2Id = '') {
  const parent = categories.find(row => row.id === level1Id) || categories[0];
  const child = parent?.children?.find(row => row.id === level2Id) || parent?.children?.[0];
  return { level1Id: parent?.id || '', level2Id: child?.id || '' };
}

// Count all authorized, region/person/name-filtered rows, never just the current page.
// Parent counts deliberately include customers whose second-level category is missing.
export function countMapCategories(categories, customers) {
  const counts = new Map(categories.map(parent => [parent.id, {
    count: 0,
    children: new Map((parent.children || []).map(child => [child.id, 0])),
  }]));
  for (const customer of customers) {
    const parent = counts.get(customer.categoryLevel1Id);
    if (!parent) continue;
    parent.count += 1;
    if (parent.children.has(customer.categoryLevel2Id)) {
      parent.children.set(customer.categoryLevel2Id, parent.children.get(customer.categoryLevel2Id) + 1);
    }
  }
  return categories.map(parent => ({
    ...parent,
    count: counts.get(parent.id).count,
    children: (parent.children || []).map(child => ({ ...child, count: counts.get(parent.id).children.get(child.id) })),
  }));
}
