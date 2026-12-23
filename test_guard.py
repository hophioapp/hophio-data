import copy, datetime as dt, os, sys, tempfile, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import guard
D = [dt.date(2026, 12, 24) + dt.timedelta(i) for i in range(7)]
A, B = ('HSL', '465', '700'), ('Korsisaari', '465', '3')
OLD = {'r1': {A: [9] * 7, B: [14] * 7, ('HSL', '1', '0'): [100] * 7}, 'r2': {('Small', '7', '3'): [5] * 7, ('Small', '8', '3'): [5] * 7}}


class T(unittest.TestCase):
    def see(self, change):
        n = copy.deepcopy(OLD); change(n); return [f[0] for f in guard.compare(n, OLD, D)]
    def test_same(self): self.assertEqual(self.see(lambda n: None), [])
    def test_line_gone(self): self.assertIn('line gone', self.see(lambda n: n['r2'].pop(('Small', '8', '3'))))
    def test_carrier_gone(self): self.assertIn('carrier gone', self.see(lambda n: n.update(r2={('X', '99', '3'): [10] * 7})))
    def test_half_the_runs(self):
        got = self.see(lambda n: n['r1'].update({('HSL', '1', '0'): [40] * 7})); self.assertIn('carrier fell', got); self.assertIn('region fell', got)
    def test_many_lines_at_once(self):
        old = {'oslo': {('Ruter', str(i), '3'): [9] * 7 for i in range(71)}, 'next': {('Ruter', 'n' + str(i), '3'): [9] * 7 for i in range(200)}}
        self.assertEqual(guard.compare({'oslo': {}, 'next': old['next']}, old, D)[0][0], 'many lines gone')
    # The other way round – looks alike and is fine:
    def test_runs_given_to_another_carrier(self): self.assertEqual(self.see(lambda n: (n['r1'].pop(A), n['r1'].update({B: [23] * 7}))), [])
    def test_carrier_renamed(self): self.assertEqual(self.see(lambda n: n.update(r2={('New name', '7', '3'): [5] * 7, ('New name', '8', '3'): [5] * 7})), ['renamed'])
    def test_moved_to_a_neighbour(self): self.assertNotIn('line gone', self.see(lambda n: n['r1'].update({('Small', '8', '3'): n['r2'].pop(('Small', '8', '3'))})))
    def test_two_odd_days(self): self.assertNotIn('line gone', [f[0] for f in guard.compare({'r': {}}, {'r': {('A', '5', '3'): [3, 3, 0, 0, 0, 0, 0]}}, D)])
    def test_reads_a_file(self):
        p = os.path.join(tempfile.mkdtemp(), 'a.zip')
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr('agency.txt', 'agency_id,agency_name\n1,Bus\n'); z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_long_name,route_type\nr,1,5,,3\n')
            z.writestr('trips.txt', 'route_id,service_id,trip_id\nr,wd,t1\nr,wd,t2\n'); z.writestr('calendar_dates.txt', 'service_id,date,exception_type\nwd,20261225,2\nwd,20261226,1\n')
            z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nwd,1,1,1,1,1,0,0,20261201,20261229\n')
        self.assertEqual(guard.runs(p, D), {('Bus', '5', '3'): [2, 0, 2, 0, 2, 2, 0]})


if __name__ == '__main__': unittest.main()
