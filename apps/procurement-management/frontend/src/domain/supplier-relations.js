import { formatMoney } from './money.js';
export const money = value => value == null ? '待同步' : `¥${formatMoney(value)}`;
export const purchaseStatus = value => ({draft:'草稿',submitted:'待审批',pending_review:'待审批',approved:'已审批',ordered:'已下单',running:'执行中',partially_received:'部分到货',received:'已到货',completed:'已完成',closed:'已关闭',cancelled:'已取消',returned:'已退回',rejected:'审批退回',merged:'已合单'})[value] || value || '未记录';
export const agreementStatus = value => ({eligible:'已达标待跟进',requested:'已申请待兑现',partial:'部分已兑现',completed:'已兑现',closed:'已关闭',future:'未开始',expired:'已到期未达标',tracking:'累计中'})[value] || '累计中';
export const agreementType = value => ({rebate:'返利',discount:'折扣',gift:'赠品',other:'其他'})[value] || value;
export function datePreset(preset, now = new Date()) {
  const today = new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Shanghai'}).format(now);
  if (preset === 'all') return ['', ''];
  if (preset === 'month') return [`${today.slice(0, 7)}-01`, today];
  const first = new Date(`${today}T12:00:00+08:00`);
  first.setUTCDate(first.getUTCDate() - 89);
  return [new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Shanghai'}).format(first), today];
}
export function downloadBlob(blob, name) {
  const url = URL.createObjectURL(blob), link = document.createElement('a');
  link.href = url; link.download = name; document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
