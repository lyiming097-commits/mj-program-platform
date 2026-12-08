export function productOptionalGroupColumns(products) {
  const rows = Array.isArray(products) ? products : [];
  const maxGroups = Math.max(1, ...rows.map(row => Array.isArray(row?.optionalGroups) ? row.optionalGroups.length : 0));
  return Array.from({ length: maxGroups }, (_, groupIndex) => productOptionalGroupColumn(groupIndex));
}

export function productOptionalGroupColumn(groupIndex) {
  return {
    key: `optionalGroup${groupIndex + 1}`,
    label: `选配${groupIndex + 1}`,
    type: "optionalGroup",
    groupIndex,
    width: 320,
    permissionKeys: ["optionalProducts"],
  };
}

export function productOptionalListGroups(groups) {
  return (Array.isArray(groups) ? groups : []).map((group, index) => {
    const name = String(group?.name || "选配组").trim();
    const mode = group?.selectionType === "single" ? "单选" : "多选";
    const required = group?.required ? "必选" : "可选";
    const items = (Array.isArray(group?.items) ? group.items : []).map(item => {
      const label = String(item?.shortName || item?.name || "选配产品").trim();
      const quantity = String(item?.quantity ?? "1").trim() || "1";
      return { label, quantity };
    });
    const products = items.map(item => (
      `${item.label}${item.quantity !== "1" ? ` ×${item.quantity}` : ""}`
    )).join("、") || "未绑定产品";
    return {
      id: group?.id ?? index,
      name,
      mode,
      required: Boolean(group?.required),
      items,
      productCount: items.length,
      products,
      description: `${name}（${mode}，${required}）：${products}`,
    };
  });
}
