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

    def test_a_stand_named_by_a_number_takes_its_terminals_name(self):
        p = os.path.join(tempfile.mkdtemp(), 'b.zip')
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\n'
                       'S,"Klaukkala, Matkakeskus",60.38000,24.76000\nT,"Klaukkala, Matkakeskus,",60.38020,24.76000\n'
                       'M,Matkakeskus,60.38200,24.76000\n'
                       'A,1,60.38005,24.76000\nB,2,60.38015,24.76000\nC,3,60.38190,24.76000\n'
                       'L,2,60.70000,24.90000\nK,Mo,60.70010,24.70000\n')
            z.writestr('trips.txt', 'as is')
        self.assertEqual(stopfix.name_platforms(p), [('A', 'Klaukkala, Matkakeskus', '1'), ('B', 'Klaukkala, Matkakeskus', '2'),
                                                     ('C', 'Klaukkala, Matkakeskus', '3'), ('L', 'Pysäkki 2', '')])
        rows = self.read(p, 'stops.txt')
        self.assertEqual([r['stop_name'] for r in rows][3:7], ['Klaukkala, Matkakeskus'] * 3 + ['Pysäkki 2'])
        self.assertEqual([r['platform_code'] for r in rows][3:7], ['1', '2', '3', ''])
        self.assertEqual(zipfile.ZipFile(p).read('trips.txt'), b'as is'); self.assertEqual(stopfix.name_platforms(p), [])

if __name__ == '__main__': unittest.main()
