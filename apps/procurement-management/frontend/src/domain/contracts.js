import { multiplyMoney, moneyUnits, MONEY_FACTOR } from './money.js';
import { today } from "./constants.js";
import { OUTSOURCING_GROUPS } from './outsourcing-contract.js';
import { TEMPLATE_CONTRACT_DEFAULTS } from './contract-prefill.js';

export const CONTRACT_GROUPS = [
  ["合同基本信息", [["number","合同编号",true],["date","签订日期",true,"date"],["buyerCompany","需方单位",true],["supplier","供方单位",true],["address","交货地址",true],["contact","需方联系人",true]]],
  ["采购物料明细", [["code","物料编码",true],["name","货品名称",true],["model","规格型号"],["unit","单位",true],["quantity","采购数量",true,"number"],["price","含税单价",true,"number"],["due","计划到货日期",true,"date"],["itemRemark","物料备注"]]],
  ["备注约定", [["remark1","价格与运费",false,"textarea"],["remark2","数量与产品要求",false,"textarea"],["remark3","保密约定",false,"textarea"]]],
  ["质量、结算与运输", [["quality","质量要求"],["settlement","结算方式及期限",true],["transport","运输方式及费用承担",true],["packaging","包装方式",false,"textarea"],["acceptance","验收标准",false,"textarea"]]],
  ["需方签章资料", [["buyerBank","开户银行"],["buyerAccount","账号"],["buyerTax","税号"],["buyerAgent","经办人"],["buyerApproval","批准"]]],
  ["供方签章资料", [["supplierBank","开户银行"],["supplierAccount","账号"],["supplierTax","税号"],["supplierFax","传真"],["supplierPhone","联系电话"],["supplierAgent","经办人"]]],
  ["合同抬头信息", [["companyAddress","公司地址"],["companyPhone","公司电话"],["companyFax","公司传真"]]],
];
export const contractGroups = purchase => purchase?.contractKind==='outsourcing'?OUTSOURCING_GROUPS:CONTRACT_GROUPS;
export function contractDefaults(value = {}) {
  return { ...TEMPLATE_CONTRACT_DEFAULTS, date: today(), buyerCompany: '', address: '', contact: '',
    approver: '', buyer: '', category: '物料', allocations: [], ...value };
}
// The only rounding boundary is the persisted six-place line amount.
export function contractAmount(quantity, price) {
  try { return multiplyMoney(quantity, price); } catch { return '0.000000'; }
}
export function uppercaseMoney(value) {
  let units;
  try { units = moneyUnits(value); } catch { return ''; }
  const digits = '零壹贰叁肆伍陆柒捌玖', small = ['','拾','佰','仟'], large = ['','万','亿','万亿','亿亿'];
  let remaining = units / MONEY_FACTOR;
  const groups = [];
  do { groups.push(Number(remaining % 10000n)); remaining /= 10000n; } while (remaining);
  let text = '', gap = false;
  for (let g = groups.length - 1; g >= 0; g--) {
    const n = groups[g]; if (!n) { gap = !!text; continue; }
    if (text && (gap || n < 1000)) text += '零';
    let chunk = '', zero = false;
    for (let i = 3; i >= 0; i--) { const d = Math.floor(n / 10 ** i) % 10; if (d) { if (zero) chunk += '零'; chunk += digits[d] + small[i]; zero = false; } else if (chunk) zero = true; }
    text += chunk + large[g]; gap = false;
  }
  text = (text || '零') + '元';
  const fraction = String(units % MONEY_FACTOR).padStart(6, '0'), names = ['角','分','厘','毫','丝','忽'];
  if (!Number(fraction)) return text + '整';
  let zero = false;
  for (let i = 0; i < 6; i++) { const d = Number(fraction[i]); if (d) { if (zero) text += '零'; text += digits[d] + names[i]; zero = false; } else zero = true; }
  return text;
}
export function contractSignature(purchase) {
  const fields=contractGroups(purchase).flatMap(([,fields]) => fields.filter(([, , ,type])=>type!=='computed').map(([key]) => [key, String(purchase[key] ?? "").trim()]));
  if(purchase.server)fields.push(['buyer',purchase.buyer],['approver',purchase.approver]);
  if(purchase.contractLines)fields.push(['lines',purchase.contractLines.map(line=>line.id===purchase.server?.lineId?{...line,code:purchase.code,name:purchase.name,model:purchase.model,unit:purchase.unit,quantity:purchase.quantity,price:purchase.price,due:purchase.due,itemRemark:purchase.itemRemark}:line)]);
  return JSON.stringify(fields);
}
export const isContractCurrent = (p) => !!p?.generated && p.generated.signature === contractSignature(p);
export const abnormalQuantity = (p) => Math.min(Number(p.received)||0, Math.max(0,Number(p.abnormalQty)||0));
export const returnAvailable = (p) => p?.server ? p.server.lines.find(line=>line.id===p.id)?.returnAvailable||'0' : Math.max(0, abnormalQuantity(p) - (p.returns||[]).filter((r)=>r.status!=="cancelled").reduce((sum,r)=>sum+Number(r.quantity),0));

export function purchaseFulfillment(purchase) {
  const active=(purchase.returns||[]).filter(r=>r.status!=='cancelled');
  const refunded=active.filter(r=>r.status==='completed'&&['退货退款','退款'].includes(r.resolution?.method)).reduce((sum,r)=>sum+Number(r.quantity),0);
  const unresolved=Math.max(0,abnormalQuantity(purchase)-refunded);
  const pending=Number(purchase.pendingInspection||0);
  const stored=Number(purchase.stored??Math.max(0,purchase.received-(purchase.abnormalQty||0)-pending));
  const remaining=Math.max(0,purchase.quantity-purchase.received);
  return {refunded,unresolved,stored,remaining,done:remaining===0&&pending===0&&unresolved===0&&stored+refunded>=purchase.quantity&&!active.some(r=>r.status!=='completed')};
}
