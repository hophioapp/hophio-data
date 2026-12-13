# Operator timetables against the state GTFS (13.12, check only – nothing here goes into the app).
# AS Kihnu Veeteed sails five small-island lines; on 13.12 four were missing from Estonia's open
# data (estonia_unified_gtfs.zip): Munalaid–Kihnu, Sõru–Triigi, Rohuküla–Sviby, Laaksaare–Piirissaar.
# Each night: the operator's own timetable (the JSON its ticket site reads) for the next days, and
# the same days in the GTFS files the app downloads; per direction – how many sailings each has and
# which departures only one of them knows. Munalaid–Manilaid is in both: it checks the check.
#
# Strict like ferries_nordic.py: the operator answers nothing, an answer not understood, or no
# sailings at all where yesterday there were – an error in the report, never a half answer.
#
# usage: python3 -I operator_check.py <report.json> <gtfs.zip>... [--days 7] [--previous old.json]
#        (OPERATOR_SOURCE_DIR=dir reads <dir>/packages.json and <dir>/<PKG>-<date>.json – tests)
import sys, os, io, csv, json, time, zipfile, datetime, urllib.request, unicodedata, collections

API = 'https://www.veeteed.com/api'
UA = 'hophio-data (open-data timetable check)'
# Operator port code → the stop name in the state data (folded: case and diacritics ignored).
PORTS = {'KIH': 'kihnu sadam', 'MUN': 'munalaiu sadam', 'MAN': 'manilaiu sadam', 'SVI': 'sviby sadam',
         'ROH': 'rohukula sadam', 'SOR': 'soru sadam', 'TRI': 'triigi sadam', 'LAA': 'laaksaare sadam',
         'PII': 'piirissaare sadam'}

class CheckError(Exception): pass

def fold(s):
    s = unicodedata.normalize('NFKD', s.lower())
    return ' '.join(''.join(c for c in s if not unicodedata.combining(c)).replace('-', ' ').split())

def get(path):
    src = os.environ.get('OPERATOR_SOURCE_DIR')
    if src:
        name = 'packages.json' if path == '/packages' else path.split('/sailPackage/')[1].replace('/', '-') + '.json'
        with open(os.path.join(src, name), encoding='utf-8') as f: return json.load(f)
    req = urllib.request.Request(API + path, headers={'User-Agent': UA, 'Accept': 'application/json'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)
        except Exception as e:
            if attempt == 2: raise CheckError(f'{path}: {e}')
            time.sleep(5)
        finally:
            if not src: time.sleep(0.5)     # gentle: one request at a time, half a second apart

def operator(days):
    pk = get('/packages')
    if not isinstance(pk, dict) or not isinstance(pk.get('content'), list) or not pk['content']:
        raise CheckError('packages: no list – the answer changed')
    out = {}
    global statuses
    statuses = collections.Counter()
    for p in pk['content']:
        try: code, a, b = p['code'], p['portFrom']['code'], p['portTo']['code']
        except (KeyError, TypeError): raise CheckError(f'packages: entry not understood: {str(p)[:80]}')
        sails = []
        for d in days:
            got = get(f'/sails/sailPackage/{code}/{d}')
            if not isinstance(got, dict) or not isinstance(got.get('content'), list):
                raise CheckError(f'{code} {d}: no list – the answer changed')
            for s in got['content']:
                try: dep, arr = s['departure'], s['arrival']
                except (KeyError, TypeError): raise CheckError(f'{code} {d}: sailing not understood')
                if dep.get('port') != a or arr.get('port') != b:
                    raise CheckError(f'{code} {d}: ports {dep.get("port")}→{arr.get("port")}, expected {a}→{b}')
                statuses[s.get('status')] += 1
                if s.get('status') == 'CANCELLED': continue
                sails.append({'date': dep['date'], 'dep': dep['time'][:5], 'arr': arr['time'][:5],
                              'extra': bool(s.get('extra') or s.get('unscheduled')), 'status': s.get('status')})
        out[code] = {'from': a, 'to': b, 'sailings': sails}
    return out

def gtfs(paths, days):
    """Sailings between the ports in the state files: (from, to) → {(date, dep time)}."""
    want = set(days)
    found = collections.defaultdict(set)
    for path in paths:
        z = zipfile.ZipFile(path)
        R = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8-sig')) if n in z.namelist() else []
        port_of = {}
        for s in R('stops.txt'):
            for code, name in PORTS.items():
                if fold(s['stop_name']) == name: port_of[s['stop_id']] = code
        if not port_of: continue
        on = collections.defaultdict(set)
        for c in R('calendar.txt'):
            a = datetime.datetime.strptime(c['start_date'], '%Y%m%d').date(); b = datetime.datetime.strptime(c['end_date'], '%Y%m%d').date()
            wd = [c[k] == '1' for k in ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')]
            for d in want:
                dd = datetime.date.fromisoformat(d)
                if a <= dd <= b and wd[dd.weekday()]: on[c['service_id']].add(d)
        for c in R('calendar_dates.txt'):
            d = f"{c['date'][:4]}-{c['date'][4:6]}-{c['date'][6:]}"
            if d in want: (on[c['service_id']].add if c['exception_type'] == '1' else on[c['service_id']].discard)(d)
        svc = {t['trip_id']: t['service_id'] for t in R('trips.txt')}
        calls = collections.defaultdict(list)
        for st in R('stop_times.txt'):
            if st['stop_id'] in port_of:
                calls[st['trip_id']].append((int(st['stop_sequence']), port_of[st['stop_id']], st['departure_time'] or st['arrival_time']))
        for trip, cs in calls.items():
            cs.sort()
            for i in range(len(cs)):
                for j in range(i + 1, len(cs)):
                    if cs[i][1] == cs[j][1]: continue
                    h, m = map(int, cs[i][2].split(':')[:2])
                    for d in on.get(svc.get(trip), ()):
                        day = datetime.date.fromisoformat(d) + datetime.timedelta(days=h // 24)
                        found[(cs[i][1], cs[j][1])].add((day.isoformat(), f'{h % 24:02d}:{m:02d}'))
    return found

def compare(op, state, days):
    lines = []
    for code, v in op.items():
        o = {(s['date'], s['dep']) for s in v['sailings']}
        g = state.get((v['from'], v['to']), set())
        lines.append({'direction': code, 'operator': len(o), 'state_gtfs': len(g),
                      'only_operator': sorted(o - g)[:20], 'only_state_gtfs': sorted(g - o)[:20],
                      'verdict': 'missing in GTFS' if o and not g else 'same' if o == g else 'differs' if o else 'no sailings'})
    return lines

def main(argv):
    out, rest = argv[0], argv[1:]
    n = int(rest[rest.index('--days') + 1]) if '--days' in rest else 7
    prev = rest[rest.index('--previous') + 1] if '--previous' in rest else None
    zips = [a for a in rest if a.endswith('.zip')]
    start = datetime.date.fromisoformat(os.environ['OPERATOR_TODAY']) if os.environ.get('OPERATOR_TODAY') else datetime.date.today()
    days = [(start + datetime.timedelta(days=k + 1)).isoformat() for k in range(n)]
    report = {'at': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'), 'operator': 'AS Kihnu Veeteed', 'days': days}
    try:
        op = operator(days)
        total = sum(len(v['sailings']) for v in op.values())
        if prev and os.path.exists(prev):
            before = json.load(open(prev)).get('operator_sailings') or 0
            if before and total < before * 0.5:
                raise CheckError(f'{total} sailings, last night {before} – not trusted')
        if total == 0: raise CheckError('no sailings at all in the next days')
        report.update(ok=True, operator_sailings=total, statuses=dict(statuses), lines=compare(op, gtfs(zips, days), days))
    except CheckError as e:
        report.update(ok=False, error=str(e))
    with open(out, 'w', encoding='utf-8') as f: json.dump(report, f, ensure_ascii=False, indent=1)
    for l in report.get('lines', []):
        print(f"{l['direction']:8} operator {l['operator']:3}  gtfs {l['state_gtfs']:3}  {l['verdict']}")
    if not report['ok']: print('ERROR', report['error']); return 1
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
