"""dedup.apply on a tiny region zip: python3 -I Tools/data-server/test_dedup.py"""
import csv, io, os, sys, tempfile, zipfile, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dedup

D = dt.date(2026, 12, 10)


def make(path, trips):
    """trips: id → (route short name, [(lat, lon, 'HH:MM')], service)"""
    stops, st, tr, routes = {}, [], [], set()
    for tid, (name, pts, svc) in trips.items():
        routes.add(name)
        tr.append([f'r{name}', svc, tid])
        for i, (la, lo, hm) in enumerate(pts):
            sid = f'{la:.5f}_{lo:.5f}'; stops[sid] = (la, lo)
            st.append([tid, hm + ':00', hm + ':00', sid, i + 1])
    def w(z, name, head, rows):
        b = io.StringIO(); x = csv.writer(b); x.writerow(head); x.writerows(rows); z.writestr(name, b.getvalue())
    with zipfile.ZipFile(path, 'w') as z:
        w(z, 'agency.txt', ['agency_id', 'agency_name'], [['a', 'A']])
        w(z, 'routes.txt', ['route_id', 'agency_id', 'route_short_name', 'route_type'], [[f'r{n}', 'a', n, '3'] for n in routes])
        w(z, 'trips.txt', ['route_id', 'service_id', 'trip_id'], tr)
        w(z, 'stops.txt', ['stop_id', 'stop_name', 'stop_lat', 'stop_lon'], [[k, k, v[0], v[1]] for k, v in stops.items()])
        w(z, 'stop_times.txt', ['trip_id', 'arrival_time', 'departure_time', 'stop_id', 'stop_sequence'], st)
        w(z, 'calendar.txt', ['service_id', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday', 'start_date', 'end_date'],
          [['all', 1, 1, 1, 1, 1, 1, 1, '20261201', '20270201'], ['wd', 1, 1, 1, 1, 1, 0, 0, '20261201', '20270201']])


def line(n, t0, lat0=60.2, step=0.01):
    return [(lat0 + i * step, 25.0, f'{(t0 + 3 * i) // 60:02d}:{(t0 + 3 * i) % 60:02d}') for i in range(n)]


def main():
    d = tempfile.mkdtemp(); p = os.path.join(d, 'r.zip')
    full = line(10, 6 * 60 + 50)
    make(p, {
        'matka:full': ('999', full, 'all'),                       # the whole bus to Porvoo
        'hsl:stretch': ('999', full[:6], 'wd'),                   # HSL's part of it, weekdays ⊂ all days
        'hsl:stretch-more-days': ('999', line(6, 9 * 60), 'all'), # no full run at 9:00 → stays
        'matka:other': ('999', line(10, 9 * 60 + 30), 'all'),     # different time → stays
        'hsl:own': ('550', line(8, 7 * 60), 'all'),                # another line → stays
        'matka:dup': ('550', line(8, 7 * 60), 'wd'),               # exact copy of hsl:own, fewer days → goes
    })
    dropped, aliases = dedup.apply(p, 'hsl:', ['matka:'], start=D)
    z = zipfile.ZipFile(p)
    left = {r['trip_id'] for r in csv.DictReader(io.TextIOWrapper(z.open('trips.txt')))}
    al = {(r['trip_id'], r['alias_trip_id']) for r in csv.DictReader(io.TextIOWrapper(z.open('trip_aliases.txt')))}
    st = {r['trip_id'] for r in csv.DictReader(io.TextIOWrapper(z.open('stop_times.txt')))}
    assert left == {'matka:full', 'hsl:stretch-more-days', 'matka:other', 'hsl:own'}, left
    assert st == left, st
    assert al == {('matka:full', 'hsl:stretch'), ('hsl:own', 'matka:dup')}, al
    assert (dropped, aliases) == (2, 2)
    # 16.12 (VARELY): a city file shows only its zone, with other minutes; same operator.
    late = lambda pts, m: [(a, o, f'{(int(t[:2]) * 60 + int(t[3:]) + m) // 60:02d}:{(int(t[3:]) + m) % 60:02d}') for a, o, t in pts]
    make(p, {
        'waltti:part': ('301', late(full[:6], 4), 'wd'),          # a stretch of varely:full, 4 min off → goes
        'matka:varely:full': ('301', full, 'all'),
        'matka:same': ('120', line(10, 8 * 60), 'all'),           # equal length → the existing one stays
        'matka:varely:same': ('120', late(line(10, 8 * 60), 2), 'wd'),
        'matka:few': ('125', line(10, 11 * 60), 'wd'),            # equal, weekdays → the new one keeps the weekends
        'matka:varely:more': ('125', line(10, 11 * 60), 'all'),
        'matka:later': ('301', late(full, 30), 'all'),            # the next departure → stays
        'matka:back': ('301', [(a, o, t) for (a, o, _), (_, _, t) in zip(reversed(full), full)], 'all'),  # other way → stays
    })
    assert dedup.apply_loose(p, ['waltti:', 'matka:'], 'matka:varely:', start=D) == (1, 1, 1)
    left = {r['trip_id'] for r in csv.DictReader(io.TextIOWrapper(zipfile.ZipFile(p).open('trips.txt')))}
    assert left == {'matka:varely:full', 'matka:same', 'matka:few', 'matka:varely:more', 'matka:later', 'matka:back'}, left
    f = dedup.Feed(p, start=D)
    assert not f.run_dates('matka:few') & f.run_dates('matka:varely:more')
    assert len(f.run_dates('matka:varely:more')) == 8 and {d.weekday() for d in f.run_dates('matka:varely:more')} == {5, 6}
    two_names()
    print('ok')


def two_names():
    """16.12: Ingves & Svanbäck is "INGSVA" in its own file – another operator by name, the same bus."""
    import tempfile
    D = dt.date(2026, 12, 16); full = [(60 + i / 100, 22.0, 28800 + i * 300) for i in range(6)]
    for any_op, want in ((False, (0, 0, 0)), (True, (0, 1, 0))):
        p = os.path.join(tempfile.mkdtemp(), 'r.zip')
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr('agency.txt', 'agency_id,agency_name\na,Ingves & Svanbäck Ab Oy\nb,INGSVA\n')
            z.writestr('routes.txt', 'route_id,agency_id,route_short_name\nmatka:r,a,322A\nmatka:ingves:r,b,322\n')
            z.writestr('calendar_dates.txt', 'service_id,date,exception_type\ns,20261217,1\n')
            z.writestr('trips.txt', 'route_id,service_id,trip_id\nmatka:r,s,matka:1\nmatka:ingves:r,s,matka:ingves:1\n')
            z.writestr('stops.txt', 'stop_id,stop_lat,stop_lon\n' + ''.join(f's{i},{a},{o}\n' for i, (a, o, _) in enumerate(full)))
            hms = lambda t: f'{t // 3600:02}:{t // 60 % 60:02}:00'
            z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n' + ''.join(
                f'{t},{hms(x)},{hms(x)},s{i},{i}\n' for t in ('matka:1', 'matka:ingves:1') for i, (_, _, x) in enumerate(full)))
        got = dedup.apply_loose(p, ['matka:'], 'matka:ingves:', start=D, any_operator=any_op)
        assert got == want, (any_op, got)


if __name__ == '__main__':
    main()
