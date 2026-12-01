# Ferries Tallinn – Helsinki that publish no open timetable (1.2). Read once a night from the
# operators' own booking timetables (the data their tickets are sold from), turned into a small
# GTFS file. Checked before it is written: any failure, an empty or shrunken result, an unknown
# pier – the file is not made and the night's run reports it (the app keeps yesterday's copy).
#
# Tallink: booking.tallink.com/api/timetables (JSON, ~67 days ahead).
# Eckerö Line, Viking Line: not yet – Eckerö publishes a weekly pattern + exceptions as text,
# Viking's site refuses scripts. See Docs/FERRY-TALLINN-HELSINKI.md.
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
SHIPS = {'MEGASTAR': 'Megastar', 'MYSTAR': 'MyStar', 'VICTORIA': 'Victoria I', 'STAR': 'Star', 'SILJA': 'Silja'}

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

def build(path, today=None, previous=None):
    today = today or datetime.date.today()
    ss = sailings(today)
    if not ss:
        raise FerryError('tallink: no sailings at all')
    if previous and len(ss) < previous * 0.5:
        raise FerryError(f'tallink: {len(ss)} sailings, yesterday {previous} – not published')
    files = {}
    def put(name, header, rows):
        b = io.StringIO(); w = csv.writer(b); w.writerow(header); w.writerows(rows); files[name] = b.getvalue()
    put('agency.txt', ['agency_id', 'agency_name', 'agency_url', 'agency_timezone'],
        [['tallink', 'Tallink', 'https://www.tallink.com', 'Europe/Tallinn']])
    put('stops.txt', ['stop_id', 'stop_name', 'stop_lat', 'stop_lon'], [[p[0], p[1], p[2], p[3]] for p in PIERS.values()])
    # boarding_lead_seconds (ours, read by the app): foot passengers' check-in closes 30 min before
    # departure (tallink.com, "Check-in / boarding", 01.12.2026).
    put('routes.txt', ['route_id', 'agency_id', 'route_short_name', 'route_long_name', 'route_type', 'boarding_lead_seconds'],
        [['tallink-shuttle', 'tallink', 'Tallink', 'Tallinn – Helsinki', '4', '1800']])
    trips, times, dates = [], [], []
    for s in sorted(ss, key=lambda s: (s['departureIsoDate'], s['sailId'])):
        dep = datetime.datetime.fromisoformat(s['departureIsoDate'])
        arr = datetime.datetime.fromisoformat(s['arrivalIsoDate'])
        if arr <= dep or arr - dep > datetime.timedelta(hours=12):
            raise FerryError(f"tallink sailing {s['sailId']}: arrival {arr} before departure {dep}")
        day = dep.date()
        def gtfs(t):   # seconds from the service day's midnight, may pass 24:00
            secs = int((t - datetime.datetime.combine(day, datetime.time())).total_seconds())
            return f'{secs // 3600:02d}:{secs % 3600 // 60:02d}:00'
        tid, sid = f"tallink-{s['sailId']}", f"d{day.strftime('%Y%m%d')}"
        a, b = PIERS[s['pierFrom']][0], PIERS[s['pierTo']][0]
        head = PIERS[s['pierTo']][1].split(',')[0]
        trips.append(['tallink-shuttle', sid, tid, head, SHIPS.get(s.get('shipCode', ''), s.get('shipCode', ''))])
        times += [[tid, gtfs(dep), gtfs(dep), a, 1], [tid, gtfs(arr), gtfs(arr), b, 2]]
        dates.append((sid, day.strftime('%Y%m%d')))
    put('trips.txt', ['route_id', 'service_id', 'trip_id', 'trip_headsign', 'trip_short_name'], trips)
    put('stop_times.txt', ['trip_id', 'arrival_time', 'departure_time', 'stop_id', 'stop_sequence'], times)
    put('calendar_dates.txt', ['service_id', 'date', 'exception_type'], [[s, d, 1] for s, d in sorted(set(dates))])
    put('feed_info.txt', ['feed_publisher_name', 'feed_publisher_url', 'feed_lang'],
        [['HOPHIO (from Tallink booking timetables)', 'https://github.com/hophioapp/hophio-data', 'en']])
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, c in files.items(): z.writestr(n, c)
    return len(ss)

if __name__ == '__main__':
    prev = None
    if len(sys.argv) > 2 and os.path.exists(sys.argv[2]):
        prev = next((r.get('trips') for r in json.load(open(sys.argv[2])).get('regions', []) if r['id'] == 'ferry-tallinn-helsinki'), None)
    n = build(sys.argv[1], previous=prev)
    print(f'ferries: {n} sailings')
