# Ferries between Sweden and Finland that publish no open timetable (1.2, 06.12). Read once a
# night from the operators' own public timetable pages (plain HTML, robots.txt allows them), turned
# into one small GTFS file, ferry-nordic. Strict like ferries.py: a page that is not understood, an
# empty or shrunken result – the file is not made and the night's run reports it.
#
# Wasaline  Umeå (Holmsund) – Vaasa        www.wasaline.com/en/timetable/        periods, weekdays, exceptions
# Eckerö Linjen  Grisslehamn – Eckerö      www.eckerolinjen.se/en/timetable      daily times, extra departures, no traffic
# Finnlines  Kapellskär – Långnäs – Naantali   www.finnlines.com/en/routes/naantali-kapellskar   one week, valid to a date
# Color Line  Sandefjord – Strömstad       colorline_timetable.json (08.12)   written by hand: the site's
#   timetable is an API with query addresses robots.txt does not allow for programs. Daily times,
#   exceptions, and a valid_until after which the line is simply not in the file (never stale times).
#
# The pages give local time at each port. GTFS has one time zone per file: Europe/Stockholm, so a
# Finnish port's time (Vaasa, Eckerö, Långnäs, Naantali; Åland keeps Finland's time) is one hour
# earlier here. Both countries change the clock on the same EU dates.
#
# usage: python3 -I ferries_nordic.py <out.zip> [previous manifest.json]   (FERRY_SOURCE_DIR=. for tests)
import sys, os, re, io, csv, json, html, zipfile, datetime, urllib.request

FEED_ID = 'ferry-nordic'
# Terminal buildings, OpenStreetMap amenity=ferry_terminal (06.12); Långnäs: the ferry quay stop.
PIERS = {
    'UME': ('NF-UME', 'Umeå, Holmsund ferry terminal', 63.68114, 20.33998, 'SE'),
    'VAA': ('NF-VAA', 'Vaasa, ferry terminal', 63.08749, 21.55621, 'FI'),
    'GRI': ('NF-GRI', 'Grisslehamn, Eckerö Linjen', 60.09914, 18.81487, 'SE'),
    'ECK': ('NF-ECK', 'Eckerö, Berghamn', 60.22525, 19.53697, 'FI'),
    'KAP': ('NF-KAP', 'Kapellskär', 59.72175, 19.06415, 'SE'),
    'LNG': ('NF-LNG', 'Långnäs', 60.11734, 20.29644, 'FI'),
    'NAA': ('NF-NAA', 'Naantali harbour', 60.45795, 22.04346, 'FI'),
    # Color Line's own terminal coordinates (colorline.com, Sandefjord–Strømstad facts).
    'SAD': ('NF-SAD', 'Sandefjord, Color Line terminal', 59.12744, 10.22807, 'NO'),
    'SMD': ('NF-SMD', 'Strömstad, Color Line terminal', 58.93371, 11.17029, 'SE'),
}
ROUTES = {
    # route_id: (agency, short, long, boarding lead s – foot passengers' check-in before departure)
    'wasaline': ('wasaline', 'Wasaline', 'Umeå – Vaasa', 1800),
    'eckerolinjen': ('eckerolinjen', 'Eckerö Linjen', 'Grisslehamn – Eckerö', 1800),
    'finnlines-nkl': ('finnlines', 'Finnlines', 'Kapellskär – Långnäs – Naantali', 3600),
    'colorline-sad-smd': ('colorline', 'Color Line', 'Sandefjord – Strömstad', 1800),
}
URLS = {
    'wasaline': 'https://www.wasaline.com/en/timetable/',
    'eckerolinjen': 'https://www.eckerolinjen.se/en/timetable',
    'finnlines': 'https://www.finnlines.com/en/routes/naantali-kapellskar',
}
FIXTURES = {'wasaline': 'fixture-wasaline-timetable.html', 'eckerolinjen': 'fixture-eckerolinjen-timetable.html',
            'finnlines': 'fixture-finnlines-naantali-kapellskar.html'}
DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']

class FerryError(Exception):
    pass

def page(op):
    src = os.environ.get('FERRY_SOURCE_DIR')
    if src:
        return open(os.path.join(src, FIXTURES[op]), encoding='utf-8').read()
    req = urllib.request.Request(URLS[op], headers={'User-Agent': 'hophio-data (open-data timetable build)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode('utf-8', 'replace')

def lines(s):
    s = re.sub(r'<script.*?</script>|<style.*?</style>', '', s, flags=re.S)
    t = html.unescape(re.sub(r'<[^>]+>', '\n', s)).replace(' ', ' ')
    return [re.sub(r'\s+', ' ', x).strip() for x in t.split('\n') if x.strip()]

def hm(t):
    m = re.fullmatch(r'(\d{1,2})[:.](\d{2})', t.strip())
    if not m: raise FerryError(f'time not understood: "{t}"')
    return int(m[1]), int(m[2])

def at(day, t, plus=0):
    h, m = hm(t)
    return datetime.datetime.combine(day, datetime.time(h, m)) + datetime.timedelta(days=plus)

def sailing(op, stops, day):
    """stops: [(pier, arrive dt | None, depart dt | None)] in each port's local time; a later stop
    that comes out before the one before it is the next morning."""
    out, last = [], None
    for pier, a, d in stops:
        fix = []
        for t in (a, d):
            if t is not None:
                while last is not None and t < last: t += datetime.timedelta(days=1)
                last = t
            fix.append(t)
        out.append((pier, fix[0], fix[1]))
    return {'op': op, 'day': day, 'stops': out}

def weekdays(spec):
    """'Monday', 'Thu-Sat', 'Mon-Tue', 'Sat-Wed' → set of weekday numbers (Monday 0)."""
    spec = spec.lower()
    m = re.fullmatch(r'([a-z]{3})[a-z]*(?:-([a-z]{3})[a-z]*)?', spec)
    if not m or m[1] not in DAYS or (m[2] and m[2] not in DAYS): return None
    a = DAYS.index(m[1]); b = DAYS.index(m[2]) if m[2] else a
    return {(a + i) % 7 for i in range(((b - a) % 7) + 1)}

# ---------- Wasaline ----------
def wasaline(today, days=60):
    L = lines(page('wasaline'))
    k = next((i for i in range(len(L)) if L[i].startswith('Updated ')), None)
    if k is None: raise FerryError('wasaline: no "Updated" line – the page changed')
    period = r'(\d{1,2})\.(?:(\d{1,2})\.)?(?:(\d{4}))?-(\d{1,2})\.(\d{1,2})\.(\d{4})'
    single = r'(\d{1,2})\.(\d{1,2})\.(\d{4})'
    blocks = []          # (from, to, exception?, [(dayset | dates, [(route, dep, arr)])])
    cur = grp = None
    def date_of(d, m, y): return datetime.date(int(y), int(m), int(d))
    i = k + 1
    while i < len(L):
        x = L[i]
        ex = x.startswith('Exception:')
        body = x.split(':', 1)[1].strip() if ex else x
        pm, sm = re.fullmatch(period, body), re.fullmatch(single, body)
        if pm or sm:
            if pm:
                y2 = int(pm[6]); m2 = int(pm[5]); d1 = int(pm[1]); m1 = int(pm[2] or m2); y1 = int(pm[3] or y2)
                a, b = datetime.date(y1, m1, d1), date_of(pm[4], m2, y2)
                if a > b: a = datetime.date(y1 - 1, m1, d1)
            else:
                a = b = date_of(sm[1], sm[2], sm[3])
            cur = (a, b, ex, []); blocks.append(cur); grp = None; i += 1; continue
        if cur is None or x.lower() in ('route', 'departure-arrival') or re.fullmatch(r'\d{4}', x):
            i += 1; continue
        # a day group: "Monday", "Thu-Sat", "Sat-Wed 19.-23.12.", "Fri 1.1.", "Thu-Fri 24.-25.12."
        dm = re.fullmatch(r'([A-Za-z]+(?:-[A-Za-z]+)?)(?:\s+(\d{1,2})\.(?:(\d{1,2})\.)?(?:-(\d{1,2})\.(\d{1,2})\.)?)?', x)
        if dm and weekdays(dm[1]) is not None:
            if dm[2]:
                m2 = int(dm[5] or dm[3]); y = cur[0].year if m2 >= cur[0].month else cur[1].year
                a = datetime.date(y, int(dm[3] or m2), int(dm[2])); b = datetime.date(y, m2, int(dm[4])) if dm[4] else a
                key = ('dates', a, b)
            else:
                key = ('days', frozenset(weekdays(dm[1])))
            grp = (key, []); cur[3].append(grp); i += 1; continue
        rm = re.fullmatch(r'(Umeå|Vaasa)\s*-\s*(Umeå|Vaasa)', x)
        if rm and grp is not None and i + 1 < len(L):
            t = L[i + 1]
            tm = re.fullmatch(r'(\d{1,2}[:.]\d{2})\s*-\s*(\d{1,2}[:.]\d{2})', t)
            if tm: grp[1].append((('UME', 'VAA') if rm[1] == 'Umeå' else ('VAA', 'UME'), tm[1], tm[2]))
            elif t not in ('–', '-'): raise FerryError(f'wasaline: times not understood after {x}: "{t}"')
            i += 2; continue
        if x in ('–', '-') and grp is not None: i += 1; continue
        break            # past the tables (the page's footer)
    if not blocks: raise FerryError('wasaline: no timetable periods – the page changed')
    out = []
    for n in range(days + 1):
        day = today + datetime.timedelta(days=n)
        exc = [b for b in blocks if b[2] and b[0] <= day <= b[1]]
        use = exc or [b for b in blocks if not b[2] and b[0] <= day <= b[1]]
        for b in use[:1]:
            for key, rows in b[3]:
                hit = (day.weekday() in key[1]) if key[0] == 'days' else (key[1] <= day <= key[2])
                if not hit: continue
                for (frm, to), dep, arr in rows:
                    out.append(sailing('wasaline', [(frm, None, at(day, dep)), (to, at(day, arr), None)], day))
    return out

# ---------- Eckerö Linjen ----------
def eckerolinjen(today, days=60):
    L = lines(page('eckerolinjen'))
    def column(start):
        try: i = L.index(start)
        except ValueError: raise FerryError(f'eckerolinjen: "{start}" not found – the page changed')
        if L[i + 1] != 'Arrival': raise FerryError('eckerolinjen: table head not understood')
        ts = []
        for x in L[i + 2:]:
            if not re.fullmatch(r'\d{2}\.\d{2}', x): break
            ts.append(x)
        if not ts or len(ts) % 2: raise FerryError(f'eckerolinjen: {len(ts)} times under {start}')
        return list(zip(ts[::2], ts[1::2]))
    west, east = column('From Grisslehamn'), column('From Eckerö')
    try:
        e0 = L.index('EXTRA DEPARTURES'); n0 = L.index('NO TRAFFIC'); n1 = next(i for i in range(n0, len(L)) if L[i].startswith('Local time'))
    except (ValueError, StopIteration):
        raise FerryError('eckerolinjen: extra departures / no traffic not found – the page changed')
    def year_for(d, m, y):
        if y: return datetime.date(int(y), int(m), int(d))
        c = datetime.date(today.year, int(m), int(d))
        return c if c >= today - datetime.timedelta(days=31) else datetime.date(today.year + 1, int(m), int(d))
    extra_txt = ' '.join(L[e0 + 1:n0])
    extras = []
    for d, m, hh, frm, ah in re.findall(r'(\d{1,2})/(\d{1,2})\s*at\s*(\d{2}\.\d{2}) from (Grisslehamn|Eckerö) \(arrival in \w+ at (\d{2}\.\d{2})\)', extra_txt):
        extras.append((year_for(d, m, None), hh, frm, ah))
    if extra_txt.strip() and not extras: raise FerryError('eckerolinjen: extra departures not understood')
    stop_txt = ' '.join(L[n0 + 1:n1])
    date = r'(\d{1,2})(?:/(\d{1,2}))?(?:\s*(?:-|and)\s*(\d{1,2})/(\d{1,2}))?(?:\s+(\d{4}))?'
    parts = list(re.finditer(r'(?:^|(?<=\s))' + date + r'(?=\s|,|$)', stop_txt))
    cancel_days, cancel_deps = set(), set()
    for j, m in enumerate(parts):
        if not (m[2] or m[4]): continue
        rest = stop_txt[m.end():parts[j + 1].start() if j + 1 < len(parts) else len(stop_txt)]
        a = year_for(m[1], m[2] or m[4], m[5])
        b = year_for(m[3], m[4], m[5]) if m[3] else a
        if b < a: b = datetime.date(b.year + 1, b.month, b.day)
        span = [a + datetime.timedelta(days=i) for i in range((b - a).days + 1)]
        deps = re.findall(r'at\s*(\d{2}\.\d{2}) from (Grisslehamn|Eckerö)', rest)
        if 'all departures' in rest: cancel_days.update(span)
        elif deps: cancel_deps.update((d, t, f) for d in span for t, f in deps)
        else: raise FerryError(f'eckerolinjen: no-traffic line not understood: "{m[0]}{rest}"')
    out = []
    def add(day, dep, frm, arr):
        a, b = ('GRI', 'ECK') if frm == 'Grisslehamn' else ('ECK', 'GRI')
        out.append(sailing('eckerolinjen', [(a, None, at(day, dep)), (b, at(day, arr), None)], day))
    for n in range(days + 1):
        day = today + datetime.timedelta(days=n)
        if day in cancel_days: continue
        for frm, rows in (('Grisslehamn', west), ('Eckerö', east)):
            for dep, arr in rows:
                if (day, dep, frm) not in cancel_deps: add(day, dep, frm, arr)
    for day, dep, frm, arr in extras:
        if today <= day <= today + datetime.timedelta(days=days): add(day, dep, frm, arr)
    return out

# ---------- Finnlines ----------
def finnlines(today, days=60):
    s = page('finnlines')
    m = re.search(r'Departures available until (\d{1,2})\.(\d{1,2})\.(\d{4})', s)
    if not m: raise FerryError('finnlines: "Departures available until" not found – the page changed')
    until = datetime.date(int(m[3]), int(m[2]), int(m[1]))
    rows = re.findall(r'<tr>(.*?)</tr>', s, re.S)
    week, head = {}, None
    for r in rows:
        cells = [[y.strip() for y in re.split(r'<br\s*/?>', html.unescape(c))] for c in re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>', r, re.S)]
        cells = [[re.sub(r'<[^>]+>', '', y).strip() for y in c] for c in cells]
        if '<th' in r:
            names = [c[0] for c in cells]
            if len(names) == 5 and names[1] == 'Departure' and names[4] == 'Arrival' and names[2].startswith('Långnäs'):
                head = ('KAP', 'NAA') if names[0] == 'Kapellskär' else ('NAA', 'KAP') if names[0] == 'Naantali' else None
            else: head = None
            continue
        if head is None or len(cells) != 5: continue
        day = weekdays(cells[0][0])
        if day is None or len(day) != 1: raise FerryError(f'finnlines: day not understood: {cells[0]}')
        d = next(iter(day))
        if len(cells[1]) != len(cells[2]) or len(cells[1]) != len(cells[4]):
            raise FerryError(f'finnlines: row not understood: {cells}')
        for dep, mid, arr in zip(cells[1], cells[2], cells[4]):
            mm = re.fullmatch(r'(\d{2}:\d{2})/(\d{2}:\d{2})', mid)
            if not mm: raise FerryError(f'finnlines: stopover not understood: "{mid}"')
            week.setdefault((head, d), set()).add((dep, mm[1], mm[2], arr))
    if {h for h, _ in week} != {('KAP', 'NAA'), ('NAA', 'KAP')}: raise FerryError('finnlines: not both directions – the page changed')
    out = []
    for n in range(days + 1):
        day = today + datetime.timedelta(days=n)
        if day > until: break
        for (head, d), deps in week.items():
            if d != day.weekday(): continue
            for dep, la, ld, arr in sorted(deps):
                out.append(sailing('finnlines', [(head[0], None, at(day, dep)), ('LNG', at(day, la), at(day, ld)), (head[1], at(day, arr), None)], day))
    return out

# ---------- Color Line (by hand) ----------
def colorline(today, days=60):
    src = os.environ.get('FERRY_SOURCE_DIR') or os.path.dirname(os.path.abspath(__file__))
    t = json.load(open(os.path.join(src, 'colorline_timetable.json'), encoding='utf-8'))
    d0 = datetime.date.fromisoformat(t['valid_from']); d1 = datetime.date.fromisoformat(t['valid_until'])
    daily = t['daily']
    if set(daily) != {'SAD-SMD', 'SMD-SAD'}: raise FerryError('colorline: both directions needed in the table')
    out = []
    for n in range(days + 1):
        day = today + datetime.timedelta(days=n)
        if day < d0: continue
        if day > d1: break
        ex = t['exceptions'].get(day.isoformat(), {})
        for way in ('SAD-SMD', 'SMD-SAD'):
            a, b = way.split('-')
            for dep, arr in ex.get(way, daily[way]):
                out.append(sailing('colorline', [(a, None, at(day, dep)), (b, at(day, arr), None)], day))
    return out

# ---------- GTFS ----------
def build(path, today=None, previous=None):
    today = today or datetime.date.today()
    ss = []
    for name, fn in (('wasaline', wasaline), ('eckerolinjen', eckerolinjen), ('finnlines', finnlines), ('colorline', colorline)):
        got = fn(today)
        # Color Line by hand: past its valid_until it is left out (and the night run says so),
        # the other lines still go out.
        if not got and name == 'colorline':
            print('colorline: the hand-written table has run out – renew colorline_timetable.json', file=sys.stderr)
            continue
        if not got: raise FerryError(f'{name}: no sailings in the next days')
        ss += got
    if previous and len(ss) < previous * 0.5:
        raise FerryError(f'{len(ss)} sailings, yesterday {previous} – not published')
    files = {}
    def put(name, header, rows):
        b = io.StringIO(); w = csv.writer(b, lineterminator='\n'); w.writerow(header); w.writerows(rows); files[name] = b.getvalue()
    put('agency.txt', ['agency_id', 'agency_name', 'agency_url', 'agency_timezone'],
        [['wasaline', 'Wasaline', 'https://www.wasaline.com', 'Europe/Stockholm'],
         ['eckerolinjen', 'Eckerö Linjen', 'https://www.eckerolinjen.se', 'Europe/Stockholm'],
         ['finnlines', 'Finnlines', 'https://www.finnlines.com', 'Europe/Stockholm'],
         ['colorline', 'Color Line', 'https://www.colorline.com', 'Europe/Stockholm']])
    put('stops.txt', ['stop_id', 'stop_name', 'stop_lat', 'stop_lon', 'stop_timezone'],
        [[p[0], p[1], p[2], p[3], 'Europe/Helsinki' if p[4] == 'FI' else 'Europe/Oslo' if p[4] == 'NO' else 'Europe/Stockholm'] for p in PIERS.values()])
    put('routes.txt', ['route_id', 'agency_id', 'route_short_name', 'route_long_name', 'route_type', 'boarding_lead_seconds'],
        [[rid, a, sh, lo, '4', str(lead)] for rid, (a, sh, lo, lead) in ROUTES.items()])
    route_of = {'wasaline': 'wasaline', 'eckerolinjen': 'eckerolinjen', 'finnlines': 'finnlines-nkl', 'colorline': 'colorline-sad-smd'}
    trips, times, dates, seen = [], [], set(), set()
    for s in sorted(ss, key=lambda s: (s['stops'][0][2], s['op'], s['stops'][0][0])):
        day = s['day']
        def gtfs(t, pier):
            if PIERS[pier][4] == 'FI': t -= datetime.timedelta(hours=1)
            secs = int((t - datetime.datetime.combine(day, datetime.time())).total_seconds())
            if secs < 0: raise FerryError(f"{s['op']}: time before the service day: {t}")
            return f'{secs // 3600:02d}:{secs % 3600 // 60:02d}:00'
        first, last = s['stops'][0], s['stops'][-1]
        span = last[1] - first[2]
        if not datetime.timedelta(minutes=30) <= span <= datetime.timedelta(hours=14):
            raise FerryError(f"{s['op']} {first[0]}→{last[0]} {first[2]}: crossing of {span} – not a timetable")
        tid = f"{s['op']}-{first[0]}{last[0]}-{first[2].strftime('%Y%m%d%H%M')}"
        if tid in seen: continue
        seen.add(tid)
        sid = 'd' + day.strftime('%Y%m%d')
        trips.append([route_of[s['op']], sid, tid, PIERS[last[0]][1].split(',')[0], '1' if first[0] in ('UME', 'GRI', 'KAP', 'SMD') else '0'])
        for k, (pier, a, d) in enumerate(s['stops']):
            a2 = gtfs(a or d, pier); d2 = gtfs(d or a, pier)
            times.append([tid, a2, d2, PIERS[pier][0], k + 1])
        dates.add((sid, day.strftime('%Y%m%d')))
    put('trips.txt', ['route_id', 'service_id', 'trip_id', 'trip_headsign', 'direction_id'], trips)
    put('stop_times.txt', ['trip_id', 'arrival_time', 'departure_time', 'stop_id', 'stop_sequence'], times)
    put('calendar_dates.txt', ['service_id', 'date', 'exception_type'], [[a, b, 1] for a, b in sorted(dates)])
    put('feed_info.txt', ['feed_publisher_name', 'feed_publisher_url', 'feed_lang'],
        [['HOPHIO (from Wasaline, Eckerö Linjen, Finnlines and Color Line timetables)', 'https://github.com/hophioapp/hophio-data', 'en']])
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, c in files.items(): z.writestr(n, c)
    return len(trips)

if __name__ == '__main__':
    prev = None
    if len(sys.argv) > 2 and os.path.exists(sys.argv[2]):
        prev = next((r.get('trips') for r in json.load(open(sys.argv[2])).get('regions', []) if r['id'] == FEED_ID), None)
    print(f'ferry-nordic: {build(sys.argv[1], previous=prev)} sailings')
