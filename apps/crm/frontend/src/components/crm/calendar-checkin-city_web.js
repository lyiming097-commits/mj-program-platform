const text = value => typeof value === 'string' ? value.trim() : '';

export function firstOnDutyCheckin(items = []) {
  const seconds = item => {
    const match = text(item?.time).match(/^(\d{2}):(\d{2})(?::(\d{2}))?$/);
    if (!match) return null;
    const [, hours, minutes, seconds = '0'] = match;
    return Number(hours) < 24 && Number(minutes) < 60 && Number(seconds) < 60
      ? Number(hours) * 3600 + Number(minutes) * 60 + Number(seconds) : null;
  };
  return items.filter(item => item?.checkType === 'OnDuty' && seconds(item) !== null)
    .sort((a, b) => seconds(a) - seconds(b) || String(a.id || '').localeCompare(String(b.id || '')))[0] || null;
}

export function attendanceCheckinCity(record, provinces = []) {
  if (!record) return '';
  const address = text(record.outsideAddress);
  const locationCity = text(record.city || record.location?.city);
  const mentionedProvinces = provinces.filter(province => address.includes(province.name));
  const candidates = (mentionedProvinces.length ? mentionedProvinces : provinces).flatMap(province => province.cities || []);
  const exact = candidates.filter(city => locationCity && [city.name, city.code].includes(locationCity));
  const matches = exact.length ? exact : candidates.filter(city => address.includes(city.name));
  const names = [...new Set(matches.map(city => city.name))];
  return names.length === 1 ? names[0] : '';
}
