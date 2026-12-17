# ghosts.py: a calendar of pattern runs goes, whole; real timetables stay, byte for byte.
import csv, io, os, sys, tempfile, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ghosts

def hm(m): return f'{m // 60:02}:{m % 60:02}:00'
class Ghosts(unittest.TestCase):
    def file(self, ghost_lines=6, step=240, days='1,1,1,1,1,1,1', real=True, source='sweden3'):
        trips, st = [], []
        def run(t, line, service, at):
            trips.append(f'L{line},{source}:{service},{t}'); st.extend(f'{t},{hm(at + 5 * k)},{hm(at + 5 * k)},S{k},{k}' for k in range(3))
        for l in range(ghost_lines):
            for k in range(5): run(f'g{l}-{k}', l, 'G', 360 + l + k * step)
            if real:
                for k in range(20): run(f'r{l}-{k}', l, 'R', 365 + k * 47 % 900)
        p = os.path.join(tempfile.mkdtemp(), 'a.zip')
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr('routes.txt', 'route_id,route_short_name\n' + ''.join(f'L{l},{l}\n' for l in range(ghost_lines)))
            z.writestr('trips.txt', 'route_id,service_id,trip_id\n' + '\n'.join(trips) + '\n')
            z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n' + '\n'.join(st) + '\n')
            z.writestr('calendar.txt', f'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n{source}:G,{days},20261201,20270201\n{source}:R,1,1,1,1,1,0,0,20261201,20270201\n')
            z.writestr('shapes.txt', 'as is')
        return p
    def left(self, p):
        return {t['service_id'] for t in csv.DictReader(io.TextIOWrapper(zipfile.ZipFile(p).open('trips.txt')))}
    def test_pattern_runs_go_and_the_rest_stays(self):
        p = self.file(); bad = ghosts.drop(p); self.assertEqual([(b[0], b[1], b[2], len(b[3])) for b in bad], [('sweden3:G', 30, 4.0, 6)])
        z = zipfile.ZipFile(p); self.assertEqual(self.left(p), {'sweden3:R'}); self.assertEqual(z.read('shapes.txt'), b'as is')
        self.assertFalse(any(r['trip_id'].startswith('g') for r in csv.DictReader(io.TextIOWrapper(z.open('stop_times.txt')))))
        self.assertEqual(ghosts.drop(p), [])
    def test_without_sundays_too(self):
        self.assertEqual(len(ghosts.drop(self.file(days='1,1,1,1,1,1,0'))), 1)
    def test_real_timetables_stay(self):
        for kw in ({'ghost_lines': 4}, {'step': 120}, {'days': '1,1,1,1,1,0,0'}, {'real': False},
                   {'source': 'ferries'}, {'source': 'fiferries'}, {'source': 'flix'}, {'source': 'colorline'}):   # ours, from the operators' sites
            p = self.file(**kw); before = open(p, 'rb').read()
            self.assertEqual(ghosts.drop(p), [], kw); self.assertEqual(open(p, 'rb').read(), before)

if __name__ == '__main__': unittest.main()
