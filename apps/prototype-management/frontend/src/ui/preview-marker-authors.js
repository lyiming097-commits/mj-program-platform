// Presentation only: author identity comes from the already authorized proposal.
// Stable across ordering, reloads and filters; never persist it into preview_anchor.
export function proposalMarkerAuthor(row = {}) {
  const id = row.createdBy ?? row.created_by_id ?? row.creatorId ?? row.creator_id;
  const key = id ? `person:${id}` : 'unknown';
  return { key, name: row.creatorName || row.creator_name || '未知提议人', color: markerAuthorColor(key) };
}

export function markerAuthorColor(key) {
  if (!key || key === 'unknown') return '#cbd5e1';
  let hash = 2166136261;
  for (const char of key) hash = Math.imul(hash ^ char.codePointAt(0), 16777619) >>> 0;
  // Keep the existing author hue and use a bright fill with dark badge numbers.
  const hue = (hash % 3600) / 300, saturation = .88, lightness = .74;
  const amplitude = saturation * Math.min(lightness, 1 - lightness);
  return '#' + [0, 8, 4].map(offset => {
    const k = (offset + hue) % 12;
    const channel = lightness - amplitude * Math.max(-1, Math.min(k - 3, 9 - k, 1));
    return Math.round(channel * 255).toString(16).padStart(2, '0');
  }).join('');
}

export const validMarkerColor = value => /^#[\da-f]{6}$/i.test(value || '') ? value : undefined;
