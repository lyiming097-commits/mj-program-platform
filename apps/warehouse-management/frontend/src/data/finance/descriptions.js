import { SCREENSHOT_FIELD_MAP } from './screenshotFields.js';

export const HEADER_DESCRIPTION_KEYS = ['sourceDocumentTypeName', 'documentCategory', 'departmentName', 'summary', 'purpose', 'salespersonName', 'acceptorName', 'custodianName', 'issuerName', 'receiverName'];
export const LINE_DESCRIPTION_KEYS = ['projectName', 'auxiliaryAttribute', 'auxiliaryUnit', 'conversionRate', 'auxiliaryQuantity', 'plannedUnitPrice', 'plannedAmount', 'planningMode', 'planningTrackingNo', 'costObjectCode', 'costObjectName', 'productCode', 'productName', 'productSpecification', 'lineNote'];
export function descriptionFields(line = false) {
  return (line ? LINE_DESCRIPTION_KEYS : HEADER_DESCRIPTION_KEYS).map(key => SCREENSHOT_FIELD_MAP.get(key));
}

// Editable fields belong to the document workflow. The full snapshot/payload
// registry remains independent so imports, read-only details and exports keep
// their original field contract.
const EDITABLE_DESCRIPTION_KEYS = {
  'other-inbound': {
    header: ['departmentName', 'salespersonName', 'acceptorName', 'custodianName'],
    line: ['auxiliaryUnit', 'plannedUnitPrice', 'plannedAmount', 'planningMode', 'lineNote'],
  },
  'other-outbound': {
    header: ['purpose', 'departmentName', 'salespersonName', 'issuerName', 'receiverName'],
    line: ['projectName', 'auxiliaryAttribute', 'planningMode', 'lineNote'],
  },
  transfer: {
    header: ['departmentName', 'salespersonName', 'acceptorName', 'custodianName'],
    line: ['auxiliaryAttribute', 'auxiliaryUnit', 'conversionRate', 'auxiliaryQuantity', 'plannedUnitPrice', 'plannedAmount', 'lineNote'],
  },
};

export function editableDescriptionFields(profile, line = false, exclude = []) {
  const keys = EDITABLE_DESCRIPTION_KEYS[profile]?.[line ? 'line' : 'header'] || [];
  return keys.filter(key => !exclude.includes(key)).map(key => SCREENSHOT_FIELD_MAP.get(key));
}

export function descriptionPayload(input, line = false) {
  return Object.fromEntries(descriptionFields(line).filter(field => Object.hasOwn(input, field.key)).map(field => {
    const value = input[field.key];
    return [field.key, field.type === 'decimal' ? value === '' || value == null ? null : String(value) : String(value ?? '')];
  }));
}
