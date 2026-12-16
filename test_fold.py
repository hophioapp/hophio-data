# fold.py keeps every departure (independent audit T02/T03, 02.12): a raw feed with 12 trips –
# the same run on 5 calendars (weekdays, Saturday, a holiday added, a day removed), a run with a
# different time, a run with a pickup ban – folded, then expanded again by trip_aliases.txt: the
# set of (date, route, stop, arrival, departure, pickup, drop-off) is exactly the raw one, and
# every raw trip id still finds its run. Self-contained: no downloads, no cache.
import unittest, zipfile, io, csv, os, sys, subprocess, tempfile, datetime, collections

HERE = os.path.dirname(os.path.abspath(__file__))

def raw(path):
    cal = 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
    cal += 'WD,1,1,1,1,1,0,0,20261201,20261231\nSA,0,0,0,0,0,1,0,20261201,20261231\nSU,0,0,0,0,0,0,1,20261201,20261231\n'
    cal += 'NEVER,0,0,0,0,0,0,0,20261201,20261231\n'
    cd = 'service_id,date,exception_type\nHOL,20261226,1\nWD,20261224,2\nXTRA,20261227,1\n'
    trips = 'route_id,service_id,trip_id,direction_id,trip_headsign\n'
    st = 'trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type,drop_off_type\n'
    def run(tid, svc, t0, ban=''):
        nonlocal trips, st
        trips += f'R1,{svc},{tid},0,Centre\n'
        for i, s in enumerate('ABC'):
            h, m = divmod(t0 + i * 5, 60)
            st += f'{tid},{h:02d}:{m:02d}:00,{h:02d}:{m:02d}:00,{s},{i + 1},{ban if i == 0 else ""},\n'
    for k, svc in enumerate(['WD', 'SA', 'SU', 'HOL', 'XTRA']): run(f'r8_{k}', svc, 8 * 60)        # one run, 5 calendars
    for k, svc in enumerate(['WD', 'SA', 'SU']): run(f'r9_{k}', svc, 9 * 60)                       # another run, 3 calendars
    run('r10', 'WD', 10 * 60); run('r10b', 'WD', 10 * 60 + 1)                                      # different times: kept apart
    run('r11', 'WD', 11 * 60); run('r11ban', 'SA', 11 * 60, ban='1')                              # pickup ban differs: kept apart
    run('r12', 'NEVER', 12 * 60)                                                                   # no day at all (16.12)
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Helsinki\n')
        z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR1,A,1,3\n')
        z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\nA,A,60.1,24.9\nB,B,60.11,24.91\nC,C,60.12,24.92\n')
        z.writestr('calendar.txt', cal); z.writestr('calendar_dates.txt', cd)
        z.writestr('trips.txt', trips); z.writestr('stop_times.txt', st)

def read(path, n):
    z = zipfile.ZipFile(path)
    return list(csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8'))) if n in z.namelist() else []

def days(path):
    out = collections.defaultdict(set)
    for r in read(path, 'calendar.txt'):
        a = datetime.datetime.strptime(r['start_date'], '%Y%m%d').date(); b = datetime.datetime.strptime(r['end_date'], '%Y%m%d').date()
        wd = [r[k] == '1' for k in ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')]
        d = a
        while d <= b:
            if wd[d.weekday()]: out[r['service_id']].add(d.strftime('%Y%m%d'))
            d += datetime.timedelta(days=1)
    for r in read(path, 'calendar_dates.txt'):
        (out[r['service_id']].add if r['exception_type'] == '1' else out[r['service_id']].discard)(r['date'])
    return out

def effective(path):
    """{(date, route, stop, arr, dep, pickup, dropoff)} – what a person can ride."""
    ds = days(path); trips = {t['trip_id']: t for t in read(path, 'trips.txt')}
    out = set()
    for r in read(path, 'stop_times.txt'):
        t = trips[r['trip_id']]
        for d in ds[t['service_id']]:
            out.add((d, t['route_id'], r['stop_id'], r['arrival_time'], r['departure_time'], r.get('pickup_type') or '', r.get('drop_off_type') or ''))
    return out

class Fold(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.raw = os.path.join(self.d, 'raw.zip'); self.out = os.path.join(self.d, 'out.zip')
        raw(self.raw)
        subprocess.run([sys.executable, '-I', os.path.join(HERE, 'fold.py'), self.raw, self.out], check=True, capture_output=True)

    def test_every_departure_is_kept(self):
        self.assertEqual(effective(self.out), effective(self.raw))

    def test_folded_and_counted(self):
        kept = {t['trip_id'] for t in read(self.out, 'trips.txt')}
        aliases = {r['alias_trip_id']: r['trip_id'] for r in read(self.out, 'trip_aliases.txt')}
        self.assertEqual(len(kept), 6, kept)                 # r8, r9, r10, r10b, r11, r11ban
        self.assertEqual(len(kept) + len(aliases), 12, 'kept + folded = raw trips (FeedSanity counts both)')
        for t in [r['trip_id'] for r in read(self.raw, 'trips.txt')]:
            self.assertEqual(t in kept or aliases.get(t) in kept, t != 'r12', f'{t}: only the run without a day goes')

    def test_ban_and_time_differences_never_folded(self):
        kept = {t['trip_id'] for t in read(self.out, 'trips.txt')}
        self.assertTrue({'r10', 'r10b', 'r11', 'r11ban'} <= kept)

    def test_removed_day_stays_removed(self):
        raw_days = {e[0] for e in effective(self.raw) if e[3] == '09:00:00'}
        out_days = {e[0] for e in effective(self.out) if e[3] == '09:00:00'}
        self.assertNotIn('20261224', raw_days); self.assertNotIn('20261224', out_days)

if __name__ == '__main__':
    unittest.main()


class TrainNumbers(unittest.TestCase):
    def test_different_train_numbers_never_folded(self):
        # 13.12 (Västtågen 13892 / 13846): same stops and times, different train number → two runs.
        d = tempfile.mkdtemp(); src = os.path.join(d, 'in.zip'); dst = os.path.join(d, 'out.zip')
        with zipfile.ZipFile(src, 'w') as z:
            z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Stockholm\n')
            z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR,A,T,2\n')
            z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\nA,A,57.1,12.2\nB,B,57.7,12.9\n')
            z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nWD,1,1,1,1,1,0,0,20261201,20261231\nWE,0,0,0,0,0,1,1,20261201,20261231\n')
            z.writestr('trips.txt', 'route_id,service_id,trip_id,trip_short_name\nR,WD,t1,13846\nR,WE,t2,13892\n')
            z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
                       't1,08:00:00,08:00:00,A,1\nt1,09:00:00,09:00:00,B,2\nt2,08:00:00,08:00:00,A,1\nt2,09:00:00,09:00:00,B,2\n')
        subprocess.run([sys.executable, '-I', os.path.join(HERE, 'fold.py'), src, dst], check=True, capture_output=True)
        with zipfile.ZipFile(dst) as z:
            nums = sorted(r['trip_short_name'] for r in csv.DictReader(io.TextIOWrapper(z.open('trips.txt'), 'utf-8-sig')))
        self.assertEqual(nums, ['13846', '13892'])
