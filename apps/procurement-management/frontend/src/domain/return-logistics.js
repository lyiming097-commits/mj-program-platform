import { moneyUnits, moneyInputText } from './money.js';
import { requireValue, validDate } from './command-helpers.js';
import { today } from './constants.js';

export const RETURN_METHODS = ['退货退款', '退货补发', '换货', '维修', '折价接收'];
export const RETURN_TRANSPORT_MODES = ['物流寄回', '供应商上门取货', '自行送回'];
export const FREIGHT_PAYERS = ['待确认', '供应商承担', '我方承担'];
export const returnMethod = value => ({'退款':'退货退款','补发':'退货补发'})[value] || value;

export function returnLogisticsDraft(request = {}) {
  const saved = request.logistics || {};
  return {
    transportMode: saved.transportMode || (RETURN_TRANSPORT_MODES.includes(request.transportMode) ? request.transportMode : '物流寄回'),
    carrier: saved.carrier || request.carrier || '',
    tracking: saved.trackingNumber || request.tracking || '',
    shippedAt: (saved.shippedAt || request.shippedAt || '').slice(0,10),
    receiver: saved.receiver || '', phone: saved.phone || '', returnAddress: saved.returnAddress || '',
    freight: moneyInputText(saved.freight), freightPayer: saved.freightPayer || '待确认', logisticsNote: saved.logisticsNote || '',
  };
}

export function validateReturnLogistics(payload, request) {
  const previous = returnLogisticsDraft(request);
  const values = Object.fromEntries(Object.keys(previous).map(key => [key, String(payload[key] ?? previous[key]).trim()]));
  // Once the goods have left, an edit cannot remove the shipping confirmation.
  values.shippedAt ||= previous.shippedAt;
  requireValue(RETURN_TRANSPORT_MODES.includes(values.transportMode), '请选择有效的退货方式。', 'transportMode');
  requireValue(FREIGHT_PAYERS.includes(values.freightPayer), '请选择运费承担方。', 'freightPayer');
  requireValue(!values.shippedAt || validDate(values.shippedAt) && values.shippedAt <= today(), '寄出 / 交接日期无效，不能晚于今天。', 'shippedAt');
  requireValue(!values.tracking || values.carrier, '填写物流单号时，请同时填写物流公司。', 'carrier');
  if (values.shippedAt) {
    for (const [key,label] of [['receiver','收货人'],['phone','联系电话'],['returnAddress','退货收货地址']]) {
      requireValue(values[key], `登记寄出 / 交接时，请填写${label}。`, key);
    }
    requireValue(values.transportMode !== '物流寄回' || values.carrier, '登记寄出时，请填写物流公司。', 'carrier');
    requireValue(values.transportMode !== '物流寄回' || values.tracking, '登记寄出时，请填写物流单号。', 'tracking');
  }
  if (values.freight) {
    let valid = true; try { moneyUnits(values.freight); } catch { valid = false; }
    requireValue(valid, '运费须为非负金额，最多保留六位小数。', 'freight');
  }
  for (const [key,max] of [['carrier',100],['tracking',100],['receiver',80],['phone',40],['returnAddress',500],['logisticsNote',1000]]) {
    requireValue(values[key].length <= max, '物流信息过长，请精简后重试。', key);
  }
  return {...values, trackingNumber: values.tracking};
}
