const CORE_FIELDS = [
  "name", "model", "levelTwo", "category", "kingdeeCode", "productDomain", "unit", "productAttribute",
];
const PARAMETER_FIELDS = ["parameter.scheme", "parameter.tender", "parameter.bid"];
const PRICE_FIELDS = [
  "a1Approved", "salespersonAuto", "dealerAuto", "budgetAuto", "marketAuto", "bomPrice", "a0Factor", "a1Factor",
  "salespersonFactor", "dealerFactor", "budgetFactor", "marketFactor", "a0Auto", "a1Auto", "bomLink", "costDescription",
].map(key => `priceInfo.${key}`);
const IMAGE_DOCUMENT_FIELDS = ["documentUrls.brochure", "documentUrls.render"];
const DOCUMENT_FIELDS = [...IMAGE_DOCUMENT_FIELDS, "documentUrls.spec", "documentUrls.video", "introductionVideo"];
const INSTRUCTION_FIELDS = ["documentUrls.productManual", "documentUrls.installManual", "documentUrls.manual"];
const FEE_FIELDS = ["hasDebuggingFee", "debuggingFee", "hasInstallationFee", "installationFee"];
const PARTNER_FIELDS = new Set([
  ...CORE_FIELDS, "imageData", "levelFour", "brand", "configInfo", "optionalProducts", "commodity.summary",
  ...PARAMETER_FIELDS, ...PRICE_FIELDS, ...DOCUMENT_FIELDS, ...FEE_FIELDS,
]);
const DOMAIN_FIELDS = new Map([
  ["partner-equipment", PARTNER_FIELDS],
  ["partner-furniture", PARTNER_FIELDS],
  ["supporting-projects", new Set([...CORE_FIELDS, ...PARAMETER_FIELDS, ...PRICE_FIELDS])],
  ["classroom-cables", new Set([
    ...CORE_FIELDS, "imageData", "lifecycle", "brand", "commodity.summary", ...PARAMETER_FIELDS, ...PRICE_FIELDS,
    "sizeImage", ...IMAGE_DOCUMENT_FIELDS, "developmentVersions.structure", "developmentVersions.circuit",
    "developmentVersions.firmware", "developmentVersions.schematic", "testFiles", "developmentFiles",
  ])],
  ["software", new Set([
    ...CORE_FIELDS, "imageData", "lifecycle", "brand", "status", "optionalProducts", ...PARAMETER_FIELDS, ...PRICE_FIELDS,
    ...DOCUMENT_FIELDS, "developmentVersions.firmware", "testFiles", "developmentFiles", ...INSTRUCTION_FIELDS, ...FEE_FIELDS,
  ])],
]);
const DETAIL_GROUP_FIELDS = new Map([
  ["parameterInfo", PARAMETER_FIELDS],
  ["commodityInfo", ["commodity.summary"]],
  ["productDocuments", DOCUMENT_FIELDS],
  ["productInstructions", INSTRUCTION_FIELDS],
]);

export function productDomainViewFieldAllowed(domainSlug, key) {
  const fields = DOMAIN_FIELDS.get(domainSlug);
  if (fields) return fields.has(key);
  if (domainSlug === "self-equipment" || domainSlug === "self-furniture") return key !== "levelFour";
  return true;
}

export function productDomainDetailFieldAllowed(domainSlug, key) {
  const groupFields = DETAIL_GROUP_FIELDS.get(key);
  return groupFields
    ? groupFields.some(field => productDomainViewFieldAllowed(domainSlug, field))
    : productDomainViewFieldAllowed(domainSlug, key);
}

export function productDomainCommoditySummaryOnly(domainSlug) {
  return DOMAIN_FIELDS.get(domainSlug)?.has("commodity.summary") ?? false;
}
