import { countryDirectory, loadCountryDirectory } from './country-directory.js';

// Shared by the phone customer, opportunity and visit detail entry points.
export function customerAddressFields(customer = {}) {
  const overseas = customer.addressScope === 'overseas';
  const text = key => String(customer[key] || '').trim();
  return {
    addressScope: overseas ? 'overseas' : 'domestic',
    countryCode: overseas ? text('countryCode') : '',
    countryName: overseas ? text('countryName') : '',
    province: overseas ? '' : text('province'),
    city: overseas ? '' : text('city'),
    district: overseas ? '' : text('district'),
  };
}

export async function customerCountryError(form) {
  if (form.addressScope !== 'overseas') return '';
  try { await loadCountryDirectory(); } catch {
    return '国家目录尚未就绪，国外地址暂不能保存，请稍后重试';
  }
  if (!countryDirectory.ready || !countryDirectory.items.some(row => row.code === form.countryCode)) {
    return countryDirectory.preview ? '当前为选择效果预览，国外地址保存将在接口发布后启用' : '请选择后台国家目录中的国家';
  }
  return '';
}

export function customerAddressLabel(customer) {
  return customer.addressScope === 'overseas'
    ? ['国外', customer.countryName].filter(Boolean).join(' / ')
    : [customer.province, customer.city, customer.district].filter(Boolean).join(' ') || '-';
}
