# railshapes.py on a model line: stations A → B → C, a track bending east between them, a branch
# that is a dead end, and station D with no track near it. Hops follow the track; a hop with no
# track stays straight; a train with a real shape and a bus are left alone.
import unittest, zipfile, io, csv, os, tempfile
import railshapes as R

A, B, C, D = (60.00, 17.00), (60.05, 17.00), (60.10, 17.00), (60.40, 17.50)
# Track nodes 1…7 (A at 1, B at 4, C at 7), bending ~1 km east; 8–9 a spur off node 2.
NODES = {1: A, 2: (60.0125, 17.02), 3: (60.025, 17.02), 4: B, 5: (60.0625, 17.02), 6: (60.075, 17.02), 7: C,
         8: (60.0125, 17.10), 9: (60.0125, 17.20)}
WAYS = [[1, 2, 3, 4], [4, 5, 6, 7], [2, 8, 9]]

def gtfs(path):
    files = {
        'agency.txt': 'agency_id,agency_name,agency_url,agency_timezone\nSJ,SJ,https://x,Europe/Stockholm\n',
        'routes.txt': 'route_id,agency_id,route_short_name,route_type\nT,SJ,1,2\nB,SJ,2,700\n',
        'stops.txt': 'stop_id,stop_name,stop_lat,stop_lon\n' + ''.join(f'{n},{n},{p[0]},{p[1]}\n' for n, p in zip('ABCD', (A, B, C, D))),
        'trips.txt': 'route_id,service_id,trip_id,shape_id\nT,S,t1,s1\nT,S,t2,s1\nT,S,real,s2\nT,S,off,\nB,S,bus,\n',
        'stop_times.txt': 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
            + ''.join(f'{t},08:0{i}:00,08:0{i}:00,{s},{i}\n' for t in ('t1', 't2', 'real') for i, s in enumerate('ABC', 1))
            + 'off,08:00:00,08:00:00,C,1\noff,08:30:00,08:30:00,D,2\nbus,08:00:00,08:00:00,A,1\nbus,08:10:00,08:10:00,C,2\n',
        # s1: only the stops (the Swedish case); s2: a real shape with many points.
        'shapes.txt': 'shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n'
            + ''.join(f's1,{p[0]},{p[1]},{i}\n' for i, p in enumerate((A, B, C)))
            + ''.join(f's2,{60 + i / 100},{17.01},{i}\n' for i in range(11)),
        'calendar_dates.txt': 'service_id,date,exception_type\nS,20261210,1\n',
    }
    with zipfile.ZipFile(path, 'w') as z:
        for n, t in files.items(): z.writestr(n, t)

def read(path, name):
    return list(csv.DictReader(io.TextIOWrapper(zipfile.ZipFile(path).open(name), 'utf-8')))

class RailShapes(unittest.TestCase):
    def setUp(self):
        self.z = os.path.join(tempfile.mkdtemp(), 'r.zip'); gtfs(self.z)
        self.tracks = R.Tracks({'nodes': {str(k): v for k, v in NODES.items()}, 'ways': WAYS})

    def test_trains_follow_the_track(self):
        n, found, hops = R.rewrite(self.z, self.tracks)
        self.assertEqual((found, hops), (2, 3), 'A→B, B→C on the track; C→D has none')
        trips = {t['trip_id']: t for t in read(self.z, 'trips.txt')}
        self.assertTrue(trips['t1']['shape_id'].startswith('rail_'))
        self.assertEqual(trips['t1']['shape_id'], trips['t2']['shape_id'], 'one shape per stop sequence')
        self.assertEqual(trips['real']['shape_id'], 's2', 'a real shape is kept')
        self.assertEqual(trips['bus']['shape_id'], '', 'buses untouched')
        self.assertEqual(trips['off']['shape_id'], '', 'no hop on a track: left as it was')
        pts = [(float(r['shape_pt_lat']), float(r['shape_pt_lon'])) for r in read(self.z, 'shapes.txt') if r['shape_id'] == trips['t1']['shape_id']]
        self.assertTrue(any(abs(lon - 17.02) < 1e-6 for _, lon in pts), 'bends east with the track')
        self.assertFalse(any(lon > 17.05 for _, lon in pts), 'does not go down the spur')

    def test_a_missing_piece_takes_the_track_and_the_rest_stays(self):
        # 19.12 (Öresundståg Falkenberg – Halmstad): drawn from A to B, then one stroke to C.
        drawn = [(60 + i / 200, 17.003) for i in range(10)] + [B, C]
        line = R.bridged(drawn, self.tracks, {})
        self.assertTrue(all(p in line for p in (drawn[0], B, C)))
        self.assertTrue(any(p[0] > 60.05 and abs(p[1] - 17.02) < 1e-6 for p in line), 'B → C bends with the track')
        self.assertFalse(any(p[0] < 60.04 and p[1] > 17.01 for p in line), 'A → B stays as the operator drew it')
        self.assertIsNone(R.bridged([(60 + i / 200, 17.0) for i in range(21)], self.tracks, {}), 'nothing missing')
        self.assertIsNone(R.bridged([C, (60.101, 17.0), D], self.tracks, {}), 'no track there: stays')
        straight = R.Tracks({'nodes': {'1': A, '2': (60.02, 17.0), '3': B}, 'ways': [[1, 2, 3]]})
        self.assertIsNone(R.bridged([A, B], straight, {}), 'the track is straight there')

    def test_long_detour_stays_straight(self):
        # Only the spur and a far loop join A and C: far longer than the straight line → no way.
        t = R.Tracks({'nodes': {'1': A, '2': (60.05, 17.6), '3': C}, 'ways': [[1, 2, 3]]})
        self.assertIsNone(t.hop(A, C))

    def test_thin_keeps_bends(self):
        line = [(60.0, 17.0), (60.001, 17.0), (60.002, 17.0), (60.003, 17.01), (60.004, 17.02)]
        th = R.thin(line)
        self.assertEqual(th[0], line[0]); self.assertEqual(th[-1], line[-1])
        self.assertIn((60.002, 17.0), th, 'the bend stays')
        self.assertNotIn((60.001, 17.0), th, 'a point on the straight goes')

if __name__ == '__main__':
    unittest.main()
