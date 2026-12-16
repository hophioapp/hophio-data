# Coverage (10.12): a line of the full official file counts as in the app by id, by number and
# kind after the duplicate merge, by one of its trips or its train number (se-trains), or as a ferry
# by its operator; flights, taxis on call and lines that do not run in the window are not asked for. python3 test_coverage.py
import datetime, json, os, subprocess, sys, tempfile, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import coverage as C

TODAY = datetime.date(2026, 12, 14)   # a Monday

def gtfs(path, agencies, routes, trips, calendar):
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('agency.txt', 'agency_id,agency_name\n' + ''.join(f'{a},{n}\n' for a, n in agencies))
        z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_long_name,route_type\n'
                   + ''.join(f'{r},{a},{s},{l},{t}\n' for r, a, s, l, t in routes))
        z.writestr('trips.txt', 'route_id,service_id,trip_id,trip_short_name\n'
                   + ''.join(f'{t[0]},{t[1]},{t[2] if len(t) > 2 else t[0] + "-t"},{t[3] if len(t) > 3 else ""}\n' for t in trips))
        z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                   + ''.join(f'{s},1,1,1,1,1,1,1,{a},{b}\n' for s, a, b in calendar))

class Coverage(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.app = os.path.join(self.d, 'app'); os.makedirs(self.app)
        self.ref = os.path.join(self.d, 'sweden3.zip')
        gtfs(self.ref, [('A', 'Bus Co'), ('F', 'Waxholmsbolaget Ferries'), ('P', 'Air Co')],
             [('kept', 'A', '1', '', 3), ('merged', 'A', '2', '', 3), ('gone', 'A', '3', '', 3),
              ('boat', 'F', '', 'Vaxholm', 4), ('fly', 'P', 'X1', '', 1100), ('old', 'A', '9', '', 3),
              ('taxi', 'A', '7', '', 1501), ('tr1', 'A', '101', '', 102), ('tr2', 'A', '102', '', 102)],
             [('kept', 'S'), ('merged', 'S'), ('gone', 'S'), ('boat', 'S'), ('fly', 'S'), ('old', 'OLD'),
              ('taxi', 'S'), ('tr1', 'S'), ('tr2', 'S')],
             [('S', '20261201', '20270601'), ('OLD', '20250101', '20250301')])
        gtfs(os.path.join(self.app, 'se-stockholm.zip'), [('A', 'Bus Co')],
             [('sweden3:kept', 'A', '1', '', 3), ('other:2', 'A', '2', '', 3)], [('sweden3:kept', 'S'), ('other:2', 'S')],
             [('S', '20261201', '20270601')])
        # se-trains: trains gathered into one line per operator; by trip id (tr1) or by train number (tr2)
        gtfs(os.path.join(self.app, 'se-trains.zip'), [('A', 'Bus Co')], [('sweden3:line:A', 'A', 'Rail Co', '', 102)],
             [('sweden3:line:A', 'S', 'sweden3:tr1-t'), ('sweden3:line:A', 'S', 'x:9', '102')],
             [('S', '20261201', '20270601')])
        gtfs(os.path.join(self.app, 'ferry-nordic.zip'), [('W', 'Waxholmsbolaget')], [('w1', 'W', '', 'Boat', 4)],
             [('w1', 'S')], [('S', '20261201', '20270601')])

    def test_only_the_missing_line(self):
        ref = C.routes_running(self.ref, 'sweden3:', 14, TODAY)
        self.assertEqual(sorted(ref), ['sweden3:boat', 'sweden3:gone', 'sweden3:kept', 'sweden3:merged',
                                     'sweden3:tr1', 'sweden3:tr2'])
        res = C.compare('se', ref, self.app)
        self.assertEqual((res['reference'], res['missing'], res['app_files']), (6, 1, 3))
        self.assertEqual(res['groups'], [{'agency': 'Bus Co', 'kind': 'bus', 'count': 1, 'lines': ['3']}])

    def test_a_folded_run_counts_by_its_alias(self):
        # 13.12 (Västtågen 13892, Arlanda Express): fold.py keeps one run and lists the others in
        # trip_aliases.txt – the line is there.
        ref = C.routes_running(self.ref, 'sweden3:', 14, TODAY)
        with zipfile.ZipFile(os.path.join(self.app, 'se-stockholm.zip'), 'a') as z:
            z.writestr('trip_aliases.txt', 'trip_id,alias_trip_id\nsweden3:kept,sweden3:gone-t\n')
        self.assertEqual(C.compare('se', ref, self.app)['missing'], 0)

    def test_says_what_the_missing_line_is(self):
        with zipfile.ZipFile(self.ref, 'a') as z:
            z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\na,Alby,59.2,17.8\nb,Nowhere,0,0\n')
            z.writestr('stop_times.txt', 'trip_id,stop_id,stop_sequence\ngone-t,b,2\ngone-t,a,1\nkept-t,a,1\n')
        ref = C.routes_running(self.ref, 'sweden3:', 14, TODAY)
        res = C.compare('se', ref, self.app)
        self.assertEqual(res['missing_routes'], ['sweden3:gone'])
        d = C.describe(self.ref, 'sweden3:', ref, set(res['missing_routes']), 14, TODAY)
        self.assertEqual(len(d), 1)
        self.assertEqual((d[0]['line'], d[0]['trip'], d[0]['from'], d[0]['to'], d[0]['stops'], d[0]['stops_without_place'], len(d[0]['days'])),
                         ('3', 'gone-t', 'Alby', 'Nowhere', 2, 1, 14))

    def test_refuses_an_empty_comparison(self):
        out = os.path.join(self.d, 'c.json')
        r = subprocess.run([sys.executable, '-I', C.__file__, 'se', os.path.join(self.d, 'none'), out, self.ref],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0); self.assertFalse(os.path.exists(out))

    def test_writes_the_report(self):
        out = os.path.join(self.d, 'c.json')
        subprocess.run([sys.executable, '-I', C.__file__, 'se', self.app, out, self.ref, '--days', '400'], check=True, capture_output=True)
        r = json.load(open(out))
        self.assertEqual((r['country'], r['days']), ('se', 400)); self.assertIn('at', r)
        self.assertEqual(r['on_call'], [['Bus Co', '7', '', 1]])

if __name__ == '__main__':
    unittest.main()
