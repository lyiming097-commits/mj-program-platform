export function isExternalPersonId(value) {
  return String(value || "").startsWith("external:");
}

export function businessPersonName(userId, name, fallback = "未指定") {
  const text = String(name || userId || "").trim();
  if (!text) return fallback;
  return isExternalPersonId(userId) && !text.endsWith("（外）") ? `${text}（外）` : text;
}
