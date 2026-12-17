"""17.12: runs that are in the feed but not on the road. Sweden's feed holds 460 pattern runs of Skåne's
buses: ~40 lines, each every four hours to the minute, round the clock, every day of the period, Christmas
too, all in one calendar, beside the real timetable. The official planner (ResRobot) shows none of them.
A calendar is dropped only when ALL of this holds:
  - 8 of 10 of its runs (one line, the same stops) follow one another by one and the same step of 3 h or more;
  - that step is the same on 5 lines or more;
  - it runs on six days of the week or seven (Ystad's town lines 1-6: 10:00 and 14:00, Monday to Saturday,
    beside the real 09:58 and 13:58; ResRobot had 2 of 22). Over all 70 files, Estonia's too, only these
    three calendars of Skåne meet it;
  - 8 of 10 of those lines have other runs, in other calendars;
  - it came from a source named in ONLY. The ones we add ourselves from operators' sites (ferries, Color
    Line, coaches, VARELY …) are never touched, whatever their times look like (Sergei, 17.12).
    Tools/ghost_runs.py still LOOKS at every file and names such runs; a person decides.
Every dropped calendar is printed with its lines: nothing goes silently.
usage: python3 -I ghosts.py region.zip   (before fold.py: the calendars are still the feed's own)"""
import collections, csv, datetime, io, os, sys, zipfile
csv.field_size_limit(1 << 24)
MIN_STEP, MIN_RUNS, MIN_LINES, SHARE = 3 * 3600, 4, 5, 0.8
ONLY = ('sweden3',)


def rows(z, n): return csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8-sig')) if n in z.namelist() else iter(())
def sec(t): h, m, s = (t.split(':') + ['0'])[:3]; return int(h) * 3600 + int(m) * 60 + int(s or 0)


def step(times):
    T = sorted(set(times)); d = {b - a for a, b in zip(T, T[1:])}
    return min(d) if len(T) >= MIN_RUNS and len(d) == 1 and min(d) >= MIN_STEP else None


def weekdays(z):
    """service -> the weekdays it runs on (0 = Monday)"""
    out = collections.defaultdict(set)
    names = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
    for c in rows(z, 'calendar.txt'): out[c['service_id']] |= {i for i, n in enumerate(names) if c.get(n) == '1'}
    for e in rows(z, 'calendar_dates.txt'):
        if e['exception_type'] == '1': out[e['service_id']].add(datetime.datetime.strptime(e['date'], '%Y%m%d').weekday())
    return out


def find(path):
    """[(service, runs in it, step in hours, its lines)]"""
    z = zipfile.ZipFile(path); T = {t['trip_id']: (t['service_id'], t['route_id']) for t in rows(z, 'trips.txt')}
    first, stops = {}, collections.defaultdict(list)
    for r in rows(z, 'stop_times.txt'):
        t = r['trip_id']; q = int(r['stop_sequence']); stops[t].append((q, r['stop_id']))
        if r['departure_time'] and (t not in first or q < first[t][0]): first[t] = (q, sec(r['departure_time']))
    group, total, of = collections.defaultdict(list), collections.Counter(), collections.defaultdict(set)
    for t, (s, r) in T.items():
        total[s] += 1; of[r].add(s)
        if t in first: group[s, r, tuple(x for _, x in sorted(stops[t]))].append(first[t][1])
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for (s, r, _), v in group.items():
        d = step(v)
        if d: by[s][d] += [r] * len(v)
    days = weekdays(z); out = []
    name = {r['route_id']: r.get('route_short_name') or r.get('route_long_name') or r['route_id'] for r in rows(z, 'routes.txt')}
    for s, steps in by.items():
        if s.split(':')[0] not in ONLY: continue
        d, lines = max(steps.items(), key=lambda x: len(x[1])); own = set(lines)
        if (len(lines) >= SHARE * total[s] and len(own) >= MIN_LINES and len(days[s]) >= 6
                and sum(len(of[r]) > 1 for r in own) >= SHARE * len(own)):
            out.append((s, total[s], d / 3600, sorted(name.get(r, r) for r in own)))
    return out


def drop(path):
    bad = find(path)
    if not bad: return []
    gone = {b[0] for b in bad}; z = zipfile.ZipFile(path)
    trips = {t['trip_id'] for t in rows(z, 'trips.txt') if t['service_id'] in gone}
    tmp = path + '.tmp'; done = set()
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as w:
        for i in z.infolist():
            if i.filename in done: continue
            done.add(i.filename)
            if i.filename not in ('trips.txt', 'stop_times.txt', 'frequencies.txt'): w.writestr(i.filename, z.read(i.filename)); continue
            rd = rows(z, i.filename); b = io.StringIO(); c = csv.DictWriter(b, rd.fieldnames, extrasaction='ignore'); c.writeheader()
            c.writerows(r for r in rd if r['trip_id'] not in trips)
            w.writestr(i.filename, b.getvalue())
    os.replace(tmp, path)
    return bad


if __name__ == '__main__':
    for s, n, h, lines in drop(sys.argv[1]): print(f'{s}: {n} runs every {h:g} h on {len(lines)} lines ({" ".join(lines)})')
