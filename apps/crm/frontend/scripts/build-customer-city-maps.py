"""Build desktop boundaries without offshore islands, except island-only cities.

Requires shapely>=2.1 and GEOS>=3.12 in an isolated build environment; not a runtime dependency.
--regions is a snapshot of the platform region API, not a third-party region catalog.
"""
import argparse
import copy
import hashlib
import json
import subprocess
from datetime import date
from pathlib import Path

from shapely import get_coordinates, make_valid, segmentize, voronoi_polygons
from shapely.geometry import GeometryCollection, MultiPoint, MultiPolygon, Polygon, mapping, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

AREA_EPSILON = 1e-9
# Sampling only affects the tiny unassigned strips at the fixed province edge.
GAP_SAMPLE_STEP = 0.002
MUNICIPALITY_CODES = {'110000', '120000', '310000', '500000'}
SOURCE_URL = 'https://geo.datav.aliyun.com/areas_v3/bound/{provinceCode}_full.json'
COASTAL_CODES = {'120000', '130000', '210000', '310000', '320000', '330000', '350000',
                 '370000', '440000', '450000', '460000', '710000', '810000', '820000'}


def decode_ring(text, offset, scale):
    x, y = offset
    result = []
    for index in range(0, len(text), 2):
        dx, dy = ord(text[index]) - 64, ord(text[index + 1]) - 64
        x += (dx >> 1) ^ -(dx & 1)
        y += (dy >> 1) ^ -(dy & 1)
        result.append([x / scale, y / scale])
    return result


def decode_geometry(geometry, scale):
    result = copy.deepcopy(geometry)
    if 'encodeOffsets' not in result:
        return result
    if result['type'] == 'Polygon':
        result['coordinates'] = [decode_ring(ring, offset, scale) for ring, offset in
                                 zip(result['coordinates'], result['encodeOffsets'])]
    else:
        result['coordinates'] = [[decode_ring(ring, offset, scale) for ring, offset in zip(rings, offsets)]
                                 for rings, offsets in zip(result['coordinates'], result['encodeOffsets'])]
    return result


def polygons(geometry):
    if isinstance(geometry, Polygon):
        return [geometry] if not geometry.is_empty else []
    if isinstance(geometry, (MultiPolygon, GeometryCollection)):
        return [polygon for child in geometry.geoms for polygon in polygons(child)]
    return []


def load_city_groups(code, region, source_cache):
    source_path = source_cache / (code + '.json')
    if not source_path.exists():
        temporary = source_path.with_suffix('.download')
        subprocess.run(['curl', '--fail', '--silent', '--show-error', '--retry', '2', '--max-time', '45',
                        SOURCE_URL.format(provinceCode=code), '-o', str(temporary)], check=True)
        json.loads(temporary.read_text())
        temporary.replace(source_path)
    source = json.loads(source_path.read_text())
    city_codes = {str(city['code']): str(city['code']) for city in region['cities']}
    district_cities = {str(district['code']): str(city['code']) for city in region['cities']
                       for district in city.get('districts', [])}
    district_names = {district['name']: str(city['code']) for city in region['cities']
                      for district in city.get('districts', [])}
    groups = {}
    for feature in source['features']:
        source_code = str(feature['properties']['adcode'])
        city_code = city_codes.get(source_code) or district_cities.get(source_code)
        if not city_code and code in {'810000', '820000'}:
            city_code = district_names.get(feature['properties']['name'].replace('路凼', '路氹'))
        if not city_code:
            raise ValueError(f"Unmapped boundary: {code}/{source_code}")
        groups.setdefault(city_code, []).extend(polygons(make_valid(shape(feature['geometry']))))
    return {city_code: unary_union(pieces) for city_code, pieces in groups.items()}


def desktop_mask(source, city_groups):
    result = copy.deepcopy(source)
    province_parts = {}
    for feature in source['features']:
        decoded = decode_geometry(feature['geometry'], source.get('UTF8Scale', 1024))
        coordinates = [decoded['coordinates']] if decoded['type'] == 'Polygon' else decoded['coordinates']
        province_parts[str(feature['properties']['id'])] = [make_valid(Polygon(p[0], p[1:])) for p in coordinates]
    # Fill only holes enclosed by the original primary landmasses to recognize
    # inland enclaves (e.g. Hebei's Sanhe area), without retaining coastal islands.
    primary_land = unary_union([max(parts, key=lambda part: part.area) for parts in province_parts.values()])
    inland_envelope = unary_union([Polygon(part.exterior) for part in polygons(primary_land)])
    removed = 0
    island_cities = []
    for feature in result['features']:
        code = str(feature['properties']['id'])
        geometry = feature['geometry']
        if code not in COASTAL_CODES or geometry['type'] != 'MultiPolygon':
            continue
        parts = province_parts[code]
        largest = max(range(len(parts)), key=lambda i: parts[i].area)
        keep = {largest}
        keep.update(i for i, part in enumerate(parts) if part.area > AREA_EPSILON
                    and part.difference(inland_envelope).area < AREA_EPSILON)
        land_mask = unary_union([parts[i] for i in keep])
        original_mask = unary_union(parts)
        for city_code, city_geometry in city_groups.get(code, {}).items():
            clipped = city_geometry.intersection(original_mask)
            if clipped.area <= AREA_EPSILON or clipped.intersection(land_mask).area > AREA_EPSILON:
                continue
            # The entire city is offshore. Keep its principal island, not every
            # satellite island; original omitted islands are never added back.
            principal = max(polygons(clipped), key=lambda part: part.area)
            index = max(range(len(parts)), key=lambda i: parts[i].intersection(principal).area)
            keep.add(index)
            island_cities.append({'provinceCode': code, 'cityCode': city_code, 'polygonIndex': index})
        keep = sorted(keep)
        removed += len(parts) - len(keep)
        geometry['coordinates'] = [geometry['coordinates'][i] for i in keep]
        if 'encodeOffsets' in geometry:
            geometry['encodeOffsets'] = [geometry['encodeOffsets'][i] for i in keep]
    return result, {'rule': 'mainland-and-principal-island-of-island-only-city',
                    'removedPolygons': removed, 'islandCities': island_cities}


def complete_city_coverage(mask, city_groups):
    """Tile the retained province without changing its outline or existing city interiors.

    Clipping two independently simplified datasets leaves strips inside the old
    province outline. Give each strip to its adjacent city. At a city junction,
    partition only that strip by distance to the adjoining city boundaries.
    """
    cities = {}
    occupied = GeometryCollection()
    overlap_removed = 0.0
    for code, source in sorted(city_groups.items()):
        clipped = unary_union(polygons(make_valid(source).intersection(mask)))
        if clipped.is_empty:
            continue
        overlap_removed += clipped.intersection(occupied).area
        clipped = unary_union(polygons(clipped.difference(occupied)))
        if clipped.is_empty:
            continue
        cities[code] = clipped
        occupied = unary_union([occupied, clipped])
    if not cities:
        raise ValueError('No city boundaries intersect the retained province')

    codes = list(cities)
    shapes = list(cities.values())
    tree = STRtree(shapes)
    additions = {code: [] for code in codes}
    gaps = polygons(mask.difference(occupied))
    for gap in gaps:
        contacts = {}
        for index in sorted(tree.query(gap)):
            contact = gap.boundary.intersection(shapes[index].boundary)
            if contact.length > 1e-10:
                contacts[codes[index]] = contact
        if len(contacts) <= 1:
            code = next(iter(contacts)) if contacts else codes[int(tree.nearest(gap))]
            additions[code].append(gap)
            continue

        # A connected strip can touch several cities; never give the entire strip
        # to one of them. Ordered sites make ownership deterministic at junctions.
        sites = {}
        for code, contact in sorted(contacts.items()):
            for point in get_coordinates(segmentize(contact, GAP_SAMPLE_STEP)):
                sites.setdefault(tuple(point), code)
        cells = voronoi_polygons(MultiPoint(list(sites)), extend_to=gap.envelope, ordered=True)
        for cell, code in zip(cells.geoms, sites.values()):
            piece = cell.intersection(gap)
            additions[code].extend(polygons(piece))

    result = {code: unary_union([geometry, *additions[code]]) for code, geometry in cities.items()}
    combined = unary_union(list(result.values()))
    audit = {'filledGapArea': sum(gap.area for gap in gaps), 'removedOverlapArea': overlap_removed,
             'gapArea': mask.difference(combined).area,
             'outsideArea': combined.difference(mask).area,
             'overlapArea': max(0.0, sum(geometry.area for geometry in result.values()) - combined.area)}
    assert all(geometry.is_valid for geometry in result.values()), 'Invalid completed city geometry'
    assert all(audit[key] < AREA_EPSILON for key in ('gapArea', 'outsideArea', 'overlapArea')), audit
    return result, audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--regions', type=Path, required=True)
    parser.add_argument('--source-cache', type=Path, required=True)
    args = parser.parse_args()
    data = Path(__file__).resolve().parents[1] / 'src/components/crm/data'
    output = data / 'cities'
    output.mkdir(exist_ok=True)
    args.source_cache.mkdir(parents=True, exist_ok=True)
    source_bytes = (data / 'china.json').read_bytes()
    region_text = args.regions.read_text()
    directory = json.loads(region_text[region_text.index('{'):])
    region_by_code = {str(row['code']): row for row in directory['items']}
    source_data = json.loads(source_bytes)
    city_groups = {str(feature['properties']['id']): load_city_groups(
        str(feature['properties']['id']), region_by_code[str(feature['properties']['id'])], args.source_cache)
        for feature in source_data['features']
        if str(feature['properties']['id']) not in MUNICIPALITY_CODES | {'710000'}}
    mask_data, cleanup = desktop_mask(source_data, city_groups)
    mask_bytes = json.dumps(mask_data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    (data / 'china-display_web.json').write_bytes(mask_bytes)
    manifest = {'source': SOURCE_URL, 'retrieved': str(date.today()), 'regionRevision': directory['revision'],
                'sourceMaskSha256': hashlib.sha256(source_bytes).hexdigest(),
                'maskSha256': hashlib.sha256(mask_bytes).hexdigest(), 'clipEngine': 'Shapely/GEOS',
                'islandCleanup': cleanup,
                'coverageRule': 'fixed-province-outline-with-adjacent-city-gap-partition', 'provinces': []}
    print('Island cleanup:', json.dumps(cleanup))
    for province in mask_data['features']:
        code = str(province['properties']['id'])
        region = region_by_code[code]
        outline = decode_geometry(province['geometry'], mask_data.get('UTF8Scale', 1024))
        mask = make_valid(shape(outline))
        features = []
        coverage = None
        if code in MUNICIPALITY_CODES:
            # Normalize old self-intersections without changing the display outline.
            features = [{'type': 'Feature', 'properties': {'code': code, 'wholeProvince': True},
                         'geometry': mapping(unary_union(polygons(mask)))}]
        elif code != '710000':  # The selected source does not publish Taiwan city boundaries.
            completed, coverage = complete_city_coverage(mask, city_groups[code])
            for city_code, geometry in completed.items():
                features.append({'type': 'Feature', 'properties': {'code': city_code}, 'geometry': mapping(geometry)})
        covered = {feature['properties']['code'] for feature in features}
        missing = [] if code in covered else [{'code': city['code'], 'name': city['name']}
                                              for city in region['cities'] if str(city['code']) not in covered]
        result = {'type': 'FeatureCollection', 'features': features, 'outline': outline}
        (output / (code + '.json')).write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')))
        manifest['provinces'].append({'code': code, 'features': len(features), 'missing': missing,
                                      **({'coverage': coverage} if coverage else {})})
        print(code, len(features), 'missing:', len(missing), 'coverage:', coverage)
    manifest['provinces'].sort(key=lambda row: row['code'])
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    main()
