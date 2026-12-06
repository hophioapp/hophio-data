# Ferries Tallinn – Helsinki that publish no open timetable (1.2). Read once a night from the
# operators' own booking timetables (the data their tickets are sold from), turned into a small
# GTFS file. Checked before it is written: any failure, an empty or shrunken result, an unknown
# pier – the file is not made and the night's run reports it (the app keeps yesterday's copy).
#
# Tallink: booking.tallink.com/api/timetables (JSON, ~67 days ahead).
# Viking Line: vikingline.ee/protheus-api/v1/ferry/est/et/search-ferry/week/<base64 query> – the
#   week view of their booking page (one question per week and direction, 9 weeks ahead).
# Eckerö Line: eckeroline.ee/soidugraafik – MS Finlandia's weekly table (with its validity) and the
#   "ei välju" (does not sail) exceptions, turned into dated sailings 60 days ahead.
#
# usage: python3 -I ferries.py <out.zip> [previous manifest.json]   (FERRY_SOURCE_DIR=fixtures for tests)
import sys, os, json, zipfile, io, csv, datetime, urllib.request

PIERS = {
    # code: (stop_id, name, lat, lon)
    # The terminal buildings (where people walk to), OpenStreetMap, 02.12 – the old D point
    # stood on Tuukri street, a block of flats (owner: "the ferry leaves from Tukri?").
    # 03.12 (owner: the walk to Tallink led into the closed port): 59.4447, 24.7699 was ~220 m
    # inside the port by the berth; the building is OSM amenity=ferry_terminal "D-terminal".
    # 06.12 (owner again: the walk to D still led into the port): not the middle of the
    # building but its public door on the city side – OSM entrance nodes of each terminal
    # building (D: node 7797364770 entrance=main on way 26886044; A: 5941641687; West
    # Harbour T2: 457955056's door to Tyynenmerenkatu; Katajanokka: 23192841's door).
    'DTER': ('TAL-D', 'Tallinn, D-terminal', 59.4432909, 24.7671371),
    'ATER': ('TAL-A', 'Tallinn, A-terminal', 59.4446445, 24.7615768),
    'LSA2': ('HEL-T2', 'Helsinki, West Harbour T2', 60.1495698, 24.9134363),
    'KAT':  ('HEL-KAT', 'Helsinki, Katajanokka', 60.1639335, 24.9686188),
}
# The sea lanes: the ferry routes of OpenStreetMap (© OpenStreetMap contributors, ODbL), the same
# corridors the maps draw – nothing drawn by hand (owner, 02.12: "they must go their own ferry
# corridor"). Tallink D-terminal ↔ West Harbour (way 140673970 out, 195722112 back), Viking Line
# A-terminal ↔ Katajanokka (way 140671313). Eckerö (A-terminal ↔ West Harbour) has no way of its
# own: the A-terminal pier, then Tallink's corridor.
LANE_VIKING = [(59.44539, 24.76256), (59.4458, 24.76365), (59.4487, 24.77566), (59.44922, 24.77642), (59.45026, 24.77693), (59.47108, 24.7655), (59.60641, 24.68614), (60.1036, 24.98279), (60.11869, 24.98145), (60.13981, 24.99329), (60.14315, 24.99664), (60.14946, 25.00015), (60.1556, 24.99976), (60.15926, 24.98248), (60.16248, 24.97066), (60.16338, 24.96668), (60.16403, 24.96436), (60.1642, 24.96405), (60.16428, 24.96404), (60.16436, 24.96418), (60.16432, 24.96473), (60.16399, 24.96585)]
LANE_TALLINK_TO_HEL = [(59.44396, 24.77005), (59.44928, 24.77732), (59.45021, 24.77647), (59.47073, 24.7641), (59.60624, 24.68458), (60.0343, 24.90877), (60.05228, 24.89671), (60.06563, 24.89572), (60.07471, 24.89546), (60.08387, 24.89512), (60.08676, 24.89495), (60.08926, 24.89546), (60.09406, 24.89718), (60.09996, 24.89958), (60.10458, 24.90164), (60.11303, 24.90575), (60.11337, 24.90588), (60.11897, 24.90563), (60.12927, 24.90594), (60.13975, 24.90575), (60.14112, 24.90544), (60.14211, 24.90559), (60.14372, 24.9074), (60.14537, 24.9116), (60.14705, 24.91442), (60.14787, 24.9158), (60.14949, 24.91651)]
LANE_TALLINK_TO_TAL = [(59.44396, 24.77005), (59.44927, 24.77764), (59.45026, 24.77673), (59.47077, 24.76437), (59.60624, 24.68487), (60.03431, 24.90906), (60.05231, 24.89698), (60.06563, 24.896), (60.07471, 24.89574), (60.08387, 24.8954), (60.08675, 24.89523), (60.08924, 24.89574), (60.09403, 24.89745), (60.09993, 24.89986), (60.10455, 24.90191), (60.113, 24.90602), (60.11336, 24.90617), (60.11898, 24.90591), (60.12927, 24.90622), (60.13976, 24.90603), (60.14112, 24.90572), (60.14207, 24.90586), (60.14363, 24.90762), (60.14527, 24.9118), (60.14696, 24.91464), (60.14781, 24.91606), (60.15101, 24.91904), (60.15196, 24.91969)]
def lane(a, b):
    """Waypoints from pier a to pier b along the real ferry corridor, building to building."""
    if not a.startswith('TAL'):
        return list(reversed(lane(b, a))) if (a, b) != ('HEL-T2', 'TAL-D') else \
            [PIERS_BY_ID[a]] + list(reversed(LANE_TALLINK_TO_TAL)) + [PIERS_BY_ID[b]]
    if b == 'HEL-KAT':
        sea = LANE_VIKING if a == 'TAL-A' else \
            [p for p in LANE_TALLINK_TO_HEL if p[0] < 59.8] + [p for p in LANE_VIKING if p[0] >= 59.8]
    elif a == 'TAL-D':
        sea = LANE_TALLINK_TO_HEL
    else:   # Eckerö: out of the A-terminal on Viking's corridor, into West Harbour on Tallink's
        sea = [p for p in LANE_VIKING if p[0] < 59.8] + [p for p in LANE_TALLINK_TO_HEL if p[0] >= 59.8]
    return [PIERS_BY_ID[a]] + list(sea) + [PIERS_BY_ID[b]]

PIERS_BY_ID = {v[0]: (v[2], v[3]) for v in PIERS.values()}

SHIPS = {'MEGASTAR': 'Megastar', 'MYSTAR': 'MyStar', 'VICTORIA': 'Victoria I', 'STAR': 'Star', 'SILJA': 'Silja'}

# Viking Line's port codes → our piers (Tallinn A-terminal, Helsinki Katajanokka).
VIKING_PORTS = {'TAL': 'ATER', 'HEL': 'KAT'}
VIKING_SHIPS = {'VX': 'Viking XPRS'}
VIKING_WEEKS = 9
ECKERO_URL = 'https://www.eckeroline.ee/soidugraafik'
# Estonian weekday letters (Monday first) as the timetable writes them.
ECKERO_DAYS = ['E', 'T', 'K', 'N', 'R', 'L', 'P']
# Skipped on purpose (not an unknown port): TNI = the night sailing Helsinki → Tallinn that stays in
# port overnight and lets people off at 06:00 – a night on board, not a crossing to plan with.
VIKING_SKIP = {'TNI'}

class FerryError(Exception):
    pass

def fetch_tallink(frm, to, start, end):
    src = os.environ.get('FERRY_SOURCE_DIR')
    if src:   # tests: a saved answer instead of the live site
        with open(os.path.join(src, f'tallink-{frm}-{to}.json')) as f: return json.load(f)
    url = ('https://booking.tallink.com/api/timetables?oneWay=true&locale=en&country=EE&voyageType=SHUTTLE'
           f'&from={frm}&to={to}&dateFrom={start}&dateTo={end}')
    req = urllib.request.Request(url, headers={'User-Agent': 'hophio-data (open-data timetable build)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)

def sailings(today, days=60):
    start, end = today.isoformat(), (today + datetime.timedelta(days=days)).isoformat()
    out = []
    for frm, to in (('tal', 'hel'), ('hel', 'tal')):
        data = fetch_tallink(frm, to, start, end)
        trips = data.get('trips')
        if not isinstance(trips, dict):
            raise FerryError(f'tallink {frm}-{to}: no "trips" in the answer')
        for day, v in trips.items():
            for s in v.get('outwards', []):
                for k in ('departureIsoDate', 'arrivalIsoDate', 'pierFrom', 'pierTo', 'sailId'):
                    if s.get(k) in (None, ''):
                        raise FerryError(f'tallink sailing without {k}: {s}')
                if s['pierFrom'] not in PIERS or s['pierTo'] not in PIERS:
                    raise FerryError(f"tallink: unknown pier {s['pierFrom']} / {s['pierTo']} – add it to PIERS")
                if s.get('secondLegDepartureIsoDate'):
                    continue   # a cruise with a stop elsewhere, not the shuttle
                out.append(s)
    return out

def fetch_viking(frm, to, day):
    src = os.environ.get('FERRY_SOURCE_DIR')
    if src:
        p = os.path.join(src, f'viking-{frm}-{to}-{day.isoformat()}.json')
        if not os.path.exists(p): return {'result': {'dateHits': []}}
        with open(p) as f: return json.load(f)
    import base64
    q = json.dumps({'searchDate': day.isoformat(), 'departurePort': frm, 'arrivalPort': to, 'numberOfAdults': 1,
                    'childrenAges': [], 'vehicle': {'code': 'NONE', 'quantity': 1}, 'club': 'NONE'}, separators=(',', ':'))
    url = 'https://www.vikingline.ee/protheus-api/v1/ferry/est/et/search-ferry/week/' + base64.b64encode(q.encode()).decode()
    req = urllib.request.Request(url, headers={'User-Agent': 'hophio-data (open-data timetable build)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)

def viking_sailings(today):
    """Viking's sailings as Tallink-shaped dicts (departureIsoDate, arrivalIsoDate, pierFrom, pierTo, sailId, shipCode)."""
    out, seen = [], set()
    for frm, to in (('TAL', 'HEL'), ('HEL', 'TAL')):
        for w in range(VIKING_WEEKS):
            data = fetch_viking(frm, to, today + datetime.timedelta(days=7 * w))
            hits = (data.get('result') or {}).get('dateHits') if isinstance(data, dict) else None
            if not isinstance(hits, list):
                raise FerryError(f'viking {frm}-{to}: no "dateHits" in the answer')
            for dh in hits:
                for h in dh.get('hits', []):
                    o = ((h.get('booking') or {}).get('outwardJourney')) or {}
                    # Only Viking XPRS runs the Tallinn–Helsinki shuttle; another ship here is a cruise
                    # (01.12: Viking Cinderella, "cannot be booked online") – skipped on purpose.
                    if o.get('ship') and o.get('ship') not in VIKING_SHIPS: continue
                    try:
                        dep, arr = o['departureDate']['localDateTime'], o['arrivalDate']['localDateTime']
                        pf, pt = o['departurePort'], o['arrivalPort']
                        # No key when booking has closed (today's sailing, "Broneerimine suletud", 01.12):
                        # the sailing still runs – its own id from the time and the ports.
                        key = o.get('departureKey') or f"{dep[:16].replace('-', '').replace(':', '').replace('T', '')}{pf}{pt}"
                    except (KeyError, TypeError):
                        raise FerryError(f'viking sailing without its times / ports: {str(o)[:200]}')
                    if pf in VIKING_SKIP or pt in VIKING_SKIP: continue
                    if pf not in VIKING_PORTS or pt not in VIKING_PORTS:
                        raise FerryError(f'viking: unknown port {pf} / {pt} – add it to VIKING_PORTS')
                    if key in seen: continue
                    seen.add(key)
                    out.append({'departureIsoDate': dep[:16], 'arrivalIsoDate': arr[:16], 'pierFrom': VIKING_PORTS[pf],
                                'pierTo': VIKING_PORTS[pt], 'sailId': key, 'shipCode': o.get('ship') or '', 'operator': 'viking'})
    if not out:
        raise FerryError('viking: no sailings at all')
    return out

def fetch_eckero():
    src = os.environ.get('FERRY_SOURCE_DIR')
    if src:
        with open(os.path.join(src, 'eckero.html'), encoding='utf-8') as f: return f.read()
    req = urllib.request.Request(ECKERO_URL, headers={'User-Agent': 'hophio-data (open-data timetable build)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode('utf-8')

def eckero_days(spec):
    """'Iga päev' → all; 'E-R & P' → Mon–Fri + Sun; 'E-L' → Mon–Sat. Anything else: refused."""
    spec = spec.strip()
    if spec == 'Iga päev': return set(range(7))
    out = set()
    for part in spec.split('&'):
        part = part.strip()
        if '-' in part:
            a, b = (x.strip() for x in part.split('-', 1))
            if a not in ECKERO_DAYS or b not in ECKERO_DAYS: raise FerryError(f'eckero: unknown days "{spec}"')
            ia, ib = ECKERO_DAYS.index(a), ECKERO_DAYS.index(b)
            if ib < ia: raise FerryError(f'eckero: unknown days "{spec}"')
            out |= set(range(ia, ib + 1))
        elif part in ECKERO_DAYS:
            out.add(ECKERO_DAYS.index(part))
        else:
            raise FerryError(f'eckero: unknown days "{spec}"')
    return out

def eckero_sailings(today, days=60, page=None):
    import re, html as H
    s = page if page is not None else fetch_eckero()
    s = re.sub(r'<(script|style)[^>]*>.*?</\1>', '', s, flags=re.S)
    txt = H.unescape(re.sub(r'<[^>]+>', '|', s))
    cells = [c.strip() for c in re.split(r'\s*\|\s*', txt) if c.strip()]
    # The table that sits right before MS Finlandia's exceptions ("ERANDID GRAAFIKUS").
    try:
        end = next(i for i, c in enumerate(cells) if c.startswith('ERANDID GRAAFIKUS') and 'MS Finlandia ei välju:' in cells[i + 1:i + 3])
        start = max(i for i, c in enumerate(cells[:end]) if c == 'MS Finlandia')
    except (StopIteration, ValueError):
        raise FerryError('eckero: MS Finlandia table or its exceptions not found – the page changed')
    m = re.fullmatch(r'(\d{1,2})\.(\d{1,2})\.(\d{4})\s*-\s*(\d{1,2})\.(\d{1,2})\.(\d{4})', cells[start + 1])
    if not m or cells[start + 2:start + 4] != ['HELSINGI', 'TALLINN']:
        raise FerryError(f'eckero: table head not understood: {cells[start:start + 4]}')
    valid_from = datetime.date(int(m[3]), int(m[2]), int(m[1])); valid_to = datetime.date(int(m[6]), int(m[5]), int(m[4]))
    rows, k, body = [], start + 4, cells[start + 4:end]
    k = 0
    while k < len(body):
        if body[k].startswith('*'): k += 1; continue          # the footnote line
        if k + 3 >= len(body): raise FerryError(f'eckero: half a row at the end: {body[k:]}')
        dspec, hel, arrow, tal = body[k:k + 4]
        if arrow not in ('→', '←') or not re.fullmatch(r'\d{2}\.\d{2}\*?', hel) or not re.fullmatch(r'\d{2}\.\d{2}\*?', tal):
            raise FerryError(f'eckero: row not understood: {body[k:k + 4]}')
        rows.append((eckero_days(dspec), hel, arrow, tal)); k += 4
    if len(rows) < 4 or {r[2] for r in rows} != {'→', '←'}:
        raise FerryError(f'eckero: {len(rows)} rows, not both ways – the page changed')
    # Exceptions: single departures "DD.MM.YY kell HH.MM" and spans "A - B" (every departure inside).
    exc_cells = []
    for c in cells[end + 2:]:
        if c.startswith('MS Finlandia terminalid') or c.startswith('MS Finbo'): break
        exc_cells.append(c)
    stamp = r'(\d{1,2})\.(\d{1,2})\.(\d{2})\s*kell?\s*(\d{1,2})\.(\d{2})'
    def at(g): return datetime.datetime(2000 + int(g[2]), int(g[1]), int(g[0]), int(g[3]), int(g[4]))
    spans = []
    for c in exc_cells:
        ts = re.findall(stamp, c)
        if not ts: raise FerryError(f'eckero: exception not understood: "{c}"')
        a = at(ts[0]); b = at(ts[1]) if len(ts) > 1 else a
        spans.append((a, b))
    out = []
    for n in range(days + 1):
        day = today + datetime.timedelta(days=n)
        if not (valid_from <= day <= valid_to): continue
        for dset, hel, arrow, tal in rows:
            if day.weekday() not in dset: continue
            dep_t, arr_t = (hel, tal) if arrow == '→' else (tal, hel)
            def dt(t, base):
                h, mi = int(t[:2]), int(t[3:5])
                d = datetime.datetime.combine(base, datetime.time(h, mi))
                return d + datetime.timedelta(days=1) if t.endswith('*') else d
            dep = dt(dep_t, day); arr = dt(arr_t, day)
            if arr <= dep: arr += datetime.timedelta(days=1)
            if any(a <= dep <= b for a, b in spans): continue
            frm, to = ('LSA2', 'ATER') if arrow == '→' else ('ATER', 'LSA2')
            out.append({'departureIsoDate': dep.isoformat()[:16], 'arrivalIsoDate': arr.isoformat()[:16], 'pierFrom': frm,
                        'pierTo': to, 'sailId': dep.strftime('%Y%m%d%H%M') + ('h' if arrow == '→' else 't'),
                        'shipCode': 'Finlandia', 'operator': 'eckero'})
    if not out:
        raise FerryError('eckero: no sailings in the next days')
    return out

# Other feeds' ferry quays in Tallinn (03.12, owner: one circle per terminal, at the building).
# The Finnish feed (fiferries) has its own Tallinn quays: one on the D berth inside the closed
# port, one beside the A-terminal – the map showed two circles and the walk led into the port.
# A ferry stop (route_type 4) within 500 m of one of our Tallinn terminals moves onto it.
def snap_terminals(path, radius=500):
    import math
    tal = [p for p in PIERS.values() if p[1].startswith('Tallinn')]
    def far(a, b, c, d): return math.hypot((a - c) * 111320, (b - d) * 111320 * math.cos(math.radians(a)))
    z = zipfile.ZipFile(path); files = {n: z.read(n) for n in z.namelist()}; z.close()
    rows = lambda n: list(csv.DictReader(io.StringIO(files[n].decode('utf-8-sig'))))
    ferry = {r['route_id'] for r in rows('routes.txt') if r.get('route_type', '').strip() in ('4', '1200')}
    trips = {r['trip_id'] for r in rows('trips.txt') if r['route_id'] in ferry}
    if not trips: return 0
    used = set()
    for r in csv.DictReader(io.StringIO(files['stop_times.txt'].decode('utf-8-sig'))):
        if r['trip_id'] in trips: used.add(r['stop_id'])
    stops = rows('stops.txt'); moved = 0
    for r in stops:
        if r['stop_id'] not in used: continue
        la, lo = float(r['stop_lat']), float(r['stop_lon'])
        best = min(tal, key=lambda p: far(la, lo, p[2], p[3]))
        if far(la, lo, best[2], best[3]) <= radius and (la, lo) != (best[2], best[3]):
            r['stop_lat'], r['stop_lon'] = str(best[2]), str(best[3]); moved += 1
    if not moved: return 0
    out = io.StringIO(); w = csv.DictWriter(out, fieldnames=list(stops[0].keys()), lineterminator='\n')
    w.writeheader(); w.writerows(stops); files['stops.txt'] = out.getvalue().encode('utf-8')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items(): z.writestr(n, b)
    return moved

def build(path, today=None, previous=None):
    today = today or datetime.date.today()
    ss = sailings(today)
    if not ss:
        raise FerryError('tallink: no sailings at all')
    for s in ss: s.setdefault('operator', 'tallink')
    ss += viking_sailings(today)
    ss += eckero_sailings(today)
    if previous and len(ss) < previous * 0.5:
        raise FerryError(f'tallink: {len(ss)} sailings, yesterday {previous} – not published')
    files = {}
    def put(name, header, rows):
        b = io.StringIO(); w = csv.writer(b); w.writerow(header); w.writerows(rows); files[name] = b.getvalue()
    put('agency.txt', ['agency_id', 'agency_name', 'agency_url', 'agency_timezone'],
        [['tallink', 'Tallink', 'https://www.tallink.com', 'Europe/Tallinn'],
         ['viking', 'Viking Line', 'https://www.vikingline.ee', 'Europe/Tallinn'],
         ['eckero', 'Eckerö Line', 'https://www.eckeroline.ee', 'Europe/Tallinn']])
    put('stops.txt', ['stop_id', 'stop_name', 'stop_lat', 'stop_lon'], [[p[0], p[1], p[2], p[3]] for p in PIERS.values()])
    # boarding_lead_seconds (ours, read by the app): foot passengers' check-in closes 30 min before
    # departure (tallink.com, "Check-in / boarding", 01.12.2026).
    put('routes.txt', ['route_id', 'agency_id', 'route_short_name', 'route_long_name', 'route_type', 'boarding_lead_seconds'],
        [['tallink-shuttle', 'tallink', 'Tallink', 'Tallinn – Helsinki', '4', '1800'],
         # Viking: foot passengers ready to board 30 min before (vikingline.ee "Check-in", 01.12.2026;
         # check-in itself closes 20 min before).
         ['viking-xprs', 'viking', 'Viking Line', 'Tallinn – Helsinki', '4', '1800'],
         # Eckerö: check-in closes 45 min before departure (eckeroline.com "How to check in").
         ['eckero-finlandia', 'eckero', 'Eckerö Line', 'Tallinn – Helsinki', '4', '2700']])
    trips, times, dates = [], [], []
    for s in sorted(ss, key=lambda s: (s['departureIsoDate'], str(s['sailId']))):
        dep = datetime.datetime.fromisoformat(s['departureIsoDate'])
        arr = datetime.datetime.fromisoformat(s['arrivalIsoDate'])
        if arr <= dep or arr - dep > datetime.timedelta(hours=12):
            raise FerryError(f"{s['operator']} sailing {s['sailId']}: arrival {arr} before departure {dep}")
        day = dep.date()
        def gtfs(t):   # seconds from the service day's midnight, may pass 24:00
            secs = int((t - datetime.datetime.combine(day, datetime.time())).total_seconds())
            return f'{secs // 3600:02d}:{secs % 3600 // 60:02d}:00'
        tid, sid = f"{s['operator']}-{s['sailId']}", f"d{day.strftime('%Y%m%d')}"
        a, b = PIERS[s['pierFrom']][0], PIERS[s['pierTo']][0]
        head = PIERS[s['pierTo']][1].split(',')[0]
        ships = VIKING_SHIPS if s['operator'] == 'viking' else SHIPS
        route = {'viking': 'viking-xprs', 'eckero': 'eckero-finlandia'}.get(s['operator'], 'tallink-shuttle')
        trips.append([route, sid, tid, head,
                      ships.get(s.get('shipCode', ''), s.get('shipCode', '')), f'{a}>{b}'])
        times += [[tid, gtfs(dep), gtfs(dep), a, 1], [tid, gtfs(arr), gtfs(arr), b, 2]]
        dates.append((sid, day.strftime('%Y%m%d')))
    put('trips.txt', ['route_id', 'service_id', 'trip_id', 'trip_headsign', 'trip_short_name', 'shape_id'], trips)
    shapes = []
    for sid in sorted({t[5] for t in trips}):
        a, b = sid.split('>')
        shapes += [[sid, la, lo, i + 1] for i, (la, lo) in enumerate(lane(a, b))]
    put('shapes.txt', ['shape_id', 'shape_pt_lat', 'shape_pt_lon', 'shape_pt_sequence'], shapes)
    put('stop_times.txt', ['trip_id', 'arrival_time', 'departure_time', 'stop_id', 'stop_sequence'], times)
    put('calendar_dates.txt', ['service_id', 'date', 'exception_type'], [[s, d, 1] for s, d in sorted(set(dates))])
    put('feed_info.txt', ['feed_publisher_name', 'feed_publisher_url', 'feed_lang'],
        [['HOPHIO (from Tallink, Viking Line and Eckerö Line timetables)', 'https://github.com/hophioapp/hophio-data', 'en']])
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, c in files.items(): z.writestr(n, c)
    return len(ss)

if __name__ == '__main__':
    prev = None
    if len(sys.argv) > 2 and os.path.exists(sys.argv[2]):
        prev = next((r.get('trips') for r in json.load(open(sys.argv[2])).get('regions', []) if r['id'] == 'ferry-tallinn-helsinki'), None)
    n = build(sys.argv[1], previous=prev)
    print(f'ferries: {n} sailings')
