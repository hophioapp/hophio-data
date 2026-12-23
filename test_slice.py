# slice.py drops stops with a wrong point (02.12 stop audit: Väse station at lat 5.96,
# Prästgatan at lon -0.62): they leave stops.txt and stop_times.txt, the trips they were on stay
# with the rest of their stops, and a trip left with one stop is dropped. Self-contained.
import io, unittest, zipfile, csv, os, subprocess, sys, tempfile, json

HERE = os.path.dirname(os.path.abspath(__file__))

def feed(path):
    stops = ('stop_id,stop_name,stop_lat,stop_lon\n'
             'A,Karlstad,59.38,13.50\nB,Kil,59.50,13.32\n'
             '9022050000287004,Väse station,5.957212,14.803992\n'
             '9022050047034001,Prästgatan,59.088137,-0.621839\n'
             'Z,Null island,0,0\n')
    st = 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
    for i, s in enumerate(['A', '9022050000287004', 'B']): st += f'T1,08:0{i}:00,08:0{i}:00,{s},{i + 1}\n'
    for i, s in enumerate(['A', '9022050047034001', 'Z']): st += f'T2,09:0{i}:00,09:0{i}:00,{s},{i + 1}\n'
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Stockholm\n')
        z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR1,A,1,3\n')
        z.writestr('trips.txt', 'route_id,service_id,trip_id\nR1,S,T1\nR1,S,T2\n')
        z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                                   'S,1,1,1,1,1,1,1,20261201,20261231\n')
        z.writestr('stops.txt', stops); z.writestr('stop_times.txt', st)

class SliceBadStops(unittest.TestCase):
    def test_bad_points_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'sweden3.zip'); feed(fz)
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Varmland'}, 'geometry': {'type': 'Polygon',
                       'coordinates': [[[11, 58], [15, 58], [15, 61], [11, 61], [11, 58]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'se', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            rows = lambda f: list(csv.DictReader(open(os.path.join(out, 'Varmland', f), encoding='utf-8')))
            self.assertEqual(sorted(r['stop_id'] for r in rows('stops.txt')), ['sweden3:A', 'sweden3:B'])
            self.assertEqual([(r['trip_id'], r['stop_id']) for r in rows('stop_times.txt')],
                             [('sweden3:T1', 'sweden3:A'), ('sweden3:T1', 'sweden3:B')])
            self.assertEqual([r['trip_id'] for r in rows('trips.txt')], ['sweden3:T1'])

    def test_a_bus_marked_as_a_taxi(self):
        # 306: 3 ordinary runs, 1 ordered – a bus. 9: all ordered. 8: nothing marked, so nobody knows. 7: more ordered than not.
        runs = {'306': '0002', '9': '22', '8': '00', '7': '0222', '1': '02'}
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'sweden3.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Stockholm\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\n' + ''.join(f"R{l},A,{l},{700 if l == '1' else 1501}\n" for l in runs))
                z.writestr('trips.txt', 'route_id,service_id,trip_id\n' + ''.join(f'R{l},S,{l}-{i}\n' for l, p in runs.items() for i in range(len(p))))
                z.writestr('calendar_dates.txt', 'service_id,date,exception_type\nS,20261215,1\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\nA,Karlstad,59.38,13.50\nB,Kil,59.50,13.32\n')
                z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type\n' + ''.join(
                    f'{l}-{i},0{i + 5}:00:00,0{i + 5}:00:00,A,1,{k}\n{l}-{i},0{i + 5}:30:00,0{i + 5}:30:00,B,2,1\n' for l, p in runs.items() for i, k in enumerate(p)))
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Varmland'}, 'geometry': {'type': 'Polygon', 'coordinates': [[[11, 58], [15, 58], [15, 61], [11, 61], [11, 58]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'se', geo, 'n', out, fz], check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            rows = lambda f: list(csv.DictReader(open(os.path.join(out, 'Varmland', f), encoding='utf-8')))
            self.assertEqual(sorted((r['route_short_name'], r['route_type']) for r in rows('routes.txt')), [('1', '700'), ('306', '700')])
            self.assertEqual(len(rows('trips.txt')), 6)
            sys.path.insert(0, HERE); import coverage, datetime
            self.assertEqual(sorted(coverage.on_call_plain(fz, 14, datetime.date(2026, 12, 14))), [['X', '306', 3, 1], ['X', '7', 1, 3], ['X', '8', 2, 0]])

    def test_a_pier_in_the_sea_belongs_to_the_nearest_shore(self):
        # 19.12 (Nordland: 581 ferry runs lay in Trøndelag's file): a stop outside every border went to the
        # region whose middle was nearer, and for a region of many islands the middle was its last one's.
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'entur.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Oslo\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR1,A,171,1004\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id\nR1,S,T1\n')
                z.writestr('calendar_dates.txt', 'service_id,date,exception_type\nS,20261215,1\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\nP,Herøy,65.97,11.95\nQ,Søvik,65.93,11.97\n')
                z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\nT1,08:00:00,08:00:00,P,1\nT1,08:30:00,08:30:00,Q,2\n')
            box = lambda a, b, c, e: [[[a, b], [c, b], [c, e], [a, e], [a, b]]]
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [
                {'properties': {'n': 'Nordland'}, 'geometry': {'type': 'MultiPolygon', 'coordinates': [box(12, 65, 18, 69), box(15, 69, 15.1, 69.1)]}},
                {'properties': {'n': 'Trondelag'}, 'geometry': {'type': 'MultiPolygon', 'coordinates': [box(9, 62.5, 13, 64.9), box(11, 64.95, 11.1, 65)]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'no', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            self.assertTrue(os.path.exists(os.path.join(out, 'Nordland.zip')), os.listdir(out))

    def test_a_run_of_oslo_and_akershus_is_in_the_file_both_load(self):
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'entur.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Oslo\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR1,A,140,704\nR2,A,31,704\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id\nR1,S,BOTH\nR2,S,OWN\n')
                z.writestr('calendar_dates.txt', 'service_id,date,exception_type\nS,20261215,1\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\nP,P,59.9,10.7\nQ,Q,59.9,10.72\nB,B,59.9,10.5\n')
                z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n' + ''.join(
                    f'{t},08:0{i}:00,08:0{i}:00,{s},{i}\n' for t, q in (('BOTH', 'PQB'), ('OWN', 'PQ')) for i, s in enumerate(q)))
            box = lambda a, b, c, e: [[[a, b], [c, b], [c, e], [a, e], [a, b]]]
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': n}, 'geometry': {'type': 'Polygon', 'coordinates': b}}
                                    for n, b in (('Oslo', box(10.6, 59.8, 10.9, 60)), ('Akershus', box(10.2, 59.8, 10.6, 60)))]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'no', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            trips = lambda b: [r['trip_id'] for r in csv.DictReader(io.TextIOWrapper(zipfile.ZipFile(os.path.join(out, b + '.zip')).open('trips.txt')))]
            self.assertEqual(trips('no_shared'), ['entur:BOTH']); self.assertEqual(trips('Oslo'), ['entur:OWN'])

    def test_long_sailing_split(self):
        # 16.12: Bergen – Kirkenes, four days in one run. Every call must be there on its own day.
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'entur.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Oslo\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR1,A,HUR,1002\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id,trip_headsign\nR1,S,T1,D\n')
                z.writestr('calendar_dates.txt', 'service_id,date,exception_type\nS,20261215,1\nS,20261218,1\nS,20261201,1\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\n' + ''.join(f'{c},{c},{60 + i},{8 + i}\n' for i, c in enumerate('ABCDEF')))
                calls = [('A', '20:30:00', '20:30:00'), ('B', '27:00:00', '27:15:00'), ('C', '33:45:00', '44:00:00'),
                         ('D', '57:45:00', '60:45:00'), ('E', '83:00:00', '83:30:00'), ('F', '90:00:00', '90:00:00')]
                z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n' +
                           ''.join(f'T1,{a},{b},{s},{i + 1}\n' for i, (s, a, b) in enumerate(calls)))
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Nord'}, 'geometry': {'type': 'Polygon',
                       'coordinates': [[[3, 57], [20, 57], [20, 70], [3, 70], [3, 57]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'no', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261216', 'DAYS': '30'})
            rows = lambda f: list(csv.DictReader(open(os.path.join(out, 'no_intercity', f), encoding='utf-8')))
            import datetime as dt
            days = {}
            for r in rows('calendar_dates.txt'): days.setdefault(r['service_id'], []).append(dt.datetime.strptime(r['date'], '%Y%m%d'))
            svc = {r['trip_id']: r['service_id'] for r in rows('trips.txt')}
            # 17.12: past the town of its sign (D) the ship sails to F – and says so.
            first_call = {}
            for r in rows('stop_times.txt'): first_call.setdefault(r['trip_id'], r['stop_id'][-1])
            for r in rows('trips.txt'): self.assertEqual(r['trip_headsign'], 'F' if first_call[r['trip_id']] >= 'D' else 'D')
            last = {}
            for r in rows('stop_times.txt'): last[r['trip_id']] = max(last.get(r['trip_id'], 0), int(r['stop_sequence']))
            got = set()
            for r in rows('stop_times.txt'):
                h, m, _ = map(int, r['departure_time'].split(':'))
                self.assertLess(h, 72)
                self.assertLess(int(r['arrival_time'].split(':')[0]), 48)
                if int(r['stop_sequence']) < last[r['trip_id']]:
                    for x in days[svc[r['trip_id']]]: got.add((r['stop_id'][-1], x + dt.timedelta(hours=h, minutes=m)))
            want = set()
            for start in (dt.datetime(2026, 12, 15), dt.datetime(2026, 12, 18)):
                for s, _, b in calls[:-1]:
                    h, m, _ = map(int, b.split(':')); want.add((s, start + dt.timedelta(hours=h, minutes=m)))
            first = dt.datetime(2026, 12, 16)   # what left before the window is not needed
            self.assertEqual({g for g in got if g[1] >= first + dt.timedelta(days=1)}, {w for w in want if w[1] >= first + dt.timedelta(days=1)})

    def test_station_far_from_quays_moved(self):
        # 04.12: Prästgatan's station sat in Norway (lon 7.61) while its quay is in Dalarna.
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'sweden3.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Stockholm\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR1,A,1,3\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id\nR1,S,T1\n')
                z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                                           'S,1,1,1,1,1,1,1,20261201,20261231\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n'
                                        'P,Prästgatan,59.883990,7.614356,1,\nQ,Prästgatan,60.145157,14.161113,0,P\n'
                                        'K,Kil,59.50,13.32,1,\nK1,Kil,59.501,13.321,0,K\n')
                z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
                                             'T1,08:00:00,08:00:00,Q,1\nT1,08:10:00,08:10:00,K1,2\n')
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Varmland'}, 'geometry': {'type': 'Polygon',
                       'coordinates': [[[11, 58], [15, 58], [15, 61], [11, 61], [11, 58]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'se', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            st = {r['stop_id']: r for r in csv.DictReader(open(os.path.join(out, 'Varmland', 'stops.txt'), encoding='utf-8'))}
            self.assertEqual((st['sweden3:P']['stop_lat'], st['sweden3:P']['stop_lon']), ('60.145157', '14.161113'))
            self.assertEqual((st['sweden3:K']['stop_lat'], st['sweden3:K']['stop_lon']), ('59.50', '13.32'))

    def run_stops(self, stops, st):
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'sweden3.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Stockholm\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR1,A,1,3\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id\nR1,S,T1\n')
                z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                                           'S,1,1,1,1,1,1,1,20261201,20261231\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n' + stops)
                z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n' +
                           ''.join(f'T1,08:0{i}:00,08:0{i}:00,{s},{i + 1}\n' for i, s in enumerate(st)))
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Varmland'}, 'geometry': {'type': 'Polygon',
                       'coordinates': [[[11, 58], [15, 58], [15, 61], [11, 61], [11, 58]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'se', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            return {r['stop_id']: (r['stop_lat'], r['stop_lon']) for r in csv.DictReader(open(os.path.join(out, 'Varmland', 'stops.txt'), encoding='utf-8'))}

    def test_diagonal_offset_moved(self):
        # 1.7 km north and 1.7 km east (2.4 km in all) – a box test on each axis alone would miss it.
        st = self.run_stops('P,X,60.015,14.031,1,\nQ,X,60.000,14.000,0,P\nK,Kil,59.50,13.32,0,\n', ['Q', 'K'])
        self.assertEqual(st['sweden3:P'], ('60.000000', '14.000000'))

    def test_scattered_quays_leave_station(self):
        # One quay 5 km from the other: no single place – the station is not moved.
        st = self.run_stops('P,X,60.10,14.00,1,\nQ1,X,60.00,14.00,0,P\nQ2,X,60.045,14.00,0,P\n', ['Q1', 'Q2'])
        self.assertEqual(st['sweden3:P'], ('60.10', '14.00'))

    def test_stop_not_station_untouched(self):
        # A quay with a parent far away is a quay: never moved itself; a station with no point stays empty.
        st = self.run_stops('P,X,,,1,\nQ,X,60.00,14.00,0,P\nK,Kil,59.50,13.32,0,\n', ['Q', 'K'])
        self.assertEqual(st['sweden3:Q'], ('60.00', '14.00')); self.assertEqual(st['sweden3:P'], ('', ''))

    def run_two_regions(self, stops, st):
        # Two region polygons (west / east of lon 14) – the same station used by trips in both.
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'sweden3.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Stockholm\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR1,A,1,3\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id\n' + ''.join(f'R1,S,T{i}\n' for i in range(len(st))))
                z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                                           'S,1,1,1,1,1,1,1,20261201,20261231\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n' + stops)
                z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n' +
                           ''.join(f'T{t},08:0{i}:00,08:0{i}:00,{s},{i + 1}\n' for t, ss in enumerate(st) for i, s in enumerate(ss)))
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'West'}, 'geometry': {'type': 'Polygon', 'coordinates': [[[11, 58], [14, 58], [14, 61], [11, 61], [11, 58]]]}},
                                    {'properties': {'n': 'East'}, 'geometry': {'type': 'Polygon', 'coordinates': [[[14, 58], [17, 58], [17, 61], [14, 61], [14, 58]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'se', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            res = {}
            for reg in ('West', 'East'):
                f = os.path.join(out, reg, 'stops.txt')
                if os.path.exists(f):
                    res[reg] = {r['stop_id']: (r['stop_lat'], r['stop_lon']) for r in csv.DictReader(open(f, encoding='utf-8'))}
            audit = list(csv.DictReader(open(os.path.join(out, '_audit', 'station_audit.csv'), encoding='utf-8')))
            return res, audit

    def test_same_station_same_point_in_every_region(self):
        # Station P (far off) has quay Q1 used by a West trip and quay Q2 used by an East trip: before,
        # each region moved it to the middle of ITS quays only – two different points for one id.
        stops = 'P,X,59.50,15.50,1,\nQ1,X,59.9995,13.999,0,P\nQ2,X,60.0005,14.001,0,P\nW,W,59.5,12.0,0,\nE,E,59.5,16.5,0,\n'
        res, audit = self.run_two_regions(stops, [['W', 'Q1'], ['E', 'Q2']])
        self.assertEqual(res['West']['sweden3:P'], res['East']['sweden3:P'])
        self.assertEqual(res['West']['sweden3:P'], ('60.000000', '14.000000'))
        self.assertEqual([a['case'] for a in audit], ['moved'])

    def test_no_quays_and_invalid_point_left_and_logged(self):
        # A station with no quay of its own stays; one with a broken point is logged, not moved.
        stops = 'P,X,,,1,\nQ,X,60.00,14.50,0,P\nN,Lone,60.2,14.6,1,\nM,M,60.1,14.6,0,N\nK,K,59.50,14.6,0,\n'
        res, audit = self.run_two_regions(stops, [['Q', 'K']])
        self.assertEqual(res['East']['sweden3:P'], ('', ''))
        self.assertIn('station_point_invalid', [a['case'] for a in audit])

class SliceLoopShape(unittest.TestCase):
    # 09.12: a loop line's shape (first point = last) was thinned to its two ends – 613 shapes in
    # Norway, 613 in Sweden, 145 in Finland drawn as a dot, and every live bus on them read "off its line".
    def test_loop_shape_keeps_its_way(self):
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'sweden3.zip')
            ring = [(59.38, 13.50), (59.39, 13.50), (59.39, 13.52), (59.38, 13.52), (59.38, 13.50)]
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Stockholm\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR1,A,1,3\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id,shape_id\nR1,S,T1,L\n')
                z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                                           'S,1,1,1,1,1,1,1,20261201,20261231\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\nA,Karlstad,59.38,13.50\nB,Far corner,59.39,13.52\n')
                z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
                           'T1,08:00:00,08:00:00,A,1\nT1,08:05:00,08:05:00,B,2\nT1,08:10:00,08:10:00,A,3\n')
                z.writestr('shapes.txt', 'shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n' +
                           ''.join(f'L,{la},{lo},{i}\n' for i, (la, lo) in enumerate(ring)))
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Varmland'}, 'geometry': {'type': 'Polygon',
                       'coordinates': [[[11, 58], [15, 58], [15, 61], [11, 61], [11, 58]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'se', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            pts = [(float(r['shape_pt_lat']), float(r['shape_pt_lon']))
                   for r in csv.DictReader(open(os.path.join(out, 'Varmland', 'shapes.txt'), encoding='utf-8'))]
            self.assertEqual(pts, ring)

if __name__ == '__main__':
    unittest.main()

class SliceHaparanda(unittest.TestCase):
    # 22.12: VR's Haparanda on Sweden's clock – that station alone; a bus terminal of the same town keeps its own.
    def test_only_haparanda_station(self):
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'vr.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\n10,VR,https://x,Europe/Helsinki\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nIC,10,IC 408,102\nB,10,70,3\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id\nIC,S,T1\nB,S,T2\n')
                z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                                           'S,1,1,1,1,1,1,1,20261201,20261231\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station,platform_code\n'
                                        'HPA,Haaparanta,65.8282,24.1302,1,,\nHPA_21,Haaparanta,65.8283,24.1299,0,HPA,21\n'
                                        'TOR_1,Tornio,65.8500,24.1800,0,,1\nKEM_1,Kemi,65.7365,24.5750,0,,1\n'
                                        'MKH,TornioHaparanda Matkakeskus,65.8430,24.1380,0,,\n')
                z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
                           'T1,21:45:00,21:45:00,HPA_21,0\nT1,21:52:00,21:52:00,TOR_1,1\nT1,22:20:00,22:20:00,KEM_1,2\n'
                           'T2,10:00:00,10:00:00,MKH,0\nT2,10:30:00,10:30:00,KEM_1,1\n')
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Lappi'}, 'geometry': {'type': 'Polygon',
                       'coordinates': [[[24.14, 65.6], [30, 65.6], [30, 70], [24.14, 70], [24.14, 65.6]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'fi', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            rows = lambda b: {r['stop_id'].split(':')[1]: r.get('stop_timezone') for r in csv.DictReader(open(os.path.join(out, b, 'stops.txt'), encoding='utf-8'))}
            self.assertEqual(rows('fi_trains'), {'HPA': 'Europe/Stockholm', 'HPA_21': 'Europe/Stockholm', 'TOR_1': '', 'KEM_1': ''})
            self.assertFalse(any(rows('Lappi').values()))   # the buses' file has no such column at all

class SliceFerriesAbroad(unittest.TestCase):
    # 06.12: ferries leaving Finland → fi_ferries (every coastal region of the four countries
    # loads it); Tallinn – Helsinki dropped (ferry-tallinn-helsinki has it); Turku – Nauvo stays.
    def test_ferries_abroad_bucket(self):
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'matka.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nV,Viking Line,https://x,Europe/Helsinki\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nSTO,V,Turku-Stockholm,4\nTLL,V,Helsinki-Tallinn,4\nNAU,V,Nauvo,4\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id\nSTO,S,T1\nTLL,S,T2\nNAU,S,T3\nNAU,S,T4\n')
                z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                                           'S,1,1,1,1,1,1,1,20261201,20261231\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon,stop_timezone\nTKU,Turku,60.435,22.22,Europe/Helsinki\n'
                                        'STH,Stockholm,59.35,18.12,Europe/Helsinki\n'
                                        'HEL,Helsinki,60.155,24.92,\nTAL,Tallinn,59.443,24.766,\nNA,Nauvo,60.19,21.91,\n'
                                        'GV,Grönvik,59.5744,22.3544,Europe/Helsinki\n')
                z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
                           'T1,08:00:00,08:00:00,TKU,1\nT1,18:00:00,18:00:00,STH,2\n'
                           'T2,08:00:00,08:00:00,HEL,1\nT2,10:00:00,10:00:00,TAL,2\n'
                           'T3,08:00:00,08:00:00,TKU,1\nT3,09:00:00,09:00:00,NA,2\n'
                           'T4,08:00:00,08:00:00,NA,1\nT4,09:00:00,09:00:00,GV,2\n')
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Finland'}, 'geometry': {'type': 'Polygon',
                       'coordinates': [[[20, 59.8], [31, 59.8], [31, 70], [20, 70], [20, 59.8]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'fi', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            trips = lambda b: [r['trip_id'] for r in csv.DictReader(open(os.path.join(out, b, 'trips.txt'), encoding='utf-8'))]
            self.assertEqual(trips('fi_ferries'), ['matka:T1', 'matka:T4'])
            self.assertEqual(trips('Finland'), ['matka:T3'])
            # 07.12: Stockholm on Stockholm's clock (Fintraffic writes Helsinki for it); Turku keeps its own.
            zones = {r['stop_id']: r['stop_timezone'] for r in csv.DictReader(open(os.path.join(out, 'fi_ferries', 'stops.txt'), encoding='utf-8'))}
            # Grönvik (Fintraffic's stray point in the sea, "abroad") is no Tallinn: it keeps Helsinki.
            self.assertEqual(zones, {'matka:TKU': 'Europe/Helsinki', 'matka:STH': 'Europe/Stockholm',
                                     'matka:NA': '', 'matka:GV': 'Europe/Helsinki'})

    def test_skerry_pier_off_the_generalised_border_stays_home(self):
        # 06.12: a pier 3 km off the (generalised) land polygon is still Finland – the
        # archipelago ferry stays in its region; Stockholm (far away) still goes abroad.
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'matka.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,Ålandstrafiken,https://x,Europe/Helsinki\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nSK,A,Skerry,4\nSTO,A,Mariehamn-Stockholm,4\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id\nSK,S,T1\nSTO,S,T2\n')
                z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                                           'S,1,1,1,1,1,1,1,20261201,20261231\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\nMH,Mariehamn,60.10,20.30\nSK,Skerry,60.10,19.95\nSTH,Stockholm,59.35,18.12\n')
                z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
                           'T1,08:00:00,08:00:00,MH,1\nT1,09:00:00,09:00:00,SK,2\n'
                           'T2,08:00:00,08:00:00,MH,1\nT2,14:00:00,14:00:00,STH,2\n')
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Ahvenanmaa'}, 'geometry': {'type': 'Polygon',
                       'coordinates': [[[20.0, 59.9], [20.6, 59.9], [20.6, 60.4], [20.0, 60.4], [20.0, 59.9]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'fi', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            trips = lambda b: [r['trip_id'] for r in csv.DictReader(open(os.path.join(out, b, 'trips.txt'), encoding='utf-8'))]
            self.assertEqual(trips('fi_ferries'), ['matka:T2'])
            self.assertEqual(trips('Ahvenanmaa'), ['matka:T1'])

class SliceTrainLines(unittest.TestCase):
    # 09.12 (Sergei, variant Б): Swedish train numbers fold into lines; the number stays on the trip.
    def test_train_numbers_fold_into_lines(self):
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'sweden3.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\n186,186,https://x,Europe/Stockholm\n'
                                         'SJ,SJ AB,https://x,Europe/Stockholm\nV,Vy Tåg AB,https://x,Europe/Stockholm\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_long_name,route_type\n'
                                         'P1,186,1757,Pågatåg,106\nP2,186,1554,Pågatåg,106\n'
                                         'O1,186,804,Ø Göteborg-Halmstad-Malmö-København,100\n'
                                         'S1,SJ,482,,101\nV1,V,30,Oslo-Kornsjø-Gøteborg,101\nB1,186,5,,3\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id\nP1,S,T1\nP2,S,T2\nO1,S,T3\nS1,S,T4\nV1,S,T5\nB1,S,T6\n')
                z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                                           'S,1,1,1,1,1,1,1,20261201,20261231\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\nA,Karlstad,59.38,13.50\nB,Kil,59.50,13.32\n')
                st = 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
                for t in ['T1', 'T2', 'T3', 'T4', 'T5', 'T6']: st += f'{t},08:00:00,08:00:00,A,1\n{t},08:10:00,08:10:00,B,2\n'
                z.writestr('stop_times.txt', st)
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Varmland'}, 'geometry': {'type': 'Polygon',
                       'coordinates': [[[11, 58], [15, 58], [15, 61], [11, 61], [11, 58]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'se', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            rows = lambda b, f: list(csv.DictReader(open(os.path.join(out, b, f), encoding='utf-8')))
            names = sorted(r['route_short_name'] for r in rows('se_trains', 'routes.txt'))
            self.assertEqual(names, sorted(['Pågatåg', 'Öresundståg', 'SJ', 'Vy']))
            trips = {r['trip_id']: r for r in rows('se_trains', 'trips.txt')}
            self.assertEqual(trips['sweden3:T1']['route_id'], trips['sweden3:T2']['route_id'])
            self.assertEqual(trips['sweden3:T1']['trip_short_name'], '1757')
            self.assertEqual(trips['sweden3:T4']['trip_short_name'], '482')
            self.assertEqual([r['route_short_name'] for r in rows('Varmland', 'routes.txt')], ['5'])   # buses untouched
