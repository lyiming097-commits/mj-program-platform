import { moneyUnits, unitsText, allocateMoney } from './money.js';
export const paymentCents = moneyUnits;
export const centsText = unitsText;
export const distributePaymentAmount = (amount, rows) => allocateMoney(amount, rows.map(row => row.amount || '0'));
export const paymentTicketColumns = [
  ['index', '行号', 68], ['requestNumber', '付款申请单号', 180], ['contractNumber', '合同号', 180],
  ['taskNumber', '订单单号', 180], ['settlementQuantity', '结算数量', 116], ['amount', '结算实付金额', 152],
  ['baseAmount', '结算实付金额(本位币)', 190], ['discount', '结算折扣金额', 152],
  ['baseDiscount', '结算折扣金额(本位币)', 190], ['currentAccount', '往来科目', 190],
  ['itemCode', '产品代码', 170], ['productName', '产品名称', 210],
];
