import { apiGet, apiPatch, apiPost } from "../api.js";

const LEDGER_MANAGEMENT_API = "/api/procurement-management/catalogs/ledgers/manage";
const COMPANY_SUBJECTS_API = "/api/procurement-management/catalogs/company-subjects";

async function listAll() {
  const items = [];
  let page = 1;
  let totalPages = 1;
  do {
    const result = await apiGet(LEDGER_MANAGEMENT_API, { page, pageSize: 100 });
    if (!Array.isArray(result?.items)) throw new Error("账套维护接口返回格式不正确。");
    items.push(...result.items);
    totalPages = Number(result.totalPages || 1);
    page += 1;
  } while (page <= totalPages);
  return items;
}

export function createLedgerGateway() {
  return {
    list: listAll,
    create(payload) {
      return apiPost(LEDGER_MANAGEMENT_API, payload);
    },
    update(id, payload) {
      return apiPatch(`${LEDGER_MANAGEMENT_API}/${encodeURIComponent(id)}`, payload);
    },
    subjects(keyword = "") {
      return apiGet(COMPANY_SUBJECTS_API, { q: keyword });
    },
  };
}
