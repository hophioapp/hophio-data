import csv, io, os, sys, tempfile, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stopfix

class StopFix(unittest.TestCase):
    def make(self, lat, lon, name='Notviken Station'):
        p = os.path.join(tempfile.mkdtemp(), 'a.zip')
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr('stops.txt', f'stop_id,stop_name,stop_lat,stop_lon\nA,{name},{lat},{lon}\nB,Teknikvägen,65.618138,22.122488\n')
            z.writestr('shapes.txt', f'shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\nS,65.618138,22.122488,0\nS,{lat},{lon},1\n'); z.writestr('trips.txt', 'as is')
        return p
    def read(self, p, n): return list(csv.DictReader(io.TextIOWrapper(zipfile.ZipFile(p).open(n), 'utf-8')))
    def test_moved_with_its_line(self):
        p = self.make(65.130612, 22.001116); self.assertEqual(stopfix.fix(p), ['A'])
        self.assertEqual([r['stop_lat'] for r in self.read(p, 'stops.txt')], ['65.61201', '65.618138'])
        self.assertEqual([r['shape_pt_lat'] for r in self.read(p, 'shapes.txt')], ['65.618138', '65.61201'])
        self.assertEqual(zipfile.ZipFile(p).read('trips.txt'), b'as is'); self.assertEqual(stopfix.fix(p), [])
    def test_corrected_at_the_source_or_another_stop_stays(self):
        self.assertEqual(stopfix.fix(self.make(65.6121, 22.1149)), [])
        self.assertEqual(stopfix.fix(self.make(65.130612, 22.001116, name='Other')), [])

if __name__ == '__main__': unittest.main()
