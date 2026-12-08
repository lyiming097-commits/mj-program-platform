import { apiGet, apiPost } from '../api.js';
import { API } from './server/common.js';

export const materialPurchasersGateway = {
  preview: data => apiPost(`${API}/settings/material-purchasers/preview`, data),
  items: params => apiGet(`${API}/catalogs/items?${new URLSearchParams(params)}`),
};
