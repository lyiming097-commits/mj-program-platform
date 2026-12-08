import { today } from './constants.js';

// Only wording and fields already present in 下单合同模板.pdf. Never sample parties.
export const TEMPLATE_CONTRACT_DEFAULTS = Object.freeze({
  remark1: '1. 此单价含税13%含运费。',
  remark2: '2. 请严格按照订单数量发货。产品必须符合ROHS并与送样一致。',
  remark3: '3. 未经需方书面同意，供方不得向第三方告知双方的合作关系，如有违反，甲方将追溯部分或全部直接和间接的损失。',
  quality: '详见技术文件或附件', settlement: '电子承兑', transport: '卖方承担',
  packaging: '需方有要求按照需方要求。需方没有特殊要求，则以整洁、统一、标识清楚、不损坏',
  acceptance: '按需方技术文件和要求验收。验收地：需方仓库。',
});

export function canPrefillContract(draft) {
  return !draft?.generated && !draft?.server?.contracts?.length
    && !draft?.server?.generatedContractId && !draft?.server?.orderedContractId
    && draft?.server?.contractSource !== 'supplier_upload';
}

// Use the document's ledger, never the top bar's viewing scope (including all).
export function localContractPrefill(draft, state) {
  const order = draft.server || {}, data = state.server || {};
  const ledger = data.ledgers?.find(row => row.id === (order.ledgerId || draft.ledgerId));
  const profile = data.profiles?.find(row => row.id === draft.supplier);
  const supplier = data.suppliers?.find(row => row.id === profile?.supplierId) || {};
  const cooperation = profile?.settlementSnapshot || {};
  const names = new Map((data.people?.employees || []).map(row => [row.userId, row.name || '']));
  return { ...TEMPLATE_CONTRACT_DEFAULTS, date: today(), buyerCompany: ledger?.name || draft.buyerCompany || '',
    contact: names.get(draft.buyer) || '', buyerAgent: names.get(draft.buyer) || '',
    buyerApproval: names.get(draft.approver) || '',
    supplierAgent: supplier.contactName || '', supplierPhone: supplier.contactPhone || '',
    supplierTax: supplier.taxNumber || '', supplierBank: cooperation.bankName || '',
    supplierAccount: cooperation.bankAccount || '', supplierFax: cooperation.fax || '',
    ...(cooperation.deliveryTerms ? { transport: cooperation.deliveryTerms } : {}),
    ...(cooperation.settlementTerms ? { settlement: cooperation.settlementTerms } : {}),
  };
}

/** Explicit saved blanks are intentional too; asynchronous reads must not replace edits. */
export function contractPrefillPatch(draft, values, headerMap, { baseline, touched = new Set() } = {}) {
  if (!canPrefillContract(draft)) return {};
  const header = draft.server?.header || {}, patch = {};
  for (const [key, value] of Object.entries(values || {})) {
    if (!(key in headerMap) || typeof value !== 'string' || !value || touched.has(key)) continue;
    if (Object.hasOwn(header, headerMap[key])) continue;
    if (baseline && draft[key] !== baseline[key]) continue;
    patch[key] = value;
  }
  return patch;
}
