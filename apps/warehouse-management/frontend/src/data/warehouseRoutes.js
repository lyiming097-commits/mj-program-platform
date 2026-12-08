const ROOT = "/warehouse-management/";
export const PAGE_PATHS = Object.freeze({
  overview: ROOT, inbound: `${ROOT}inbound/`, outbound: `${ROOT}outbound/`,
  inventory: `${ROOT}inventory/`, operations: `${ROOT}operations/`,
  settings: `${ROOT}settings/`, permissions: `${ROOT}settings/permissions/`,
});
export function warehouseRoute(value, origin = "http://localhost") {
  const url = new URL(value, origin);
  const pathname = url.pathname.replace(/\/+$/, "");
  if (pathname === `${ROOT}movements`) {
    url.pathname = PAGE_PATHS.inbound;
  } else if (pathname === `${ROOT}settings/permissions`) {
    url.pathname = PAGE_PATHS.settings;
    url.searchParams.set("group", "permissions");
    url.searchParams.set("tab", "permissions");
  }
  const page = Object.keys(PAGE_PATHS).find(key => PAGE_PATHS[key].replace(/\/+$/, "") === url.pathname.replace(/\/+$/, "")) || "overview";
  return {page, path: `${url.pathname}${url.search}${url.hash}`};
}
