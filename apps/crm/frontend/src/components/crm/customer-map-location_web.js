export function customerMapAddressKey(customer) {
  return [customer.provinceCode || customer.province, customer.cityCode || customer.city,
    customer.districtCode || customer.district, customer.address]
    .map(value => String(value || '').trim()).join('|');
}

export function customerMapLocation(customer) {
  const location = customer.location;
  if (location?.addressKey && location.addressKey !== customerMapAddressKey(customer)) return null;
  if ([location?.lng, location?.lat].some(value => value == null || String(value).trim() === '')) return null;
  const lng = Number(location.lng), lat = Number(location.lat);
  if (!Number.isFinite(lng) || Math.abs(lng) > 180 || !Number.isFinite(lat) || Math.abs(lat) > 90) return null;
  // The former desktop form supplied this default when the customer had no coordinates.
  if (!location.source && lng === 116.4 && lat === 39.9) return null;
  return { ...location, lng, lat };
}

function ringContainsPoint(ring, lng, lat) {
  let inside = false;
  let [previousLng, previousLat] = ring.at(-1);
  for (const [vertexLng, vertexLat] of ring) {
    if ((vertexLat > lat) !== (previousLat > lat)
      && lng < (previousLng - vertexLng) * (lat - vertexLat) / (previousLat - vertexLat) + vertexLng) {
      inside = !inside;
    }
    previousLng = vertexLng;
    previousLat = vertexLat;
  }
  return inside;
}

export function locationInGeometry({ lng, lat }, geometry) {
  const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates;
  return polygons.some(([outer, ...holes]) => outer?.length && ringContainsPoint(outer, lng, lat)
    && !holes.some(hole => hole.length && ringContainsPoint(hole, lng, lat)));
}
