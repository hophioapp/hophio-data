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
    'DTER': ('TAL-D', 'Tallinn, D-terminal', 59.4405, 24.7735),
    'ATER': ('TAL-A', 'Tallinn, A-terminal', 59.4435, 24.7655),
    'LSA2': ('HEL-T2', 'Helsinki, West Harbour T2', 60.1513, 24.9147),
    'KAT':  ('HEL-KAT', 'Helsinki, Katajanokka', 60.1663, 24.9604),
}
# The sea lanes (02.12, owner: the dashed line should follow the ships, not cut straight
# across): approximate waypoints out of Tallinn bay, across the gulf, and into Helsinki – the
# West Harbour (T2) past Särkkä, Katajanokka through the Kustaanmiekka strait.
LANE_TALLINN = {'TAL-A': [(59.4435, 24.7655), (59.4510, 24.7660)], 'TAL-D': [(59.4405, 24.7735), (59.4480, 24.7700), (59.4510, 24.7660)]}
LANE_SEA = [(59.4700, 24.7560), (59.5200, 24.7650), (59.6200, 24.8000), (59.8000, 24.8600), (59.9800, 24.9100)]
LANE_HELSINKI = {'HEL-T2': [(60.0900, 24.9300), (60.1250, 24.9250), (60.1420, 24.9180), (60.1513, 24.9147)],
                 'HEL-KAT': [(60.0900, 24.9600), (60.1300, 24.9820), (60.1410, 24.9850), (60.1540, 24.9750), (60.1663, 24.9604)]}

def lane(a, b):
    """Waypoints from pier a to pier b (either direction)."""
    if a.startswith('TAL'): return LANE_TALLINN[a] + LANE_SEA + LANE_HELSINKI[b]
    return list(reversed(lane(b, a)))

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
