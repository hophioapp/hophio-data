# python3 -I test_roadshapes.py – runs without a drawn road take it from a sibling run and from the planner.
import csv, io, os, sys, tempfile, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import roadshapes as rs

STOPS = 'stop_id,stop_name,stop_lat,stop_lon\n' + ''.join(f'entur:{n},{n},{la},{lo}\n' for n, la, lo in (('A', 68.0, 14.0), ('B', 68.0, 14.1), ('C', 68.0, 14.2), ('D', 68.1, 14.2)))
BEND = [(68.0, 14.0), (68.01, 14.05), (68.0, 14.1), (68.01, 14.15), (68.0, 14.2)]


def feed(path):
    st = lambda t, s: ''.join(f'{t},10:0{i}:00,10:0{i}:00,entur:{x},{i}\n' for i, x in enumerate(s))
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('routes.txt', 'route_id,route_short_name,route_type\nentur:L,743,704\nentur:F,1,1004\n')
        z.writestr('stops.txt', STOPS)
        z.writestr('trips.txt', 'route_id,service_id,trip_id,shape_id\nentur:L,S,drawn,s1\nentur:L,S,bare,\nentur:L,S,far,\nentur:F,S,boat,\n')
        z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n' + st('drawn', 'ABC') + st('bare', 'BC') + st('far', 'BCD') + st('boat', 'AB'))
        z.writestr('shapes.txt', 'shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n' + ''.join(f's1,{a},{b},{i}\n' for i, (a, b) in enumerate(BEND)))


def shape_of(path):
    z = zipfile.ZipFile(path); rd = lambda n: list(csv.DictReader(io.TextIOWrapper(z.open(n))))
    pts = {}
    for r in rd('shapes.txt'): pts.setdefault(r['shape_id'], []).append((float(r['shape_pt_lat']), float(r['shape_pt_lon'])))
    return {t['trip_id']: pts.get(t['shape_id'], []) for t in rd('trips.txt')}


class RoadShapes(unittest.TestCase):
    def setUp(self):
        self.p = os.path.join(tempfile.mkdtemp(), 'x.zip'); feed(self.p)

    def test_a_sibling_run_gives_its_road(self):
        self.assertEqual(rs.fill(self.p), (2, 1, 0))
        s = shape_of(self.p)
        self.assertEqual(s['bare'], [(68.0, 14.1), (68.01, 14.15), (68.0, 14.2)])
        self.assertEqual(s['drawn'], BEND, 'a drawn run stays as it was')
        self.assertEqual(s['far'], [], 'one hop unknown – the run stays without a line, not half of one')
        self.assertEqual(s['boat'], [])

    def test_the_planner_gives_the_rest(self):
        asked = []
        def ask(line): asked.append(line); return {('C', 'D'): [(68.0, 14.2), (68.05, 14.25), (68.1, 14.2)]}
        self.assertEqual(rs.fill(self.p, ask), (2, 2, 1))
        self.assertEqual(asked, ['L'])
        self.assertEqual(shape_of(self.p)['far'][-2:], [(68.05, 14.25), (68.1, 14.2)])

    def test_a_silent_planner_and_a_wrong_line_change_nothing(self):
        self.assertEqual(rs.fill(self.p, lambda l: {}), (2, 1, 0))
        feed(self.p)
        self.assertEqual(rs.fill(self.p, lambda l: {('C', 'D'): [(60.0, 5.0), (68.1, 14.2)]})[1], 1)

    def test_the_encoded_line(self):
        self.assertEqual(rs.decode('_p~iF~ps|U_ulLnnqC_mqNvxq`@'), [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)])


if __name__ == '__main__': unittest.main()
