#!/usr/bin/env python3
"""Build public-dollars/data/{medicare,grants}.json for all of Arizona.

    python3 tools/build_public_dollars.py [--cache /tmp/pd-build] [--refresh]

Raw downloads stay in the cache directory (never commit them). --refresh
downloads them again. Needs requests, numpy, shapely 2, pyproj.

Records already in the committed data files keep their coordinates, building
match, hand-written note and aerial image while the listed address is unchanged.
"""
import argparse, collections, csv, datetime, io, json, math, os, re, time, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy
import requests
import shapely
from pyproj import Transformer
from shapely.geometry import Point, shape

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'public-dollars' / 'data'
AERIALS = ROOT / 'public-dollars' / 'img' / 'aerials'
CMS = 'https://data.cms.gov/data-api/v1/dataset/%s/data'
SUPPLIER_SET = 'a2d56d3f-3531-4315-9d87-e29986516b41'   # DMEPOS by Supplier, data year 2024
SERVICE_SET = '1746a83e-bb65-4300-8e02-21edbab77c6b'    # DMEPOS by Supplier and Service, data year 2024
FOOTPRINTS = 'https://minedbuildings.z5.web.core.windows.net/legacy/usbuildings-v2/Arizona.geojson.zip'
AWARD_FILTER = {'award_type_codes': ['02', '03', '04', '05'],
                'time_period': [{'start_date': '2023-10-01', 'end_date': '2025-09-30'}]}
COUNTIES = {'001': 'Apache', '003': 'Cochise', '005': 'Coconino', '007': 'Gila', '009': 'Graham',
            '011': 'Greenlee', '012': 'La Paz', '013': 'Maricopa', '015': 'Mohave', '017': 'Navajo',
            '019': 'Pima', '021': 'Pinal', '023': 'Santa Cruz', '025': 'Yavapai', '027': 'Yuma'}
PHYSICAL = 'Physical DME/supply/orthotic/clinic'
RETAIL = 'Retail pharmacy / immunizer'
OFFICE = 'Physician / practitioner office'
FOCUS = ['All Other Suppliers', 'Clinic or Group Practice', 'Home Infusion Therapy Services',
         'Individual Certified Orthotist', 'Individual Certified Prosthetist',
         'Individual Certified Prosthetist-Orthotist', 'Medical Supply Company with Orthotist',
         'Medical Supply Company with Orthotist-Prosthetist', 'Medical Supply Company with Prosthetist',
         'Medical Supply Company with Respiratory Therapist', 'Medical supply company with pedorthic personnel',
         'Other Medical Supply Company']
RETAIL_SPECIALTIES = ['Pharmacy', 'Mass Immunizer Roster Biller', 'Centralized Flu']
CHAINS = [('CVS', r'\bcvs\b'), ('Walgreens', r'\bwalgreen'), ('Safeway', r'\bsafeway\b'),
          ("Smith's", r"\bsmith'?s food"), ('Walmart', r'\bwal-?mart\b'), ('Albertsons', r'\balbertsons\b'),
          ('Orthopedic Specialists of North America', r'orthopedic specialists of north america'),
          ('Banner', r'\bbanner\b')]
PRECISE = {'PointAddress', 'Subaddress', 'StreetAddress', 'POI'}
S = requests.Session()


def cached(path, make, refresh):
    if refresh or not path.exists():
        path.write_text(json.dumps(make()))
    return json.loads(path.read_text())


def retry(fn, tries=6):
    for i in range(tries):
        try:
            return fn()
        except (requests.RequestException, ValueError):
            if i == tries - 1:
                raise
            time.sleep(3 * i + 2)


def get_json(url, **params):
    def go():
        r = S.get(url, params=params, timeout=120)
        r.raise_for_status()
        return r.json()
    return retry(go)


def cms_rows(dataset):
    rows = []
    while True:
        page = get_json(CMS % dataset, **{'filter[Suplr_Prvdr_State_Abrvtn]': 'AZ', 'size': 5000, 'offset': len(rows)})
        rows += page
        if len(page) < 5000:
            return rows


def nppes(numbers):
    def one(n):
        return n, (get_json('https://npiregistry.cms.hhs.gov/api/', version='2.1', number=n).get('results') or [None])[0]
    with ThreadPoolExecutor(6) as ex:
        return dict(ex.map(one, numbers))


def census_counties(suppliers):
    buf = io.StringIO()
    w = csv.writer(buf)
    for x in suppliers:
        w.writerow([x['Suplr_NPI'], x['Suplr_Prvdr_St1'], x['Suplr_Prvdr_City'], 'AZ', x['Suplr_Prvdr_Zip5']])

    def go():
        r = S.post('https://geocoding.geo.census.gov/geocoder/geographies/addressbatch',
                   data={'benchmark': 'Public_AR_Current', 'vintage': 'Current_Current'},
                   files={'addressFile': ('a.csv', buf.getvalue())}, timeout=900)
        r.raise_for_status()
        return r.text
    rows = csv.reader(io.StringIO(retry(go)))
    return {r[0]: r[9] for r in rows if len(r) > 9 and r[8] == '04'}


def county_at(cache, lat, lon):
    key = '%.6f,%.6f' % (lat, lon)
    if key not in cache:
        j = get_json('https://geocoding.geo.census.gov/geocoder/geographies/coordinates', x=lon, y=lat,
                     benchmark='Public_AR_Current', vintage='Current_Current', format='json', layers='Counties')
        c = j['result']['geographies'].get('Counties') or []
        cache[key] = c[0]['COUNTY'] if c and c[0]['STATE'] == '04' else None
    return cache[key]


def arcgis(line):
    j = get_json('https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates',
                 SingleLine=line, f='json', maxLocations=1, outFields='Addr_type,Match_addr,RegionAbbr',
                 countryCode='USA')
    c = (j.get('candidates') or [None])[0]
    if not c or c['score'] < 80 or c['attributes'].get('RegionAbbr') != 'AZ':
        return {'lat': None, 'lon': None, 'geocode_type': None, 'geocode_score': None, 'geocode_matched': None}
    score = c['score']
    return {'lat': round(c['location']['y'], 6), 'lon': round(c['location']['x'], 6),
            'geocode_type': c['attributes']['Addr_type'],
            'geocode_score': int(score) if score == int(score) else score,
            'geocode_matched': c['attributes']['Match_addr']}


def awards(county=None, types=None):
    loc = {'country': 'USA', 'state': 'AZ'}
    if county:
        loc['county'] = county
    filters = dict(AWARD_FILTER, recipient_locations=[loc])
    if types:
        filters['award_type_codes'] = types
    out, page = [], 1
    while True:
        def go():
            r = S.post('https://api.usaspending.gov/api/v2/search/spending_by_award/', timeout=180, json={
                'filters': filters, 'limit': 100, 'page': page, 'sort': 'Award Amount', 'order': 'desc',
                'fields': ['Award ID', 'Recipient Name', 'Recipient UEI', 'Award Amount', 'Awarding Agency',
                           'Award Type', 'Description', 'Recipient Location']})
            r.raise_for_status()
            return r.json()
        j = retry(go)
        out += j['results']
        if not j['page_metadata']['hasNext']:
            return out
        page += 1
        if page > 99 and not county:
            raise SystemExit('statewide award query exceeds the 10,000-row API limit')


def all_awards():
    res = {c: awards(county='%03d' % int(c)) for c in COUNTIES if c != '012'}
    res['012'] = awards(county='012')
    for t in AWARD_FILTER['award_type_codes']:
        res['state_' + t] = awards(types=[t])
    return res


def norm_name(n):
    return ' '.join(re.sub(r'[^a-z0-9 ]', ' ', n.lower()).split())


def norm_street(a):
    s = a.upper().replace('P.O.', 'PO')
    s = re.sub(r'\s+[A-Z ]*,?\s+(AZ|ARIZONA)[ ,]+\d{5}(-\d{4})?\s*$', '', s)
    s = ' '.join(re.sub(r'[.,]', ' ', s).split())
    s = re.sub(r'\s+(ADMINISTRATION BUILDING|\d+(ST|ND|RD|TH) FLO*R|FL \d+)\b.*$', '', s)
    s = re.sub(r'\s+(STE|SUITE|UNIT|BLDG|BUILDING|FL|FLOOR|RM|ROOM|APT|MD|MS|MAIL STOP|MAIL DROP|BIN|#)\b.*$|\s*#.*$|\s+\d+(ST|ND|RD|TH) (FL|FLOOR)\b.*$', '', s)
    words = {'NORTH': 'N', 'SOUTH': 'S', 'EAST': 'E', 'WEST': 'W', 'STREET': 'ST', 'AVENUE': 'AVE', 'ROAD': 'RD',
             'BOULEVARD': 'BLVD', 'DRIVE': 'DR', 'PARKWAY': 'PKWY', 'LANE': 'LN', 'PLACE': 'PL', 'COURT': 'CT',
             'HIGHWAY': 'HWY', 'CIRCLE': 'CIR',
             'FIRST': '1ST', 'SECOND': '2ND', 'THIRD': '3RD', 'FOURTH': '4TH', 'FIFTH': '5TH', 'SEVENTH': '7TH'}
    return ' '.join(words.get(w, w) for w in s.split())


def award_key(uei, street):
    # A street listed with and without its suffix ("1700 W WASHINGTON" / "... ST") is one address.
    return (uei, re.sub(r' (ST|AVE|RD|BLVD|DR)$', '', norm_street(street)))


def usps(a):
    return ' '.join(re.sub(r'[.,]', ' ', a.upper()).split())


def num(v):
    return float(v) if v not in (None, '') else None


def count(v):
    n = num(v)
    return None if n is None else int(n)


def div(a, b):
    return round(a / b, 2) if a is not None and b else None


def previous(name, old_name):
    for p in (DATA / name, DATA / old_name):
        if p.exists():
            return json.loads(p.read_text())
    return {'suppliers': [], 'outliers': []}


# ---------------------------------------------------------------- building footprints

def match_buildings(cache, points, refresh):
    """points: {key: (lat, lon)}. Returns {key: building fields}."""
    archive = cache / 'az.zip'
    if refresh or not archive.exists():
        archive.write_bytes(S.get(FOOTPRINTS, timeout=900).content)
    utm = Transformer.from_crs(4326, 26912, always_xy=True).transform
    project = lambda g: shapely.transform(g, lambda c: numpy.column_stack(utm(c[:, 0], c[:, 1])))
    cell = 0.01
    grid = collections.defaultdict(list)
    for k, (lat, lon) in points.items():
        grid[(math.floor(lon / cell), math.floor(lat / cell))].append((k, lon, lat))
    pads = 0.00008
    best = {}
    pair = re.compile(r'\[(-?[\d.]+),\s*(-?[\d.]+)\]')
    i = -1
    with zipfile.ZipFile(archive) as z, z.open(z.namelist()[0]) as fh:
        for raw in io.TextIOWrapper(fh, 'utf-8'):
            if '"coordinates"' not in raw:
                continue
            i += 1
            xy = pair.findall(raw)
            xs = [float(a) for a, _ in xy]
            ys = [float(b) for _, b in xy]
            x0, x1, y0, y1 = min(xs) - pads, max(xs) + pads, min(ys) - pads, max(ys) + pads
            near = []
            for gx in range(math.floor(x0 / cell), math.floor(x1 / cell) + 1):
                for gy in range(math.floor(y0 / cell), math.floor(y1 / cell) + 1):
                    near += [p for p in grid.get((gx, gy), ()) if x0 <= p[1] <= x1 and y0 <= p[2] <= y1]
            if not near:
                continue
            line = raw.strip().rstrip(',')
            geom = project(shape(json.loads(line[line.index('{'):])['geometry']))
            for k, lon, lat in near:
                p = Point(utm(lon, lat))
                d = 0.0 if geom.contains(p) else geom.distance(p)
                if d <= 5 and (k not in best or d < best[k][0]):
                    best[k] = (d, i, geom.area * 10.76391041671, geom.contains(p))
    out = {}
    for k in points:
        if k in best:
            d, idx, sqft, inside = best[k]
            out[k] = {'building_match': 'within' if inside else 'nearest_5m', 'building_id': idx,
                      'building_dist_m': round(d, 2), 'sqft': round(sqft, 1)}
        else:
            out[k] = {'building_match': 'unmatched', 'building_id': None, 'building_dist_m': None, 'sqft': None}
    return out


GEO_FIELDS = ['lat', 'lon', 'geocode_type', 'geocode_score', 'geocode_matched']
BUILDING_FIELDS = ['building_match', 'building_id', 'building_dist_m', 'sqft']


def locate(cache, records, old, key_of, line_of, refresh):
    geo = json.loads((cache / 'arcgis.json').read_text()) if (cache / 'arcgis.json').exists() and not refresh else {}
    keep = {}
    for r in records:
        o = old.get(key_of(r))
        if o and o['address'] == r['address'] and o['city'] == r['city'] and o['zip'] == r['zip']:
            keep[key_of(r)] = o
    todo = sorted({line_of(r) for r in records if key_of(r) not in keep} - set(geo))
    with ThreadPoolExecutor(6) as ex:
        geo.update(zip(todo, ex.map(arcgis, todo)))
    (cache / 'arcgis.json').write_text(json.dumps(geo))
    for r in records:
        o = keep.get(key_of(r))
        r.update({f: o[f] for f in GEO_FIELDS} if o else geo[line_of(r)])
    points = {key_of(r): (r['lat'], r['lon']) for r in records
              if r['lat'] is not None and r['geocode_type'] in PRECISE and key_of(r) not in keep}
    matches = match_buildings(cache, points, False)
    for r in records:
        o = keep.get(key_of(r))
        r.update({f: o[f] for f in BUILDING_FIELDS} if o else matches.get(key_of(r), {
            'building_match': 'unmatched', 'building_id': None, 'building_dist_m': None, 'sqft': None}))
    return len(keep)


# ---------------------------------------------------------------- outliers, clusters, images

def pick_outliers(records, total_reason):
    ratio = [r for r in records if r['is_facility_type'] and r['dollars_per_sqft'] is not None and r['payment'] >= 50000]
    ratio.sort(key=lambda r: -r['dollars_per_sqft'])
    out = [{'npi': r['npi'], 'reason': 'top_dollars_per_sqft', 'rank': i + 1} for i, r in enumerate(ratio[:15])]
    taken = {o['npi'] for o in out}
    rest = [r for r in sorted(records, key=lambda r: -r['payment']) if r['npi'] not in taken and r['payment'] > 0]
    return out + [{'npi': r['npi'], 'reason': total_reason, 'rank': i + 1} for i, r in enumerate(rest[:5])]


def outlier_sets(records, total_reason):
    sets = {'all': pick_outliers(records, total_reason)}
    for c in COUNTIES:
        sets[c] = pick_outliers([r for r in records if r['county'] == c], total_reason)
    return sets


def aerial(rel, lat, lon):
    path = ROOT / rel
    if path.exists():
        return
    x = lon * 20037508.342789244 / 180
    y = math.log(math.tan((90 + lat) * math.pi / 360)) * 6378137
    hw = 135 / math.cos(math.radians(lat))
    hh = hw * 2 / 3

    def go():
        r = S.get('https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/export', timeout=120,
                  params={'bbox': f'{x-hw},{y-hh},{x+hw},{y+hh}', 'bboxSR': 3857, 'imageSR': 3857,
                          'size': '600,400', 'format': 'jpg', 'f': 'image'})
        r.raise_for_status()
        if not r.content.startswith(b'\xff\xd8'):
            raise ValueError('not a JPEG')
        return r.content
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(retry(go))


def add_outlier_fields(records, sets, old, key_of, sub):
    ids = {o['npi']: o['reason'] for s in sets.values() for o in s}
    jobs = []
    for r in records:
        o = old.get(key_of(r))
        same = bool(o) and o['address'] == r['address'] and round(o['payment'], 2) == round(r['payment'], 2)
        if same and o.get('context'):
            r['context'] = o['context']
        if r['npi'] not in ids:
            continue
        r['outlier'] = ids[r['npi']]
        if r['lat'] is not None and r['geocode_type'] in PRECISE:
            r['aerial'] = f'public-dollars/img/aerials/{sub}{r["npi"]}.jpg'
            if o and o['address'] != r['address']:
                (ROOT / r['aerial']).unlink(missing_ok=True)
            jobs.append((r['aerial'], r['lat'], r['lon']))
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda j: aerial(*j), jobs))
    used = {r['aerial'] for r in records if r.get('aerial')}
    for p in (AERIALS / sub).glob('*.jpg'):
        if str(p.relative_to(ROOT)) not in used:
            p.unlink()


def relation(members):
    if len({norm_name(m['name']) for m in members}) == 1:
        return 'same_org'
    chains = {m.get('chain') for m in members}
    if len(chains) == 1 and None not in chains:
        return 'same_chain'
    mail = {m.get('mailing_address') for m in members}
    if len(mail) == 1 and None not in mail and '' not in mail:
        return 'same_mailing_address'
    return 'distinct_orgs'


def clusters(records, kind, key_of, fields, distinct=lambda ms: len(ms)):
    groups = collections.defaultdict(list)
    for r in records:
        if key_of(r):
            groups[key_of(r)].append(r)
    out = []
    for key, ms in groups.items():
        if distinct(ms) < 2:
            continue
        ms.sort(key=lambda m: -m['payment'])
        out.append({'key': key, 'kind': kind, 'npi_count': len(ms), 'org_count': len({norm_name(m['name']) for m in ms}),
                    'relation': relation(ms), 'total_payment': round(sum(m['payment'] for m in ms), 2),
                    'counties': sorted({m['county'] for m in ms if m['county']}),
                    'members': [{f: m[f] for f in fields} for m in ms]})
    out.sort(key=lambda c: (-c['npi_count'], -c['total_payment']))
    return out


def building_stats(records):
    m = collections.Counter(r['building_match'] for r in records)
    return {'building_matched': m['within'] + m['nearest_5m'], 'building_within': m['within'],
            'building_nearest_5m': m['nearest_5m'], 'building_unmatched': m['unmatched'],
            'mapped': sum(r['lat'] is not None for r in records),
            'mapped_approximate': sum(r['lat'] is not None and r['geocode_type'] not in PRECISE for r in records),
            'county_unknown': sum(r['county'] is None for r in records)}


# ---------------------------------------------------------------- Medicare

def build_medicare(cache, refresh):
    sup = cached(cache / 'cms_supr.json', lambda: cms_rows(SUPPLIER_SET), refresh)
    svc = cached(cache / 'cms_svc.json', lambda: cms_rows(SERVICE_SET), refresh)
    reg = cached(cache / 'nppes.json', lambda: nppes([x['Suplr_NPI'] for x in sup]), refresh)
    leie_path = cache / 'leie.csv'
    if refresh or not leie_path.exists():
        leie_path.write_bytes(S.get('https://oig.hhs.gov/exclusions/downloadables/UPDATED.csv', timeout=300).content)
    counties = cached(cache / 'census.json', lambda: census_counties(sup), refresh)
    by_npi, by_name = collections.defaultdict(list), collections.defaultdict(list)
    for x in csv.DictReader(leie_path.open(encoding='latin-1')):
        if x['NPI'].strip('0'):
            by_npi[x['NPI']].append(x)
        if x['STATE'] == 'AZ':
            by_name[norm_name(x['BUSNAME'] or f"{x['LASTNAME']} {x['FIRSTNAME']}")].append(x)
    items = collections.defaultdict(dict)
    for x in svc:
        d = items[x['Suplr_NPI']].setdefault(x['HCPCS_Cd'], {'code': x['HCPCS_Cd'], 'desc': x['HCPCS_Desc'],
                                                             'payment_est': 0.0, 'services': 0, 'beneficiaries': None})
        services = num(x['Tot_Suplr_Srvcs']) or 0
        d['payment_est'] += services * (num(x['Avg_Suplr_Mdcr_Pymt_Amt']) or 0)
        d['services'] += int(services)
        if count(x['Tot_Suplr_Benes']) is not None:
            d['beneficiaries'] = max(d['beneficiaries'] or 0, count(x['Tot_Suplr_Benes']))

    records = []
    for x in sup:
        npi, ind = x['Suplr_NPI'], x['Suplr_Prvdr_Ent_Cd'] == 'I'
        name = x['Suplr_Prvdr_Last_Name_Org']
        if ind:
            name = f"{name}, {x['Suplr_Prvdr_First_Name']}".strip(', ')
        spec = x['Suplr_Prvdr_Spclty_Desc']
        n = reg.get(npi) or {}
        addr = {a['address_purpose']: a for a in n.get('addresses', [])}
        loc, mail = addr.get('LOCATION', {}), addr.get('MAILING', {})
        line = lambda a: ' '.join(filter(None, [a.get('address_1'), a.get('address_2')]))
        digits = lambda v: re.sub(r'\D', '', v or '')
        payment = num(x['Suplr_Mdcr_Pymt_Amt']) or 0.0
        benes, claims = count(x['Tot_Suplr_Benes']), count(x['Tot_Suplr_Clms'])
        excl = by_npi.get(npi) or by_name.get(norm_name(name)) or []
        top = sorted(items.get(npi, {}).values(), key=lambda d: -d['payment_est'])[:3]
        for d in top:
            d['payment_est'] = round(d['payment_est'], 2)
        records.append({
            'npi': npi, 'name': name, 'entity': 'Individual' if ind else 'Organization', 'specialty': spec,
            'is_facility_type': spec in FOCUS,
            'supplier_group': PHYSICAL if spec in FOCUS else RETAIL if spec in RETAIL_SPECIALTIES else OFFICE,
            'chain': next((c for c, rx in CHAINS if re.search(rx, name.lower())), None),
            'address': ' '.join(filter(None, [x['Suplr_Prvdr_St1'], x['Suplr_Prvdr_St2']])),
            'city': x['Suplr_Prvdr_City'], 'zip': x['Suplr_Prvdr_Zip5'], 'county': counties.get(npi),
            'payment': payment, 'allowed': num(x['Suplr_Mdcr_Alowd_Amt']), 'submitted': num(x['Suplr_Sbmtd_Chrgs']),
            'beneficiaries': benes, 'claims': claims, 'services': count(x['Tot_Suplr_Srvcs']),
            'dollars_per_beneficiary': div(payment, benes), 'claims_per_beneficiary': div(claims, benes),
            'phone': digits(loc.get('telephone_number')), 'fax': digits(loc.get('fax_number')),
            'nppes_status': (n.get('basic') or {}).get('status', ''),
            'nppes_location': f"{line(loc)}, {loc.get('city', '').title()}" if loc else '',
            'mailing_address': f"{line(mail)}, {mail.get('city', '').title()}, {mail.get('state', '')}" if mail else '',
            'top_hcpcs': top, 'oig_excluded': bool(excl),
            'oig_records': [{'type': e['EXCLTYPE'], 'date': e['EXCLDATE']} for e in excl], 'outlier': None, 'aerial': None})

    prev = previous('medicare.json', 'maricopa.json')
    old = {r['npi']: r for r in prev['suppliers']}
    print('locations kept from the previous build:', locate(cache, records, old, lambda r: r['npi'],
                    lambda r: f"{r['address']}, {r['city']}, AZ {r['zip']}", refresh))
    points = json.loads((cache / 'county_points.json').read_text()) if (cache / 'county_points.json').exists() else {}
    for r in records:
        # Maricopa assignments already published stay; otherwise Census address match, then Census point lookup.
        if r['county'] is None:
            if r['npi'] in old and 'county' not in old[r['npi']]:
                r['county'] = '013'
            elif r['lat'] is not None and r['geocode_type'] in PRECISE:
                r['county'] = county_at(points, r['lat'], r['lon'])
    (cache / 'county_points.json').write_text(json.dumps(points))
    for r in records:
        r['dollars_per_sqft'] = round(r['payment'] / r['sqft'], 2) if r['sqft'] else None
    records.sort(key=lambda r: -r['payment'])

    sets = outlier_sets(records, 'top_total_payment')
    add_outlier_fields(records, sets, old, lambda r: r['npi'], '')
    fields = ['npi', 'name', 'city', 'county', 'address', 'specialty', 'payment', 'phone', 'fax']
    for r in records:
        r['_s'] = r['chain']
    full = fields + ['chain', 'mailing_address']
    cl = {
        'phone': clusters(records, 'phone', lambda r: r['phone'], full),
        'fax': clusters(records, 'fax', lambda r: r['fax'], full),
        'address': clusters(records, 'address', lambda r: usps(r['address']) + ', ' + r['city'], full),
        'building_street': clusters(records, 'building_street', lambda r: norm_street(r['address']) + ', ' + r['zip'], full),
    }
    for group in cl.values():
        for c in group:
            if c['kind'] in ('address', 'building_street'):
                c['key'] = c['key'].rsplit(', ', 1)[0]
            c['members'] = [{f: m[f] for f in fields} for m in c['members']]
    for r in records:
        del r['_s']
    focus = [r for r in records if r['is_facility_type']]
    summary = {'az_suppliers': len(records), 'az_payment': round(sum(r['payment'] for r in records), 2),
               'focus_suppliers': len(focus), 'focus_payment': round(sum(r['payment'] for r in focus), 2),
               'oig_excluded': sum(r['oig_excluded'] for r in records),
               'beneficiaries_suppressed': sum(r['beneficiaries'] is None for r in records),
               'nppes_missing': sum(not r['nppes_status'] for r in records),
               **building_stats(records)}
    return {'title': 'Public Dollars vs. Physical Reality — Arizona', 'generated': str(datetime.date.today()),
            'data_year': 2024, 'counties': COUNTIES, 'summary': summary, 'focus_specialties': FOCUS,
            'suppliers': records, 'clusters': cl, 'outliers': sets, 'id': 'medicare-dmepos'}


# ---------------------------------------------------------------- federal assistance awards

def build_grants(cache, refresh):
    res = cached(cache / 'awards.json', all_awards, refresh)
    rows = {}
    for c in COUNTIES:
        for a in res[c]:
            rows[a['internal_id']] = (c, a)
    in_counties = len(rows)
    for t in AWARD_FILTER['award_type_codes']:
        for a in res['state_' + t]:
            rows.setdefault(a['internal_id'], (None, a))
    groups, excluded = collections.defaultdict(list), collections.Counter()
    excluded_amount = collections.Counter()
    for county, a in rows.values():
        loc = a['Recipient Location'] or {}
        street = (loc.get('address_line1') or '').strip()
        name = (a['Recipient Name'] or '').strip()
        if not street or re.search(r'REDACTED|MASKED', name + ' ' + street, re.I):
            excluded[county or ''] += 1
            excluded_amount[county or ''] += a['Award Amount'] or 0
            continue
        groups[(county or '',) + award_key(a['Recipient UEI'] or name, street)].append((county, a, loc, street, name))

    prev = previous('grants.json', 'grants.json')
    # Files built before the statewide version had no county field; all of those rows are Maricopa.
    key_of = lambda r: (r.get('county', '013') or '',) + award_key(r['uei'] or r['name'], r['address'])
    old = {key_of(r): r for r in prev['suppliers']}
    records = []
    for key, g in groups.items():
        common = lambda vals: collections.Counter(vals).most_common(1)[0][0]
        o = old.get(key)
        streets = [x[3] for x in g]
        street = o['address'] if o and o['address'] in streets else common(streets)
        best = next(x for x in g if x[3] == street)
        agencies, types, texts = collections.Counter(), collections.Counter(), collections.Counter()
        for _, a, *_rest in g:
            agencies[a['Awarding Agency']] += a['Award Amount'] or 0
            types[a['Award Type']] += 1
            if a['Description']:
                texts[a['Description'][:180]] += a['Award Amount'] or 0
        records.append({
            'name': o['name'] if o else common([x[4] for x in g]), 'uei': best[1]['Recipient UEI'],
            'address': street, 'street_norm': o['street_norm'] if o else norm_street(street),
            'city': o['city'] if o else (best[2].get('city_name') or '').strip().title(),
            'zip': o['zip'] if o else (best[2].get('zip5') or ''), 'county': common([x[0] for x in g]),
            'payment': round(sum(x[1]['Award Amount'] or 0 for x in g), 2), 'awards': len(g),
            'specialty': agencies.most_common(1)[0][0],
            'agencies': [{'name': n, 'amount': round(v, 2)} for n, v in sorted(agencies.items(), key=lambda i: -i[1])[:6]],
            'award_types': [list(t) for t in types.most_common()],
            'top_items': [{'text': t, 'amount': round(v, 2)} for t, v in sorted(texts.items(), key=lambda i: -i[1])[:4]],
            'is_facility_type': True, 'outlier': None, 'aerial': None})

    print('locations kept from the previous build:',
          locate(cache, records, old, key_of, lambda r: f"{r['address']}, {r['city']}, AZ {r['zip']}", refresh))
    for r in records:
        r['dollars_per_sqft'] = round(r['payment'] / r['sqft'], 2) if r['sqft'] and r['payment'] > 0 else None
    records.sort(key=lambda r: -r['payment'])
    used = {o['id'] for o in prev['suppliers']}
    n = max((int(i[1:]) for i in used), default=0)
    for r in records:
        o = old.get(key_of(r))
        if o:
            rid = o['id']
        else:
            n += 1
            rid = 'g%04d' % n
        r['id'] = r['npi'] = rid

    sets = outlier_sets(records, 'largest_total')
    add_outlier_fields(records, sets, old, key_of, 'grants/')
    fields = ['npi', 'name', 'city', 'county', 'address', 'specialty', 'payment', 'uei']
    cl = {'address': clusters(records, 'address', lambda r: r['street_norm'] + ', ' + r['city'], fields),
          'uei': clusters(records, 'uei', lambda r: r['uei'], fields,
                          distinct=lambda ms: len({m['street_norm'] for m in ms}))}
    award_rows = len(rows)
    total_excluded = sum(excluded.values())
    summary = {'recipients': len(records), 'payment': round(sum(r['payment'] for r in records), 2),
               'award_rows': award_rows, 'awards_outside_county_filter': award_rows - in_counties,
               'award_amount_all': round(sum(a['Award Amount'] or 0 for _, a in rows.values()), 2),
               'excluded_awards': total_excluded, 'excluded_amount': round(sum(excluded_amount.values()), 2),
               'excluded_by_county': {c: [excluded[c], round(excluded_amount[c], 2)] for c in excluded},
               'award_rows_by_county': dict(collections.Counter(c or '' for c, _ in rows.values())),
               'negative_amount_recipients': sum(r['payment'] < 0 for r in records),
               **building_stats(records)}
    return {'id': 'usaspending-grants', 'title': 'Federal Assistance Awards to Arizona Recipients, FY2024–FY2025',
            'generated': str(datetime.date.today()), 'counties': COUNTIES, 'summary': summary,
            'suppliers': records, 'clusters': cl, 'outliers': sets}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cache', type=Path, default=Path('/tmp/pd-build'))
    ap.add_argument('--refresh', action='store_true', help='download every source again')
    args = ap.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    for name, build in (('medicare.json', build_medicare), ('grants.json', build_grants)):
        data = build(args.cache, args.refresh)
        (DATA / name).write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
        print(name, json.dumps(data['summary']))


if __name__ == '__main__':
    main()
