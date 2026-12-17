# closed.py: what nobody may get on or off at is no stop; everything else is byte for byte as it was.
import csv, io, os, sys, tempfile, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import closed

H = 'trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type,drop_off_type\n'
def row(t, s, n, p='', d=''): return f'{t},08:{n:02d}:00,08:{n:02d}:00,{s},{n},{p},{d}\n'

class Closed(unittest.TestCase):
    def run_(self, st):
        p = os.path.join(tempfile.mkdtemp(), 'a.zip')
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\nA,Helsinki,60,24\nP,Kilo,60,24\nB,Salo,60,23\nK,Halhjem kai,60,5\n')
            z.writestr('trips.txt', 'route_id,service_id,trip_id,shape_id\nR,S,T,SH\nR,S,U,\n'); z.writestr('shapes.txt', 'as is')
            z.writestr('stop_times.txt', H + st)
        n = closed.drop(p); z = zipfile.ZipFile(p); self.assertEqual(z.read('shapes.txt'), b'as is')
        return n, [(r['trip_id'], r['stop_id'], r['stop_sequence'], r['pickup_type'], r['drop_off_type']) for r in csv.DictReader(io.TextIOWrapper(z.open('stop_times.txt')))]
    def test_a_passed_station_goes(self):
        self.assertEqual(self.run_(row('T', 'A', 1, '', '1') + row('T', 'P', 2, '1', '1') + row('T', 'B', 3, '1')),
                         (1, [('T', 'A', '1', '', '1'), ('T', 'B', '3', '1', '')]))
    def test_one_way_and_on_request_stay(self):
        self.assertEqual(self.run_(row('T', 'A', 1) + row('T', 'P', 2, '1', '0') + row('T', 'P', 3, '2', '2') + row('T', 'B', 4))[0], 0)
    def test_no_path_a_quay_and_a_trip_with_nothing_left_stay(self):
        self.assertEqual(self.run_(row('U', 'A', 1) + row('U', 'P', 2, '1', '1') + row('U', 'B', 3))[0], 0)
        self.assertEqual(self.run_(row('T', 'A', 1) + row('T', 'K', 2, '1', '1') + row('T', 'B', 3))[0], 0)
        self.assertEqual(self.run_(row('T', 'A', 1) + row('T', 'P', 2, '1', '1'))[0], 0)

if __name__ == '__main__': unittest.main()
