import { TEMPLATE_CONTRACT_DEFAULTS } from './contract-prefill.js';
/** The same standard contract fields, with outsourcing purchasing facts. */
export const OUTSOURCING_GROUPS = [
 ['委外合同基本信息', [['number','委外合同编号',true],['date','签订日期',true,'date'],['buyerCompany','需方单位',true],['supplier','供方 / 加工单位',true],['address','交货地点',true],['contact','需方联系人',true]]],
 ['加工货品明细', [['code','物料编码',true],['name','加工货品',true],['model','规格型号'],['unit','单位',true],['quantity','委外数量（来自建议生产数量）',true,'number'],['price','加工单价（含13%增值税）',true,'number'],['amount','加工金额（元）',false,'computed'],['due','交货日期',true,'date'],['uppercase','总金额（大写）',false,'computed']]],
 ['加工要求与结算', [['remark1','备注一',false,'textarea'],['remark2','备注二 / 收货人',false,'textarea'],['quality','质量要求',true,'textarea'],['settlement','结算方式及期限',true],['transport','运输方式及费用承担',true],['packaging','包装方式',false,'textarea'],['acceptance','验收标准及地点',false,'textarea']]],
 ['合同抬头信息', [['companyAddress','公司地址'],['companyPhone','公司电话'],['companyFax','公司传真'],['companyEmail','公司邮箱']]],
 ['需方签章资料', [['buyerAddress','单位地址'],['buyerBank','开户银行'],['buyerAccount','账号'],['buyerTax','税号'],['buyerAgent','经办人'],['buyerApproval','批准']]],
 ['供方签章资料', [['supplierAddress','单位地址'],['supplierBank','开户银行'],['supplierAccount','账号'],['supplierTax','税号'],['supplierFax','传真'],['supplierPhone','电话'],['supplierAgent','经办人']]],
];
export function outsourcingDefaults(base) {
 return {companyPhone:'',companyFax:'',companyEmail:'',supplierAddress:'', ...TEMPLATE_CONTRACT_DEFAULTS,
  ...base,contractKind:'outsourcing',companyAddress:base.companyAddress ?? base.address,buyerAddress:base.buyerAddress ?? base.address};
}
