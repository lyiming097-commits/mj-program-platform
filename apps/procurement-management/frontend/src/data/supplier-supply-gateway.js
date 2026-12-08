import { apiDelete, apiFetchRaw, apiGet, apiPatch, apiPost } from '../api.js';
import { API } from './server/common.js';

const base = `${API}/supplier-relations`;
const query = params => Object.fromEntries(Object.entries(params || {}).filter(([, value]) => value !== '' && value != null));
export const supplierSupplyGateway = {
  supplierDeletion: (id, requestOptions) => apiGet(`${base}/suppliers/${id}`, {}, requestOptions).then(result => result.item),
  deleteSupplier: (id, body) => apiDelete(`${base}/suppliers/${id}`, {body}).then(result => result.item),
  supplierOptions: requestOptions => apiGet(`${base}/suppliers`, {}, requestOptions).then(result => result.item),
  createSupplier: body => apiPost(`${base}/suppliers`, body).then(result => result.item),
  changeSupplierCompany: (id, body) => apiPatch(`${base}/suppliers/${id}/company`, body).then(result => result.item),
  suppliers: (params, requestOptions) => apiGet(`${base}/supply-suppliers`, query(params), requestOptions),
  exportMaterials: (params, requestOptions) => apiFetchRaw(`${base}/materials/export`, {}, query(params), requestOptions).then(response => response.blob()),
  filterOptions: (params, materials=false) => apiGet(`${base}/${materials?'materials':'supplies'}/filter-options`, query(params)),
  materials: (params, requestOptions) => apiGet(`${base}/materials`, query(params), requestOptions),
  items: (params, requestOptions) => apiGet(`${base}/supply-items`, query(params), requestOptions),
  list: params => apiGet(`${base}/supplies`, query(params)),
  detail: id => apiGet(`${base}/supplies/${id}`).then(result => result.item),
  create: body => apiPost(`${base}/supplies`, body),
  patch: (id, body) => apiPatch(`${base}/supplies/${id}`, body),
  remove: (id, body) => apiDelete(`${base}/supplies/${id}`, {body}).then(result => result.item),
  resolve: (body, requestOptions) => apiPost(`${base}/supplies/resolve`, body, requestOptions).then(result => result.item),
};
