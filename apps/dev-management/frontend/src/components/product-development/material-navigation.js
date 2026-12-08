export const MATERIAL_TABS = [
  { id: "development", label: "开发资料" },
  { id: "production", label: "生产资料" },
  { id: "bom", label: "BOM管理" },
];

export function materialTabFromSearch(search) {
  const tab = new URLSearchParams(search).get("materialTab");
  return MATERIAL_TABS.some(({ id }) => id === tab) ? tab : "production";
}

export function materialTabUrl(href, tab) {
  const url = new URL(href);
  if (tab === "development" || tab === "bom") url.searchParams.set("materialTab", tab);
  else url.searchParams.delete("materialTab");
  return url;
}
