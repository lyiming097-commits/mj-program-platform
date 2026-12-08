import { visitCustomerKey } from './visit-counting_web.js';

function text(value) {
  return String(value ?? '').trim();
}

export function normalizeCheckin(value = {}) {
  const source = value && typeof value === 'object' ? value : {};
  const photos = Array.isArray(source.photos)
    ? source.photos.filter(photo => typeof photo === 'string' || (photo && typeof photo === 'object'))
    : [];
  return {
    id: text(source.sourceVisitId || source.visitId || source.id),
    sourceVisitId: text(source.sourceVisitId || source.visitId || source.id),
    customerName: text(source.customerName || source.name),
    place: text(source.place || source.address),
    photos,
    sourceStartTime: text(source.sourceStartTime || source.startTime),
  };
}

export function checkinPhotoUrl(photo, apiBaseUrl = '') {
  // Match the attendance view: signed CRM media URLs can contain an internal
  // host, HTTP scheme or a missing public port. Keep the signature, but resolve
  // CRM media against the configured API origin used by this page.
  const base = typeof apiBaseUrl === 'string' ? apiBaseUrl : '';
  const candidates = typeof photo === 'string' ? [photo]
    : [photo?.url, photo?.localUrl, photo?.previewUrl, photo?.thumbUrl, photo?.downloadUrl, photo?.localPath, photo?.remoteUrl];
  for (const candidate of candidates) {
    const value = text(candidate);
    if (/^(?:data:image\/|blob:)/i.test(value)) return value;
    if (/^https?:\/\//i.test(value)) {
      try {
        const url = new URL(value);
        return base && url.pathname.startsWith('/images/')
          ? new URL(url.pathname + url.search + url.hash, base).toString() : value;
      } catch { continue; }
    }
    const path = value.startsWith('images/') ? `/${value}` : value;
    if (path.startsWith('/') && !path.startsWith('//')) {
      try { return base ? new URL(path, base).toString() : path; }
      catch { continue; }
    }
  }
  return '';
}

export function checkinTime(value) {
  const raw = text(value);
  if (!raw) return '时间未记录';
  // Naive visit timestamps are already Beijing wall time, not browser time.
  if (!/(?:Z|[+-]\d{2}:?\d{2})$/i.test(raw)) return raw.match(/[T ](\d{2}:\d{2})/)?.[1] || '时间未记录';
  const date = new Date(raw);
  return Number.isNaN(date.getTime()) ? '时间未记录'
    : new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(date);
}

// Log entries may omit photos even though the original visit has them. Enrich
// read-only check-ins by source ID without replacing the editable registration.
export function attachCustomerCheckins(customerItems = [], sourceVisitItems = []) {
  const sources = new Map();
  for (const row of sourceVisitItems) {
    if (!row || row.statsOnly || row.deleted || row.deletedAt) continue;
    const normalized = normalizeCheckin(row);
    if (!normalized.sourceVisitId) continue;
    const previous = sources.get(normalized.sourceVisitId)?.normalized;
    sources.set(normalized.sourceVisitId, { row, normalized: { ...normalized,
      photos: normalized.photos.some(checkinPhotoUrl) ? normalized.photos : previous?.photos || [],
    } });
  }
  return customerItems.map(item => {
    if (item.sourceCheckinsMissing) return { ...item, checkins: [] };
    const existing = (Array.isArray(item.checkins) ? item.checkins : []).map(normalizeCheckin);
    const ids = new Set((item.sourceVisitIds || []).map(text).filter(Boolean));
    for (const row of existing) if (row.sourceVisitId) ids.add(row.sourceVisitId);
    const byId = new Map(existing.map(row => [row.sourceVisitId, row]));
    for (const [id, { row, normalized }] of sources) {
      const matches = ids.size ? ids.has(id)
        : text(item.customerId) ? text(row.customerId) === text(item.customerId)
          : text(item.customerName) && text(row.customerName) === text(item.customerName);
      if (!matches) continue;
      const previous = byId.get(id) || {};
      byId.set(id, { ...normalized, ...previous, id, sourceVisitId: id,
        sourceStartTime: normalized.sourceStartTime || previous.sourceStartTime || '',
        place: normalized.place || previous.place || '',
        photos: normalized.photos.some(checkinPhotoUrl) ? normalized.photos : previous.photos || [],
      });
    }
    return { ...item, checkins: [...byId.values()].sort((a, b) => text(a.sourceStartTime).localeCompare(text(b.sourceStartTime))) };
  });
}

// Fallback for already-loaded/older responses; the current API supplies customerItems.
export function customerEntriesFromVisits(items = []) {
  const groups = new Map();
  for (const item of items) {
    if (!item.sourceVisitId) continue;
    const key = JSON.stringify(visitCustomerKey(item));
    if (!groups.has(key)) groups.set(key, { ...JSON.parse(JSON.stringify(item)), sourceVisitId: '', sourceVisitIds: [], relatedDetailIds: [], checkins: [] });
    const group = groups.get(key);
    if (!group.sourceVisitIds.includes(item.sourceVisitId)) {
      group.sourceVisitIds.push(item.sourceVisitId);
      group.checkins.push(item);
    }
    if (item.id) group.relatedDetailIds.push(item.id);
  }
  return [...groups.values()].map(({ checkins, ...group }) => {
    const time = item => Date.parse(item.sourceStartTime || item.startTime || '') || 0;
    checkins.sort((a, b) => time(a) - time(b));
    const selected = checkins[Math.min(1, checkins.length - 1)];
    const people = new Map();
    for (const checkin of checkins) for (const person of checkin.sourceParticipants || []) {
      const key = person.userId || person.name;
      if (key && !people.has(key)) people.set(key, person);
    }
    return { ...group, checkins: checkins.map(normalizeCheckin), place: selected.place || selected.address || '',
      sourceStartTime: selected.sourceStartTime || selected.startTime || '',
      sourceEndTime: selected.sourceEndTime || selected.endTime || '',
      entryDetails: { ...group.entryDetails,
        city: [...new Set([selected.sourceProvince, selected.sourceCity].filter(Boolean))].join(' / '),
        companions: [...people.values()].map(person => person.name || person.userId).join('、'),
      } };
  });
}
