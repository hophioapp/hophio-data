import math
# seashapes.py on a model archipelago: a ferry Pier A → B → C, an OSM lane bending round an island
# from A to C through B; another lane elsewhere. Hops follow the lane; a hop with no lane stays straight.
import unittest, zipfile, io, csv, os, tempfile
import seashapes as S

A, B, C, D = (59.40, 18.30), (59.42, 18.36), (59.40, 18.42), (59.60, 18.90)
LANE = [A, (59.43, 18.31), (59.44, 18.34), B, (59.44, 18.39), (59.43, 18.41), C]

def gtfs(path, with_d=False):
    files = {
        'agency.txt': 'agency_id,agency_name,agency_url,agency_timezone\nW,Waxholmsbolaget,https://x,Europe/Stockholm\n',
        'routes.txt': 'route_id,agency_id,route_short_name,route_type\nF,W,1,1000\nB,W,2,700\n',
        'stops.txt': 'stop_id,stop_name,stop_lat,stop_lon\n' + ''.join(f'{n},{n},{p[0]},{p[1]}\n' for n, p in zip('ABCD', (A, B, C, D))),
        'trips.txt': 'route_id,service_id,trip_id,shape_id\nF,S,t1,\nF,S,t2,\nB,S,bus,\n' + ('F,S,t3,\n' if with_d else ''),
        'stop_times.txt': 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
            't1,08:00:00,08:00:00,A,1\nt1,08:10:00,08:10:00,B,2\nt1,08:20:00,08:20:00,C,3\n'
            't2,09:00:00,09:00:00,A,1\nt2,09:10:00,09:10:00,B,2\nt2,09:20:00,09:20:00,C,3\n'
            'bus,08:00:00,08:00:00,A,1\nbus,08:10:00,08:10:00,C,2\n'
            + ('t3,10:00:00,10:00:00,C,1\nt3,10:30:00,10:30:00,D,2\n' if with_d else ''),
        'calendar_dates.txt': 'service_id,date,exception_type\nS,20261203,1\n',
    }
    with zipfile.ZipFile(path, 'w') as z:
        for n, t in files.items(): z.writestr(n, t)

def read(path, name):
    return list(csv.DictReader(io.TextIOWrapper(zipfile.ZipFile(path).open(name), 'utf-8')))

def near(p, line):
    """The line passes p: its corners are rounded, so within 80 m (19.12)."""
    return any(S.dist(p, q) < 80 for q in line)

class Corners(unittest.TestCase):
    def test_a_ship_turns_in_a_curve_but_not_at_a_pier(self):
        line = [(59.32432, 18.09195), (59.31976, 18.09638), (59.31843, 18.11253), (59.31523, 18.11105)]
        out = S.rounded(line, [line[0], line[-1]])
        def turns(l):
            for a, b, c in zip(l, l[1:], l[2:]):
                k = math.cos(math.radians(b[0])); u = (b[0]-a[0], (b[1]-a[1])*k); v = (c[0]-b[0], (c[1]-b[1])*k)
                yield math.degrees(math.acos(max(-1, min(1, (u[0]*v[0]+u[1]*v[1])/math.hypot(*u)/math.hypot(*v)))))
        self.assertGreater(max(turns(line)), 80); self.assertLess(max(turns(out)), 30)
        self.assertEqual((out[0], out[-1]), (line[0], line[-1]))
        self.assertEqual(S.rounded(line, line), line, 'a pier on the corner: nothing cut')


class SeaShapes(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(); self.z = os.path.join(self.dir, 'r.zip')

    def test_hops_follow_the_lane(self):
        gtfs(self.z)
        m, h = S.rewrite(self.z, S.Lanes([LANE]))
        self.assertEqual((m, h), (2, 2))
        trips = {t['trip_id']: t for t in read(self.z, 'trips.txt')}
        self.assertTrue(trips['t1']['shape_id'].startswith('sea_'))
        self.assertEqual(trips['t1']['shape_id'], trips['t2']['shape_id'], 'one shape per stop sequence')
        self.assertEqual(trips['bus']['shape_id'], '', 'buses untouched')
        pts = [(float(r['shape_pt_lat']), float(r['shape_pt_lon'])) for r in read(self.z, 'shapes.txt')]
        self.assertTrue(near((59.44, 18.34), pts), 'the bend round the island is in the line')
        self.assertGreater(len(pts), 6)

    def test_trip_with_a_hop_off_the_lanes_gets_no_made_up_shape(self):
        gtfs(self.z, with_d=True)
        m, h = S.rewrite(self.z, S.Lanes([LANE]))
        self.assertEqual(h, 3); self.assertEqual(m, 2)
        t3 = next(t for t in read(self.z, 'trips.txt') if t['trip_id'] == 't3')
        self.assertEqual(t3['shape_id'], '', 'C → D has no lane: no shape pretends to be the corridor')

    def test_without_lanes_no_trip_gets_a_shape(self):
        gtfs(self.z)
        S.rewrite(self.z, S.Lanes([]))
        self.assertTrue(all(t['shape_id'] == '' for t in read(self.z, 'trips.txt')))
        self.assertFalse([r for r in read(self.z, 'shapes.txt') if r['shape_id'].startswith('sea_')])

    def test_running_twice_changes_nothing_more(self):
        gtfs(self.z)
        S.rewrite(self.z, S.Lanes([LANE])); first = read(self.z, 'trips.txt')
        S.rewrite(self.z, S.Lanes([LANE])); self.assertEqual(read(self.z, 'trips.txt'), first)

class OperatorShapes(unittest.TestCase):
    def test_operator_shape_replaced_only_when_every_hop_is_on_a_lane(self):
        d = tempfile.mkdtemp(); z = os.path.join(d, 'r.zip'); gtfs(z, with_d=True)
        # Give every ferry trip an operator shape first.
        zz = zipfile.ZipFile(z); files = {n: zz.read(n).decode() for n in zz.namelist()}; zz.close()
        files['trips.txt'] = files['trips.txt'].replace('F,S,t1,', 'F,S,t1,op').replace('F,S,t2,', 'F,S,t2,op').replace('F,S,t3,', 'F,S,t3,op2')
        files['shapes.txt'] = 'shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\nop,59.4,18.3,0\nop,59.4,18.42,1\nop2,59.4,18.42,0\nop2,59.6,18.9,1\n'
        with zipfile.ZipFile(z, 'w') as w:
            for n, t in files.items(): w.writestr(n, t)
        S.rewrite(z, S.Lanes([LANE]))
        trips = {t['trip_id']: t['shape_id'] for t in read(z, 'trips.txt')}
        self.assertTrue(trips['t1'].startswith('sea_'), 'A→B→C all on the lane: the lane wins')
        self.assertEqual(trips['t3'], 'op2', 'C→D has no lane: the operator shape stays')

class Norway(unittest.TestCase):
    """16.12 (owner, 167 at Grytåga: a straight line across the land)."""
    def test_norwegian_boats_are_ferries(self):
        for t in ('4', '1000', '1004', '1014', '1200'): self.assertTrue(S.is_ferry(t), t)
        for t in ('3', '700', '704', '100', '1100', '1501', ''): self.assertFalse(S.is_ferry(t), t)

    def test_a_lane_drawn_in_pieces(self):
        l = S.Lanes([LANE[:3], LANE[2:4]])
        part = l.hop(A, B)
        self.assertIn((59.44, 18.34), part); self.assertEqual((part[0], part[-1]), (A, B))
        self.assertIsNone(l.hop(A, D), 'no pier on the network there')

    def test_no_long_way_round(self):
        far = [A, (59.9, 18.3), (59.9, 18.42), C]
        self.assertIsNone(S.Lanes([far[:2], far[1:]]).hop(A, C))

    def test_piers_joined_by_the_operator_take_the_lanes_there_are(self):
        d = tempfile.mkdtemp(); z = os.path.join(d, 'r.zip'); gtfs(z, with_d=True)
        zz = zipfile.ZipFile(z); files = {n: zz.read(n).decode() for n in zz.namelist()}; zz.close()
        files['routes.txt'] = files['routes.txt'].replace('1,1000', '1,1014')
        files['trips.txt'] = files['trips.txt'].replace('F,S,t3,', 'F,S,t3,op')
        files['stop_times.txt'] = files['stop_times.txt'].replace('t3,10:00:00,10:00:00,C,1', 't3,09:50:00,09:50:00,A,0\nt3,10:00:00,10:00:00,C,1')
        files['shapes.txt'] = 'shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\nop,59.4,18.3,0\nop,59.4,18.42,1\nop,59.6,18.9,2\n'
        with zipfile.ZipFile(z, 'w') as w:
            for n, t in files.items(): w.writestr(n, t)
        S.rewrite(z, S.Lanes([LANE]))
        t3 = next(t for t in read(z, 'trips.txt') if t['trip_id'] == 't3')
        self.assertTrue(t3['shape_id'].startswith('sea_'))

class EveryHopByItself(unittest.TestCase):
    """17.12 (owner, B320 Nuvsvåg – Bergsfjord: straight over the mountains)."""
    def put(self, trips, shapes=''):
        d = tempfile.mkdtemp(); z = os.path.join(d, 'r.zip'); gtfs(z, with_d=True)
        zz = zipfile.ZipFile(z); files = {n: zz.read(n).decode() for n in zz.namelist()}; zz.close()
        files['stop_times.txt'] = files['stop_times.txt'].replace('t3,10:00:00,10:00:00,C,1', 't3,09:50:00,09:50:00,A,0\nt3,10:00:00,10:00:00,C,1')
        for a, b in trips: files['trips.txt'] = files['trips.txt'].replace(a, b)
        if shapes: files['shapes.txt'] = 'shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n' + shapes
        with zipfile.ZipFile(z, 'w') as w:
            for n, t in files.items(): w.writestr(n, t)
        return z

    def line(self, z, trip):
        sid = next(t for t in read(z, 'trips.txt') if t['trip_id'] == trip)['shape_id']
        return [(float(r['shape_pt_lat']), float(r['shape_pt_lon'])) for r in read(z, 'shapes.txt') if r['shape_id'] == sid]

    def test_one_hop_without_a_lane_does_not_spoil_the_others(self):
        z = self.put([]); S.rewrite(z, S.Lanes([LANE]))
        self.assertTrue(near((59.44, 18.34), self.line(z, 't3')), 'A → C on the lane, though C → D has none')
        self.assertEqual(self.line(z, 't3')[-1], D)

    def test_a_hop_takes_the_way_another_run_draws(self):
        pts = [A, C, (59.5, 18.5), (59.55, 18.6), (59.58, 18.8), D]
        z = self.put([('F,S,t2,', 'F,S,t2,op')], ''.join(f'op,{a},{b},{i}\n' for i, (a, b) in enumerate(pts)))
        zz = zipfile.ZipFile(z); files = {n: zz.read(n).decode() for n in zz.namelist()}; zz.close()
        files['stop_times.txt'] = files['stop_times.txt'].replace('t2,09:10:00,09:10:00,B,2\nt2,09:20:00,09:20:00,C,3', 't2,09:10:00,09:10:00,C,2\nt2,09:20:00,09:20:00,D,3')
        with zipfile.ZipFile(z, 'w') as w:
            for n, t in files.items(): w.writestr(n, t)
        S.rewrite(z, S.Lanes([]))
        self.assertTrue(near((59.55, 18.6), self.line(z, 't3')))

    def test_lanes_that_cross_without_a_shared_point(self):
        one = [A, (59.43, 18.34), (59.44, 18.36)]; two = [(59.4415, 18.3615), (59.43, 18.40), C]
        part = S.Lanes([one, two]).joined(A, C, loose=True)
        self.assertIsNotNone(part); self.assertIn((59.43, 18.40), part)

if __name__ == '__main__':
    unittest.main()
