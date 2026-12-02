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
        self.assertIn((59.44, 18.34), pts, 'the bend round the island is in the line')
        self.assertGreater(len(pts), 6)

    def test_hop_without_lane_stays_straight(self):
        gtfs(self.z, with_d=True)
        m, h = S.rewrite(self.z, S.Lanes([LANE]))
        self.assertEqual(h, 3); self.assertEqual(m, 2)
        t3 = next(t for t in read(self.z, 'trips.txt') if t['trip_id'] == 't3')
        pts = [r for r in read(self.z, 'shapes.txt') if r['shape_id'] == t3['shape_id']]
        self.assertEqual(len(pts), 2, 'C → D: no lane, a straight hop')

    def test_nothing_to_do_leaves_the_file(self):
        gtfs(self.z)
        before = open(self.z, 'rb').read()
        S.rewrite(self.z, S.Lanes([]))   # no lanes: shapes are still written, straight
        self.assertTrue(read(self.z, 'shapes.txt'))
        self.assertNotEqual(before, open(self.z, 'rb').read())

if __name__ == '__main__':
    unittest.main()
