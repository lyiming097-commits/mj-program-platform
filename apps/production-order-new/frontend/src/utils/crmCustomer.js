/**
 * Normalize the different customer shapes returned by CRM proxy endpoints,
 * project snapshots, and persisted production-order snapshots.
 */
export function crmCustomerId(value) {
  return String(
    value?.customerId
      || value?.id
      || value?.customer?.customerId
      || value?.customer?.id
      || "",
  ).trim();
}

export function crmCustomerName(value) {
  return String(
    value?.name
      || value?.fullName
      || value?.shortName
      || value?.customerName
      || value?.customer?.name
      || value?.customer?.fullName
      || value?.customer?.shortName
      || "",
  ).trim();
}

export function normalizeCrmCustomer(value) {
  if (!value || typeof value !== "object") return null;
  const nested = value.customer && typeof value.customer === "object" ? value.customer : {};
  const id = crmCustomerId(value) || crmCustomerId(nested);
  if (!id) return null;
  return {
    ...nested,
    ...value,
    id,
    customerId: id,
    name: crmCustomerName(value) || crmCustomerName(nested) || id,
  };
}

export function buildCrmCustomerSnapshot(value) {
  const normalized = normalizeCrmCustomer(value);
  if (!normalized) return {};
  const id = crmCustomerId(normalized);
  const snapshot = { source: "crm", id, customerId: id };
  for (const key of [
    "name", "shortName", "fullName", "taxNumber", "bankName", "bankAccount",
    "businessAddress", "businessPhone", "industry", "categoryLevel1",
    "categoryLevel2", "province", "city", "address", "contact", "phone",
    "level", "remark", "owner", "ownerUserId", "department", "departmentId",
  ]) {
    const field = String(normalized[key] ?? "").trim();
    if (field) snapshot[key] = field.slice(0, 512);
  }
  snapshot.snapshotAt = new Date().toISOString();
  return snapshot;
}

export function crmCustomerFromRecord(record) {
  if (!record || typeof record !== "object") return null;
  return normalizeCrmCustomer(
    record.crmCustomerSnapshot
      || record.crmCustomer
      || record.extra?.crmCustomer
      || record.contract?.crmCustomerSnapshot
      || record.internalData?.crmCustomerSnapshot
      || (record.crmCustomerId ? { id: record.crmCustomerId, customerId: record.crmCustomerId, name: record.customerName || record.customer } : null),
  );
}
