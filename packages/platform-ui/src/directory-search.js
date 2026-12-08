function list(value) {
  if (Array.isArray(value)) return value;
  return value === undefined || value === null ? [] : [value];
}

function normalizeText(value) {
  return String(value ?? "").normalize("NFKC").trim().toLocaleLowerCase();
}

export function normalizeDirectorySearchKeyword(value) {
  return normalizeText(value);
}

export function normalizeDirectoryPinyin(value) {
  return normalizeText(value).replace(/[^a-z0-9]/g, "");
}

export function matchesDirectorySearchKeyword(rawKeyword, {
  names = [],
  ids = [],
  pinyin = [],
  pinyinInitials = [],
} = {}) {
  const keyword = normalizeDirectorySearchKeyword(rawKeyword);
  if (!keyword) return true;

  const directValues = [...list(names), ...list(ids)];
  if (directValues.some((value) => normalizeText(value).includes(keyword))) return true;

  const compactKeyword = normalizeDirectoryPinyin(keyword);
  if (!compactKeyword) return false;
  return [...list(pinyin), ...list(pinyinInitials)]
    .some((value) => normalizeDirectoryPinyin(value).includes(compactKeyword));
}
