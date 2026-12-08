import { apiFetchRaw, apiGet, apiPatch, apiPost, apiPut } from "../api.js";
import { API } from "./server/common.js";

const operationId = () => crypto.randomUUID();
const query = (params = {}) => Object.fromEntries(Object.entries(params).filter(([, value]) => value !== undefined && value !== null && value !== ""));

export function createSupplierRelationsGateway() {
  return {
    operationId,
    overview: (supplierId, params, requestOptions) => apiGet(`${API}/supplier-relations/${supplierId}/overview`, query(params), requestOptions),
    orders: (supplierId, params, requestOptions) => apiGet(`${API}/supplier-relations/${supplierId}/orders`, query(params), requestOptions),
    records: (supplierId, params, requestOptions) => apiGet(`${API}/supplier-relations/${supplierId}/records`, query(params), requestOptions),
    settlementDefault: (supplierId, params) => apiGet(`${API}/supplier-relations/${supplierId}/settlement-default`, query(params)),
    agreements: (params, requestOptions) => apiGet(`${API}/supplier-relations/agreements`, query(params), requestOptions),
    saveSettlementDefault: (supplierId, body) => apiPut(`${API}/supplier-relations/${supplierId}/settlement-default`, { ...body, operationId: body.operationId || operationId() }),
    createAgreement: (body) => apiPost(`${API}/supplier-relations/agreements`, { ...body, operationId: body.operationId || operationId() }),
    patchAgreement: (id, body) => apiPatch(`${API}/supplier-relations/agreements/${id}`, { ...body, operationId: body.operationId || operationId() }),
    requestAgreement: (id, body) => apiPost(`${API}/supplier-relations/agreements/${id}/request`, { ...body, operationId: body.operationId || operationId() }),
    closeAgreement: (id, body) => apiPost(`${API}/supplier-relations/agreements/${id}/close`, { ...body, operationId: body.operationId || operationId() }),
    exportSupplier: (id, params) => apiFetchRaw(`${API}/supplier-relations/${id}/export`, {}, query(params)).then(response=>response.blob()),
  };
}
