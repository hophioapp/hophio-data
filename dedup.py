#!/usr/bin/env python3
"""Duplicate trips between two GTFS sources – one mechanism for every country (09.12, Sergei).

Two sources often carry the same buses: a city/regional authority (HSL, Ruter, SL…) and a
national aggregator (Matkahuolto, Entur, Samtrafiken…). The PREFERRED source wins; a trip of
the OTHER source is dropped only when every check below agrees. Anything unsure is kept
and listed as disputed – nothing is removed on a doubt.

A trip of OTHER is a DUPLICATE of a trip of PREFERRED when:
  1. line number   – the same after normalising (case, spaces, leading zeros);
  2. operator      – the same agency name, or the pair is declared linked (--link, e.g.
                     "HSL buys these lines from the operator"); otherwise disputed;
  3. direction     – first and last stops within TERM_M of each other (same ends, same way);
  4. stop sequence – at least SEQ_SHARE of OTHER's stops have a PREFERRED stop within STOP_M,
                     in the same order;
  5. times         – at least MIN_TIMED matched stops, every one within ±TIME_S;
  6. calendar      – on the real dates (next DAYS days) OTHER's running dates are all
                     covered by the PREFERRED trip's; part-covered → disputed;
  7. terminus      – (3) covers the last stop.
Near misses (line, ends and first departure match, something else does not) are DISPUTED.

Dry run only: reads two zips, writes a report. It never writes a feed.

  python3 Tools/data-server/dedup.py --preferred hsl.zip --other fi-uusimaa.zip \
      --link "Helsingin seudun liikenne=*" --report out.md [--from 2026-12-10]
"""
import argparse, csv, io, math, re, zipfile, collections, datetime as dt

STOP_M, TERM_M, TIME_S, SEQ_SHARE, MIN_TIMED, DAYS = 150, 300, 120, 0.8, 3, 28


def rows(z, f):
    if f not in z.namelist(): return []
    return list(csv.DictReader(io.TextIOWrapper(z.open(f), 'utf-8-sig')))


def norm_line(s):
    s = re.sub(r'\s+', '', (s or '').upper())
    return s.lstrip('0') or s


def sec(t):
    h, m, s = (t or '0:0:0').split(':'); return int(h) * 3600 + int(m) * 60 + int(s)


def dist(a, b):
    k = 111320.0
    return math.hypot((a[0] - b[0]) * k, (a[1] - b[1]) * k * math.cos(math.radians(a[0])))


class Feed:
    def __init__(self, path, names=None, start=None, days=DAYS):
        self.days = days
        z = zipfile.ZipFile(path)
        self.agency = {a.get('agency_id', ''): a['agency_name'] for a in rows(z, 'agency.txt')}
        one = next(iter(self.agency.values()), '')
        self.routes = {}
        for r in rows(z, 'routes.txt'):
            n = norm_line(r['route_short_name'])
            if names is None or n in names:
                self.routes[r['route_id']] = (n, self.agency.get(r.get('agency_id', ''), one))
        self.names = {n for n, _ in self.routes.values()}
        self.trips = {t['trip_id']: t for t in rows(z, 'trips.txt') if t['route_id'] in self.routes}
        self.stops = {s['stop_id']: (float(s['stop_lat']), float(s['stop_lon'])) for s in rows(z, 'stops.txt') if s.get('stop_lat')}
        self.times = collections.defaultdict(list)
        for r in csv.DictReader(io.TextIOWrapper(z.open('stop_times.txt'), 'utf-8-sig')):
            if r['trip_id'] in self.trips:
                self.times[r['trip_id']].append((int(r['stop_sequence']), r['stop_id'], sec(r['departure_time'] or r['arrival_time'])))
        for v in self.times.values(): v.sort()
        self.dates = self._calendar(z, start)
        self._pts = {}

    def _calendar(self, z, start):
        start = start or dt.date.today()
        days = [start + dt.timedelta(d) for d in range(self.days)]
        out = collections.defaultdict(set)
        wd = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
        for c in rows(z, 'calendar.txt'):
            a, b = dt.datetime.strptime(c['start_date'], '%Y%m%d').date(), dt.datetime.strptime(c['end_date'], '%Y%m%d').date()
            for d in days:
                if a <= d <= b and c[wd[d.weekday()]] == '1': out[c['service_id']].add(d)
        for c in rows(z, 'calendar_dates.txt'):
            d = dt.datetime.strptime(c['date'], '%Y%m%d').date()
            if d in days:
                (out[c['service_id']].add if c['exception_type'] == '1' else out[c['service_id']].discard)(d)
        return out

    def run_dates(self, t): return self.dates.get(self.trips[t]['service_id'], set())
    def pts(self, t):
        c = self._pts.get(t)
        if c is None: c = self._pts[t] = [(self.stops[s], tm) for _, s, tm in self.times[t] if s in self.stops]
        return c


def linked(op_p, op_o, links):
    if op_p == op_o: return True
    return any((p == op_p or p == '*') and (o == op_o or o == '*') for p, o in links)


def compare(P, O, tp, to):
    """→ (verdict, reason). verdict: duplicate | disputed | none."""
    a, b = P.pts(tp), O.pts(to)
    if len(a) < 2 or len(b) < 2: return 'none', 'no stops'
    ends = dist(a[0][0], b[0][0]) <= TERM_M and dist(a[-1][0], b[-1][0]) <= TERM_M
    first_t = abs(a[0][1] - b[0][1]) <= TIME_S
    # stop sequence in order + times
    i, matched, timed_ok, timed_bad = 0, 0, 0, 0
    for p, tm in b:
        j = i
        while j < len(a) and dist(a[j][0], p) > STOP_M: j += 1
        if j < len(a):
            matched += 1; i = j + 1
            if abs(a[j][1] - tm) <= TIME_S: timed_ok += 1
            else: timed_bad += 1
    seq = matched / len(b)
    if not ends:
        return ('disputed', 'same line and departure, different ends') if first_t and seq >= 0.5 else ('none', 'ends differ')
    if seq < SEQ_SHARE: return ('disputed' if first_t else 'none'), f'stops in order {seq:.0%}'
    if timed_bad or timed_ok < MIN_TIMED: return ('disputed' if first_t else 'none'), f'times {timed_ok} ok, {timed_bad} off'
    return 'match', f'{matched}/{len(b)} stops, {timed_ok} timed'


def inside(P, O, tp, to):
    """PREFERRED trip tp is a stretch of OTHER trip to (same bus, the preferred source shows only part of it):
    every stop of tp lies on to in order, at least MIN_TIMED of them, all within ±TIME_S."""
    a, b = P.pts(tp), O.pts(to)
    if len(a) < MIN_TIMED or len(b) <= len(a): return False
    j = 0
    for p, tm in a:
        while j < len(b) and dist(b[j][0], p) > STOP_M: j += 1
        if j == len(b) or abs(b[j][1] - tm) > TIME_S: return False
        j += 1
    return True


def run(pref, other, links, start, skip=None):
    O = Feed(other, start=start)
    P = Feed(pref, names=O.names, start=start)
    common = O.names & P.names
    # Candidates: a PREFERRED trip passing near OTHER's first stop within ±TIME_S (grid × 5-min bucket).
    G, B = 0.002, 300
    cell = lambda pt: (round(pt[0] / G), round(pt[1] / G))
    idx = collections.defaultdict(set)
    for t, tr in P.trips.items():
        n = P.routes[tr['route_id']][0]
        if n not in common: continue
        for pt, tm in P.pts(t): idx[(n, cell(pt), tm // B)].add(t)
    def candidates(n, pt, tm):
        c, out = cell(pt), set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for db in (-1, 0, 1): out |= idx.get((n, (c[0] + dx, c[1] + dy), tm // B + db), set())
        return out
    res = {'duplicate': [], 'disputed': [], 'partial': [], 'unique': []}
    for to, tr in O.trips.items():
        if skip and to.startswith(skip): continue
        n, op_o = O.routes[tr['route_id']]
        if n not in common or not O.times[to]: res['unique'].append((to, n, 'line not in preferred')); continue
        b0 = O.pts(to)
        if not b0: res['unique'].append((to, n, 'no stops')); continue
        matches, near = [], None
        cand = set().union(*(candidates(n, *x) for x in b0))
        part = [tp for tp in cand if inside(P, O, tp, to)]
        if part:   # the same bus; the preferred source carries only a stretch of it – a person decides which to keep
            res['partial'].append((to, n, f'{len(part)} preferred trip(s) are a stretch of this one ({len(b0)} stops)', part[0], op_o))
            continue
        for tp in cand:
            v, why = compare(P, O, tp, to)
            if v == 'match': matches.append((tp, why))
            elif v == 'disputed' and near is None: near = (tp, why)
        if matches:
            db = O.run_dates(to)
            da = set().union(*(P.run_dates(tp) for tp, _ in matches))   # HSL may split one bus over several services
            tp, why = matches[0]
            op_p = P.routes[P.trips[tp]['route_id']][1]
            if not db: res['unique'].append((to, n, 'does not run in the window')); continue
            if not linked(op_p, op_o, links):
                res['disputed'].append((to, n, f'operators {op_p!r} / {op_o!r} not linked; ' + why, tp, op_o))
            elif db <= da: res['duplicate'].append((to, n, f'{why}, {len(db)} dates', tp, op_o))
            elif db & da: res['disputed'].append((to, n, f'{why}; calendar covers {len(db & da)} of {len(db)} dates', tp, op_o))
            else: res['unique'].append((to, n, 'same run on other dates'))
        elif near: res['disputed'].append((to, n, near[1], near[0], op_o))
        else: res['unique'].append((to, n, 'no match'))
    return P, O, res


def coverage(O, res):
    drop = {x[0] for x in res['duplicate']}
    before = collections.Counter(); after = collections.Counter()
    for t in O.trips:
        if not O.times[t]: continue
        k = len(O.run_dates(t))
        for _, s, _ in O.times[t]:
            before[s] += k
            if t not in drop: after[s] += k
    lost = [s for s in before if before[s] and not after[s]]
    return sum(before.values()), sum(after.values()), lost


def report(P, O, res, args):
    b, a, lost = coverage(O, res)
    L = [f'# Дубли рейсов: {args.other} против {args.preferred} (пробный прогон, данные не меняются)', '',
         f'Предпочитаемый источник: `{args.preferred}`. Проверено рейсов второго источника: {len(O.trips)} '
         f'(линии с тем же номером, что у предпочитаемого: {len(O.names & P.names)}).', '',
         '| Итог | Рейсов |', '|---|---|',
         f"| Дубль подтверждён – будет исключён | {len(res['duplicate'])} |",
         f"| Спорный – не удаляется | {len(res['disputed'])} |",
         f"| Тот же автобус, у предпочитаемого только часть пути – решает человек | {len(res['partial'])} |",
         f"| Уникальный – сохраняется | {len(res['unique'])} |", '',
         f'Остановко-отправлений за {DAYS} дней во втором источнике: {b} → {a} после исключения '
         f'(их же везёт предпочитаемый источник). Остановок, у которых во втором источнике не останется ни одного рейса: {len(lost)}.', '']
    by = collections.defaultdict(lambda: collections.Counter())
    for k in ('duplicate', 'disputed', 'partial'):
        for x in res[k]: by[x[1]][k] += 1
    if by:
        L += ['## По линиям', '', '| Линия | Дубли | Спорные | Часть пути |', '|---|---|---|---|']
        L += [f'| {n} | {c["duplicate"]} | {c["disputed"]} | {c["partial"]} |' for n, c in sorted(by.items())]
        L.append('')
    for k, title in (('duplicate', 'Примеры дублей'), ('partial', 'Часть пути (все)'), ('disputed', 'Спорные (все)')):
        xs = res[k] if k != 'duplicate' else res[k][:15]
        if xs:
            L += [f'## {title}', '']
            L += [f'- {n}: `{t}` ~ `{tp}` ({op}) – {why}' for t, n, why, tp, op in xs[:200]]
            L.append('')
    open(args.report, 'w').write('\n'.join(L))


def remove_trips(path, drop, alias, dates=None):
    """The zip again without the dropped trips; their ids become aliases of the trips kept.
    dates: trip → the only days it still runs (its own service, calendar_dates.txt)."""
    dates = dates or {}; own = lambda t: t + '~days'
    z = zipfile.ZipFile(path); tmp = path + '.dedup'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as out:
        for name in z.namelist():
            if name == 'calendar_dates.txt' and dates:
                rd = csv.DictReader(io.TextIOWrapper(z.open(name), 'utf-8-sig')); b = io.StringIO()
                w = csv.DictWriter(b, rd.fieldnames); w.writeheader(); w.writerows(rd)
                for t, ds in dates.items():
                    for d in sorted(ds): w.writerow({'service_id': own(t), 'date': d.strftime('%Y%m%d'), 'exception_type': '1'})
                out.writestr(name, b.getvalue()); continue
            if name not in ('trips.txt', 'stop_times.txt', 'trip_aliases.txt'):
                out.writestr(name, z.read(name)); continue
            rd = csv.reader(io.TextIOWrapper(z.open(name), 'utf-8-sig'))
            head = next(rd); b = io.StringIO(); w = csv.writer(b); w.writerow(head)
            col = head.index('trip_id')
            if name == 'trip_aliases.txt':
                rows_ = list(rd)
                keep_of = {a: k for k, a in alias}   # removed id → kept id
                for r in rows_: w.writerow([keep_of.get(r[0], r[0])] + r[1:])   # a folded copy of a removed trip follows it
                for k, a in alias: w.writerow([k, a])
            else:
                sv = head.index('service_id') if name == 'trips.txt' else None
                for r in rd:
                    if r[col] in drop: continue
                    if sv is not None and r[col] in dates: r[sv] = own(r[col])
                    w.writerow(r)
            out.writestr(name, b.getvalue())
        if dates and 'calendar_dates.txt' not in z.namelist():
            out.writestr('calendar_dates.txt', 'service_id,date,exception_type\n' + ''.join(
                f"{own(t)},{d.strftime('%Y%m%d')},1\n" for t, ds in dates.items() for d in sorted(ds)))
        if 'trip_aliases.txt' not in z.namelist():
            b = io.StringIO(); w = csv.writer(b); w.writerow(['trip_id', 'alias_trip_id'])
            for k, a in alias: w.writerow([k, a])
            out.writestr('trip_aliases.txt', b.getvalue())
    import os; os.replace(tmp, path)


LOOSE_S, LOOSE_SHARE = 300, 0.8


def norm_op(s): return re.sub(r'\W', '', (s or '').lower())


def same_number(a, b):
    """'437' and '437H' (a school-day variant), or one source without a number."""
    d = lambda x: re.match(r'\d*', x).group(0)
    return a == b or not a or not b or bool(d(a)) and d(a) == d(b)


def same_bus(a, b):
    """16.12 (VARELY): two sources print one regional bus with other minutes or other ends (the city
    file shows only its own zone). The SHORTER run's stops lie on the longer one, in order, at least
    LOOSE_SHARE of them within ±LOOSE_S. Only for pairs of sources marked 'loose', and only
    between trips of the same operator – asked by the caller."""
    s, l = (a, b) if len(a) <= len(b) else (b, a)
    if len(s) < MIN_TIMED: return False
    j, ok = 0, 0
    for p, tm in s:
        k = j
        while k < len(l) and (dist(l[k][0], p) > STOP_M or abs(l[k][1] - tm) > LOOSE_S): k += 1
        if k < len(l): ok += 1; j = k + 1
    return ok >= LOOSE_SHARE * len(s)


def apply_loose(path, existing, new, start=None, any_operator=False, existing_stays=False):
    """16.12 (Sergei: add VARELY): `new` joins a region that already has some of its buses from
    `existing` sources. Same operator, number and bus (same_bus): the run that is clearly longer
    (over 10 % more stops) stays, otherwise the existing one. The other gives way on the dates both
    have. The removed id becomes an alias. any_operator: the two sources write the operator their own
    way ("INGSVA" – "Ingves & Svanbäck Ab Oy", Korsisaari – HSL who buys the line): number, stops and
    minutes decide alone. existing_stays: the existing run is never given up, however short (HSL's: its
    live buses name HSL's runs). Returns (dropped existing, dropped new, fewer dates)."""
    F = Feed(path, start=start, days=61)   # the whole published window
    op = lambda t: '' if any_operator else norm_op(F.routes[F.trips[t]['route_id']][1]); num = lambda t: F.routes[F.trips[t]['route_id']][0]
    G, B = 0.002, LOOSE_S
    cell = lambda pt: (round(pt[0] / G), round(pt[1] / G))
    N = [t for t in F.trips if t.startswith(new) and len(F.pts(t)) > 1]
    ops = {op(t) for t in N}
    idx = collections.defaultdict(set)
    for t in F.trips:
        # 'matka:varely:' lies under 'matka:' (the app lists it with Matkahuolto's county lines)
        if not t.startswith(new) and any(t.startswith(x) for x in existing) and op(t) in ops:
            for pt, tm in F.pts(t): idx[(op(t), cell(pt), tm // B)].add(t)
    twins = collections.defaultdict(list)
    for n in N:
        seen = collections.Counter()
        for pt, tm in F.pts(n):
            c = cell(pt)
            seen.update(set().union(*(idx.get((op(n), (c[0] + x, c[1] + y), tm // B + z), ()) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1))))
        for o, k in seen.items():
            if k >= MIN_TIMED and same_number(num(n), num(o)) and F.run_dates(n) & F.run_dates(o) and same_bus(F.pts(n), F.pts(o)):
                twins[n].append(o)
    # Each pair has a run that stays (clearly longer, else the existing one) and one that gives
    # way on the dates both have: all its dates → dropped, some → it keeps only the others.
    give = collections.defaultdict(set)
    for n, os_ in twins.items():
        for o in os_:
            a, b = (o, n) if not existing_stays and len(F.pts(o)) * 1.1 < len(F.pts(n)) else (n, o)
            give[a].add(b)
    drop, alias, trim = set(), [], {}
    for x in sorted(give, key=lambda t: (len(F.pts(t)), t)):   # shortest first
        ys = [y for y in give[x] if y not in drop]
        left = F.run_dates(x) - set().union(*(F.run_dates(y) - trim.get(y, (set(),))[0] for y in ys)) if ys else F.run_dates(x)
        if not left: drop.add(x); alias.append((ys[0], x))
        elif left != F.run_dates(x): trim[x] = (F.run_dates(x) - left, left)
    # the run kept may itself have been dropped later: follow to the one that stays
    to = {a: k for k, a in alias}
    def last(k):
        while k in to: k = to[k]
        return k
    alias = [(last(k), a) for k, a in alias]
    if drop or trim: remove_trips(path, drop, alias, {t: v[1] for t, v in trim.items()})
    return sum(not t.startswith(new) for t in drop), sum(t.startswith(new) for t in drop), len(trim)


def apply(path, preferred, others, start=None, links=()):
    """Nightly build, on one region zip that holds both sources (trip ids 'hsl:…', 'matka:…').
    Approved rules (Sergei, 09.12): a confirmed DUPLICATE of OTHER goes, the preferred trip stays;
    a preferred trip that is only a STRETCH of another source's full run goes, the full run
    stays (U-lines: Matkahuolto to Porvoo, HSL only to its zone's edge) – but only on dates the
    full run covers. Each removed id becomes an alias of the trip kept (trip_aliases.txt), so
    live data naming it still finds the bus. Disputed: untouched. Returns (dropped, aliases)."""
    F = Feed(path, start=start)
    pre = lambda t, xs: any(t.startswith(x) for x in xs)
    G, B = 0.002, 300
    cell = lambda pt: (round(pt[0] / G), round(pt[1] / G))
    idx = collections.defaultdict(set)
    for t in F.trips:
        if pre(t, [preferred]):
            n = F.routes[F.trips[t]['route_id']][0]
            for pt, tm in F.pts(t): idx[(n, cell(pt), tm // B)].add(t)
    def cands(n, pts):
        out = set()
        for pt, tm in pts:
            c = cell(pt)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for db in (-1, 0, 1): out |= idx.get((n, (c[0] + dx, c[1] + dy), tm // B + db), set())
        return out
    drop, alias = set(), []
    for to in F.trips:
        if not pre(to, others): continue
        n = F.routes[F.trips[to]['route_id']][0]
        b = F.pts(to)
        if len(b) < 2: continue
        db = F.run_dates(to)
        cs = cands(n, b)
        part = [tp for tp in cs if tp not in drop and inside(F, F, tp, to) and F.run_dates(tp) and F.run_dates(tp) <= db]
        for tp in part: drop.add(tp); alias.append((to, tp))
        if part: continue
        op_o = F.routes[F.trips[to]['route_id']][1]
        full = [tp for tp in cs if compare(F, F, tp, to)[0] == 'match'
                and linked(F.routes[F.trips[tp]['route_id']][1], op_o, links)]
        if full and db and db <= set().union(*(F.run_dates(tp) for tp in full)):
            drop.add(to); alias.append((full[0], to))
    if not drop: return 0, 0
    remove_trips(path, drop, alias)
    return len(drop), len(alias)


if __name__ == '__main__' and len(__import__('sys').argv) > 1 and __import__('sys').argv[1] == 'loose':
    import sys
    # dedup.py loose region.zip EXISTING_PREFIX[,…] NEW_PREFIX [any-operator] [existing-stays]
    print(apply_loose(sys.argv[2], sys.argv[3].split(','), sys.argv[4], any_operator='any-operator' in sys.argv[5:],
                      existing_stays='existing-stays' in sys.argv[5:]))
elif __name__ == '__main__' and len(__import__('sys').argv) > 1 and __import__('sys').argv[1] == 'apply':
    import sys
    # dedup.py apply region.zip PREFERRED_PREFIX OTHER_PREFIX[,OTHER…] [LINK_JSON]
    import json
    links = [tuple(x) for x in json.loads(sys.argv[5])] if len(sys.argv) > 5 else []
    print(apply(sys.argv[2], sys.argv[3], sys.argv[4].split(','), links=links))
elif __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--preferred', required=True); ap.add_argument('--other', required=True)
    ap.add_argument('--link', action='append', default=[], help='"preferred agency=other agency", * = any')
    ap.add_argument('--skip', help='trip-id prefix of OTHER that is the preferred source itself (e.g. hsl:)')
    ap.add_argument('--report', required=True); ap.add_argument('--from', dest='start')
    a = ap.parse_args()
    links = [tuple(x.split('=', 1)) for x in a.link]
    start = dt.date.fromisoformat(a.start) if a.start else None
    P, O, res = run(a.preferred, a.other, links, start, a.skip)
    report(P, O, res, a)
    print({k: len(v) for k, v in res.items()}, '→', a.report)
