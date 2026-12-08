const USER_PREFERENCE_PATH = "/api/warehouse-management/user-preferences";

export function normalizePreferredCompanyId(value) {
  const normalized = String(value ?? "").trim();
  return normalized && normalized !== "all" ? normalized : "all";
}

export function resolvePreferredCompanyScope(preferredCompanyId, companies = []) {
  const candidate = normalizePreferredCompanyId(preferredCompanyId);
  if (candidate === "all") return "all";
  return companies.some((company) => String(company.id) === candidate)
    ? candidate
    : "all";
}

export async function resolveStartupCompanyScope({
  hasExplicitCompanyScope,
  explicitCompanyId,
  readPreference,
  listCompanies,
}) {
  if (hasExplicitCompanyScope) return normalizePreferredCompanyId(explicitCompanyId);
  const preference = await readPreference();
  if (!preference?.preferredCompanyId) return "all";
  const companies = await listCompanies();
  return resolvePreferredCompanyScope(preference.preferredCompanyId, companies?.items || []);
}

export async function readWarehouseCompanyPreference(apiGet) {
  return apiGet(USER_PREFERENCE_PATH);
}

export async function saveWarehouseCompanyPreference(apiPut, companyId) {
  const preferredCompanyId = normalizePreferredCompanyId(companyId);
  return apiPut(USER_PREFERENCE_PATH, {
    preferredCompanyId: preferredCompanyId === "all" ? null : preferredCompanyId,
  });
}
