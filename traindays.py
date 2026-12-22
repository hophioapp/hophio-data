"""22.12: days on which a Finnish train is in the timetable file but does not run. The railway's file writes a train ordered
for one day as "every such weekday" (heritage train 1920: 09.01.2027 only, in the file every Saturday of the year; the
express S 1009 Helsinki-Kouvola: every Wednesday, never on the railway's own day list). 158 of 24 399 train-days in 60 days.
The railway's own list of a day (rata.digitraffic.fi/api/v1/trains/DATE) decides. Only trains of the source 'vr' and only
days are taken out, never a line: a day the list did not answer for (or answered with too few trains) stays as it is, a
cancelled train stays (the live data says so), and when more than 2 % would go, nothing goes – then the list or the file is
broken, a person looks. Every day taken out is printed.
usage: python3 -I traindays.py region.zip [days]      (before fold.py: the calendars are still the feed's own)"""
import collections, csv, datetime, io, json, os, subprocess, sys, time, zipfile
csv.field_size_limit(1 << 24)
SOURCE, URL, DAYS, FEWEST, MOST = 'vr:', 'https://rata.digitraffic.fi/api/v1/trains/', 60, 300, 0.02
WEEK = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
_lists = {}


def official(day):
    """The numbers of the trains that day; None – not known (no answer, or too few to be a whole day)."""
    if day not in _lists:
        _lists[day] = None
        for wait in (0, 5, 20):
            time.sleep(wait)
            r = subprocess.run(['curl', '-sSf', '--compressed', '--max-time', '60', URL + day.isoformat()], capture_output=True)
            try: got = {t['trainNumber'] for t in json.loads(r.stdout)}
            except (ValueError, KeyError, TypeError): continue
            _lists[day] = got if len(got) >= FEWEST else None
            break
    return _lists[day]


def number(trip):
    n = trip[len(SOURCE):].split('_')[0]
    return int(n) if trip.startswith(SOURCE) and n.isdigit() else None


def drop(path, start=None, days=DAYS, listed=official):
    """[(train number, line, [days taken out])]; the file is written again only when something goes."""
    z = zipfile.ZipFile(path)
    def table(n):
        if n not in z.namelist(): return [], []
        rd = csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8-sig')); rows = list(rd); return rd.fieldnames, rows
    tf, trips = table('trips.txt'); ours = [(t, number(t['trip_id'])) for t in trips]; ours = [(t, n) for t, n in ours if n is not None]
    if not ours: return []
    cf, cal = table('calendar.txt'); df, dates = table('calendar_dates.txt')
    line = {r['route_id']: r['route_short_name'] for r in table('routes.txt')[1]}
    weekly = {c['service_id']: c for c in cal}; own = collections.defaultdict(dict)
    for e in dates: own[e['service_id']][e['date']] = e['exception_type']
    def runs(s, d):
        k = d.strftime('%Y%m%d'); e = own.get(s, {}).get(k)
        if e: return e == '1'
        c = weekly.get(s); return bool(c and c['start_date'] <= k <= c['end_date'] and c[WEEK[d.weekday()]] == '1')
    start = start or datetime.date.today(); window = [start + datetime.timedelta(i) for i in range(days)]
    known = {d: listed(d) for d in window}; silent = [d for d in window if known[d] is None]
    if silent: print(f'train days: no whole answer for {len(silent)} of {days} days – left as they are')
    total, gone = 0, []
    for t, n in ours:
        on = [d for d in window if runs(t['service_id'], d)]; total += len(on)
        off = tuple(d for d in on if known[d] is not None and n not in known[d])
        if off: gone.append((t, n, off))
    count = sum(len(off) for _, _, off in gone)
    if not count: return []
    if count > MOST * total:
        print(f'train days: {count} of {total} are not on the railway\'s list – too many, NOTHING taken out: look at the source'); return []
    # A calendar shared by trains with other days gets a copy per set of days.
    names, users = {}, collections.defaultdict(set)
    for t in trips: users[t['service_id']].add(t['trip_id'])
    for t, n, off in gone:
        key = (t['service_id'], off)
        if key not in names:
            names[key] = new = f"{t['service_id']}-td{len(names)}"; s = t['service_id']
            if s in weekly: cal.append({**weekly[s], 'service_id': new})
            k = {d.strftime('%Y%m%d') for d in off}
            dates += [{**dict.fromkeys(df or ()), 'service_id': new, 'date': d, 'exception_type': x} for d, x in own.get(s, {}).items() if d not in k]
            if s in weekly: dates += [{'service_id': new, 'date': d, 'exception_type': '2'} for d in sorted(k)]
        t['service_id'] = names[key]
    changed = {}
    for n, f, rows in (('trips.txt', tf, trips), ('calendar.txt', cf, cal), ('calendar_dates.txt', df or ['service_id', 'date', 'exception_type'], dates)):
        if f: b = io.StringIO(); w = csv.DictWriter(b, f, extrasaction='ignore', lineterminator='\n'); w.writeheader(); w.writerows(rows); changed[n] = b.getvalue()
    tmp = path + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as w:
        for n in dict.fromkeys([i.filename for i in z.infolist()] + list(changed)): w.writestr(n, changed.get(n) or z.read(n))
    os.replace(tmp, path)
    out = collections.defaultdict(set)
    for t, n, off in gone: out[n, line.get(t['route_id'], '')] |= set(off)
    return [(n, l, sorted(d)) for (n, l), d in sorted(out.items())]


if __name__ == '__main__':
    for n, l, d in drop(sys.argv[1], days=int(sys.argv[2]) if len(sys.argv) > 2 else DAYS):
        print(f'train {n} ({l}): {len(d)} days not on the railway\'s list: {" ".join(x.strftime("%d.%m") for x in d)}')
