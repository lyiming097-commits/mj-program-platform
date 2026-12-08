const contractBusinessInfoFields = [
  ['name', '客户名称'],
  ['taxNumber', '税号'],
  ['bankName', '开户行'],
  ['bankAccount', '账号'],
];

const contractProductFields = [
  ['productName', '产品名称'],
  ['specModel', '规格型号'],
  ['unit', '单位'],
  ['quantity', '数量'],
  ['salePrice', '含税单价'],
  ['taxRate', '税率'],
  ['brandModel', '品牌型号'],
  ['remark', '备注'],
];

const contractClauseFields = [
  ['quality', '质量与技术标准'],
  ['invoice', '发票开具'],
  ['custodySignoff', '保管权交接与签收'],
  ['ownershipTransfer', '货物物权交接'],
  ['breach', '违约责任'],
  ['forceMajeure', '不可抗力声明'],
  ['dispute', '纠纷解决方式'],
  ['other', '其他约定'],
];

function hasContractRequiredValue(value) {
  return value !== null && value !== undefined && String(value).trim() !== '';
}

function validateContractRequiredDraft(record = {}, { requireAttachments = true, requireAssignedPeople = false } = {}) {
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

  requireValue(record.name ?? record.projectName, 'name', '项目名称');
  requireValue(details.contractNo ?? record.contractNo, 'contractNo', '合同编号');
  requireValue(record.contractType, 'contractType', '合同种类');
  requireValue(details.buyerName ?? record.buyerName, 'buyerName', '甲方（买方）');
  requireValue(record.sellerName || record.signingCompany, 'sellerName', '乙方（卖方）');
  requireValue(record.contractSigningDate || record.signingDate, 'contractSigningDate', '签订日期');
  requireValue(details.warrantyStatus, 'warrantyStatus', '质保情况');
  if (details.warrantyStatus === '有') {
    requireValue(details.warrantyYears, 'warrantyYears', '质保年限');
  }
  requireValue(details.amountUppercase, 'contractAmountUppercaseReview', '总金额（大写）');
  requireValue(record.ourAmount ?? record.contractAmount, 'ourAmount', '合同金额');
  if (details.amountUppercaseReviewed !== true) {
    add('contractAmountUppercaseReview', '总金额（大写）审核');
  }
  if (requireAttachments && (!Array.isArray(details.attachments) || !details.attachments.length)) {
    add('attachments', '双方盖章版合同附件');
  }
  if (requireAssignedPeople) {
    requireValue(record.ownerUserId, 'ownerUserId', '业务员');
    requireValue(record.businessUserId, 'businessUserId', '商务');
  }

  const buyerType = String(details.buyerType || '').trim();
  requireValue(buyerType, 'buyerName', '甲方来源');
  if (['终端用户', '经销商'].includes(buyerType)) {
    requireValue(details.buyerSourceId, 'buyerName', '甲方来源客户');
  }

  for (const [partyKey, partyLabel] of [
    ['buyerBusinessInfo', '甲方工商信息'],
    ['sellerBusinessInfo', '乙方工商信息'],
  ]) {
    const info = details[partyKey] && typeof details[partyKey] === 'object' ? details[partyKey] : {};
    contractBusinessInfoFields.forEach(([fieldKey, fieldLabel]) => {
      requireValue(info[fieldKey], `${partyKey}.${fieldKey}`, `${partyLabel}${fieldLabel}`);
    });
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

  const payment = details.payment && typeof details.payment === 'object' ? details.payment : {};
  if (String(payment.mode || 'standard').trim() === 'manual') {
    requireValue(payment.manualTerm, 'payment.manualTerm', '付款条款');
  } else {
    requireValue(payment.advancePercent, 'payment.advancePercent', '预付款比例');
  }

  const delivery = details.delivery && typeof details.delivery === 'object' ? details.delivery : {};
  requireValue(delivery.standardLeadDays, 'delivery.standardLeadDays', '交货时间');
  requireValue(delivery.address, 'delivery.address', '交货地点');

  const clauses = details.clauses && typeof details.clauses === 'object' ? details.clauses : {};
  contractClauseFields.forEach(([key, label]) => {
    requireValue(clauses[key], `clauses.${key}`, label);
  });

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
  });
}

export function workbenchContractProblems(record, direct = false) {
  const details = record.contractDetails || {};
  const lines = Array.isArray(details.productLines) ? details.productLines : [];
  const fees = Array.isArray(record.auxiliaryExpenses) ? record.auxiliaryExpenses : [];
  const payment = details.payment || {};
  const delivery = details.delivery || {};
  const standard = ['标准合同', '标准微调合同', '标准合同（改）'].includes(record.contractType);
  const present = hasContractRequiredValue;
  const issues = { type: [], basic: [], products: [], fees: [], payment: [], delivery: [], clauses: [], review: [] };
  if (standard && !present(record.sellerName || record.signingCompany)) issues.type.push('签约单位');
  if (!present(record.contractSigningDate)) issues.basic.push('签订日期');
  if (!present(details.buyerName || record.customerName)) issues.basic.push('客户名称');
  if (!present(record.dealerCustomerName)) issues.basic.push('经销商');
  if (!lines.length) issues.products.push('产品明细');
  for (const [index, line] of lines.entries()) {
    if (!present(line.productName) || !present(line.unit) || !present(line.salePrice) || Number(line.salePrice) < 0
      || !(Number(line.quantity) > 0) || !present(line.taxRate) || Number(line.taxRate) < 0 || Number(line.taxRate) > 100
      || !Number.isSafeInteger(Math.round(Number(line.salePrice) * Number(line.quantity) * 100))) {
      issues.products.push(`第 ${index + 1} 个产品的名称、单位、价格、数量或税率`);
    }
  }
  for (const fee of fees) {
    if (!present(fee.payer) || (['我方承担', '供方承担'].includes(fee.payer) && !present(fee.budget))) issues.fees.push(fee.name);
  }
  if (payment.mode === 'manual' ? !present(payment.manualTerm)
    : !present(payment.advancePercent) || Number(payment.advancePercent) < 0 || Number(payment.advancePercent) > 100) {
    issues.payment.push('付款约定');
  }
  if (!present(delivery.date || delivery.leadTimeText)) issues.delivery.push('交货时间');
  if (!present(delivery.address)) issues.delivery.push('收货地址');
  if (!standard && !details.attachments?.length && !record.contractAttachment?.length) issues.review.push('签订合同附件');
  if (direct) {
    if (!record.customerId) issues.basic.push('终端用户');
    if (!record.orderType) issues.basic.push('业务属性');
    if (!delivery.date) issues.delivery.push('明确的交付日期');
    const total = lines.reduce((sum, line) => sum + Math.round(Number(line.salePrice) * Number(line.quantity) * 100), 0);
    if (!(total > 0 && Number.isSafeInteger(total))) issues.products.push('大于零的合同合计');
  }
  return issues;
}

export function workbenchContractRiskIssues(record, withPricing, direct = false) {
  const issues = Object.values(workbenchContractProblems(record, direct)).flat();
  if (!withPricing) return issues;
  const lines = record.contractDetails?.productLines || [];
  for (const [index, line] of lines.entries()) {
    if (!hasContractRequiredValue(line.factoryPrice)) issues.push(`产品第 ${index + 1} 行缺少 A1 参考价，请内部核对`);
    else if (hasContractRequiredValue(line.salePrice) && Number(line.salePrice) < Number(line.factoryPrice)) {
      issues.push(`产品第 ${index + 1} 行含税价低于 A1 参考价，请核对价格依据`);
    }
  }
  return issues;
}

export function contractValidationTab(key) {
  const normalizedKey = String(key || '').trim();
  if (
    normalizedKey === 'contractNo'
    || normalizedKey === 'contractType'
    || normalizedKey === 'attachments'
    || normalizedKey.startsWith('clauses.')
  ) return 'signing';
  return 'basic';
}
