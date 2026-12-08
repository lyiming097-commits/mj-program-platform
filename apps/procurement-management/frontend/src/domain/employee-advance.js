import { moneyUnits, moneyText } from './money.js';
export const advanceFileLimits = Object.freeze({ count: 10, totalBytes: 48 * 1024 ** 2 });
export const advanceFileAccept = '.pdf,.png,.jpg,.jpeg,.webp';

function cents(value) { try { return moneyUnits(value); } catch { return null; } }
export function advanceAmount(value) { try { return moneyText(value); } catch { return ''; } }

export function validateAdvance(form, source, files, today, maxFileBytes = advanceFileLimits.totalBytes) {
  const errors = {};
  if (!form.employeeUserId) errors.employeeUserId = '请选择垫付人';
  if (!/^\d{4}-\d{2}-\d{2}$/.test(form.paidDate) || Number.isNaN(Date.parse(form.paidDate)) || new Date(form.paidDate).toISOString().slice(0,10) !== form.paidDate || form.paidDate > today) errors.paidDate = '请选择不晚于今天的有效垫付日期';
  const amount = cents(form.amount), available = cents(source?.available);
  if (amount == null || amount <= 0n) errors.amount = '请输入大于零、最多六位小数的垫付金额';
  else if (available == null || amount > available) errors.amount = '垫付金额不能超过当前可登记余额';
  if (form.bankAccount.length > 255) errors.bankAccount = '报销收款账户不能超过 255 个字符';
  if (form.bankName.length > 255) errors.bankName = '开户行不能超过 255 个字符';
  if (form.note.length > 4000) errors.note = '垫付说明不能超过 4000 个字符';
  if (!files.length || files.length > advanceFileLimits.count) errors.files = '请选择 1 至 10 个支付凭证文件';
  else if (files.some(file => !/\.(pdf|png|jpe?g|webp)$/i.test(file.name))) errors.files = '支付凭证支持 PDF、PNG、JPG、JPEG、WebP';
  else if (files.some(file => file.size <= 0 || file.size > Math.min(maxFileBytes, advanceFileLimits.totalBytes))) errors.files = '支付凭证为空或超过单文件大小限制';
  else if (files.reduce((size, file) => size + file.size, 0) > advanceFileLimits.totalBytes) errors.files = '支付凭证合计不得超过 48MiB';
  return errors;
}
