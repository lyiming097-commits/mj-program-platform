import { validateProjectInfo } from '../orders/order-project-info.js';
import { contractAmountError } from './crm-contract-amount.js';
import { deliveryTimeText } from '../orders/order-delivery-info.js';
import { hasSectionText, paymentTermText } from '../orders/order-fulfillment-info.js';

const contractBusinessInfoFields = [['fullName', '全称']];

const contractProductFields = [
  ['productName', '产品名称'],
  ['specModel', '规格型号'],
  ['unit', '单位'],
  ['quantity', '数量'],
  ['salePrice', '含税单价'],
  ['taxRate', '税率'],
];

function hasContractRequiredValue(value) {
  return value !== null && value !== undefined && String(value).trim() !== '';
}

function validateContractRequiredDraft(
  record = {},
  {
    requireAttachments = true,
    requireAssignedPeople = false,
    requireContractNumber = true,
    requireContractType = true,
    requireOpportunityWhenBound = false,
  } = {},
) {
  const missing = [];
  const details = record?.contractDetails && typeof record.contractDetails === 'object'
    ? record.contractDetails
    : {};

  const add = (key, label) => {
    if (!missing.some(item => item.key === key)) missing.push({ key, label });
  };
  const requireValue = (value, key, label) => {
    if (!hasContractRequiredValue(value)) add(key, label);
  };

  if (requireOpportunityWhenBound) {
    if (typeof record.bindOpportunity !== 'boolean') add('bindOpportunity', '是否绑定商机');
    if (record.bindOpportunity === true) requireValue(record.opportunityId, 'opportunityId', '绑定商机');
  }
  if (contractAmountError(details)) add('contractAmount', '合同金额');
  requireValue(record.name ?? record.projectName, 'name', '项目名称');
  if (requireAssignedPeople) {
    requireValue(record.ownerUserId, 'ownerUserId', '业务员');
    requireValue(record.businessUserId, 'businessUserId', '商务');
  }

  requireValue(details.buyerName ?? record.buyerName, 'buyerName', '签订单位');

  const buyerType = String(details.buyerType || '').trim();
  requireValue(buyerType, 'buyerName', '签订单位来源');
  if (['终端用户', '经销商'].includes(buyerType)) {
    requireValue(details.buyerSourceId, 'buyerName', '签订单位来源客户');
  }

  const buyerBusinessInfo = details.buyerBusinessInfo && typeof details.buyerBusinessInfo === 'object'
    ? details.buyerBusinessInfo
    : {};
  contractBusinessInfoFields.forEach(([fieldKey, fieldLabel]) => {
    requireValue(buyerBusinessInfo[fieldKey], `buyerBusinessInfo.${fieldKey}`, `签订单位工商信息${fieldLabel}`);
  });

  requireValue(record.sellerName || record.signingCompany, 'sellerName', '我方公司');
  const sellerBusinessInfo = details.sellerBusinessInfo && typeof details.sellerBusinessInfo === 'object'
    ? details.sellerBusinessInfo
    : {};
  contractBusinessInfoFields.forEach(([fieldKey, fieldLabel]) => {
    requireValue(sellerBusinessInfo[fieldKey], `sellerBusinessInfo.${fieldKey}`, `我方公司工商信息${fieldLabel}`);
  });

  const delivery = details.delivery && typeof details.delivery === 'object' ? details.delivery : {};
  if (hasSectionText(details, 'section4')) {
    requireValue(details.sectionOverrides.section4, 'sectionOverrides.section4', '交货与验收约定');
  } else {
    requireValue(deliveryTimeText(delivery), 'delivery.leadTimeText', '发货日期');
    requireValue(delivery.address, 'delivery.address', '收货地址和收货人信息');
  }

  const productLines = Array.isArray(details.productLines) ? details.productLines : [];
  if (!productLines.length) add('productLines', '合同产品');
  productLines.forEach((line, index) => {
    if (!line || typeof line !== 'object') {
      add(`productLines.${index}`, `第${index + 1}条合同产品`);
      return;
    }
    contractProductFields.forEach(([fieldKey, fieldLabel]) => {
      requireValue(line[fieldKey], `productLines.${index}.${fieldKey}`, `第${index + 1}条${fieldLabel}`);
    });
  });

  if (hasSectionText(details, 'section2')) {
    requireValue(details.sectionOverrides.section2, 'sectionOverrides.section2', '质量与质保约定');
  }

  const payment = details.payment && typeof details.payment === 'object' ? details.payment : {};
  if (hasSectionText(details, 'section3')) {
    requireValue(details.sectionOverrides.section3, 'sectionOverrides.section3', '付款约定');
  } else {
    requireValue(paymentTermText(payment), 'payment.manualTerm', '付款约定');
  }

  if (requireContractNumber) {
    requireValue(details.contractNo ?? record.contractNo, 'contractNo', '合同编号');
  }
  if (requireContractType) requireValue(record.contractType, 'contractType', '合同种类');
  if (requireAttachments && (!Array.isArray(details.attachments) || !details.attachments.length)) {
    add('attachments', '双方盖章版合同附件');
  }

  if (details.projectInfo) validateProjectInfo(details.projectInfo).forEach(item => add(item.key, item.label));

  return {
    missing,
    keys: new Set(missing.map(item => item.key)),
    labels: missing.map(item => item.label),
  };
}

export function validateContractExecutionDraft(record = {}) {
  return validateContractRequiredDraft(record, { requireAttachments: true });
}

export function validateContractLockDraft(record = {}) {
  return validateContractRequiredDraft(record, {
    requireAttachments: false,
    requireAssignedPeople: true,
    requireContractNumber: true,
    requireOpportunityWhenBound: true,
  });
}

export function validateContractSaveDraft(record = {}) {
  return validateContractLockDraft(record);
}

export function validateOrderSaveDraft(record = {}) {
  return validateContractRequiredDraft(record, {
    requireAttachments: false,
    requireAssignedPeople: true,
    requireContractNumber: false,
    requireContractType: false,
    requireOpportunityWhenBound: true,
  });
}

export function validateContractInfoDraft(record = {}) {
  const missing = [];
  if (!String(record.contractDetails?.contractNo ?? record.contractNo ?? '').trim()) missing.push({ key: 'contractNo', label: '合同编号' });
  if (!String(record.contractType || '').trim()) missing.push({ key: 'contractType', label: '合同种类' });
  return { missing, keys: new Set(missing.map(item => item.key)), labels: missing.map(item => item.label) };
}
