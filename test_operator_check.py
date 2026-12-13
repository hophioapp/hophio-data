# operator_check.py (13.12): Kihnu Veeteed's own timetable against the state GTFS, report only.
# Saved answers of the operator (fixture-veeteed-*.json, 20–21.12.2026) and a tiny GTFS made here.
# python3 test_operator_check.py
import json, os, shutil, subprocess, sys, tempfile, unittest, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))

def fixtures(d):
    # saved answers sit flat next to the script (fixture-veeteed-<name>.json); the check reads <dir>/<name>.json
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(HERE):
        if f.startswith('fixture-veeteed-'): shutil.copy(os.path.join(HERE, f), os.path.join(d, f[len('fixture-veeteed-'):]))
    return d

def gtfs(path, deps):
    """deps: (trip, date yyyymmdd, from port name, dep, to port name, arr)"""
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\nK,Kihnu sadam,58.141,24.019\nM,Munalaiu sadam,58.229,24.118\n')
        z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR,A,KM,4\n')
        z.writestr('trips.txt', 'route_id,service_id,trip_id\n' + ''.join(f'R,S{t},{t}\n' for t, *_ in deps))
        z.writestr('calendar_dates.txt', 'service_id,date,exception_type\n' + ''.join(f'S{t},{d},1\n' for t, d, *_ in deps))
        z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n' + ''.join(
            f'{t},{a}:00,{a}:00,{"K" if f == "Kihnu sadam" else "M"},1\n{t},{b}:00,{b}:00,{"K" if to == "Kihnu sadam" else "M"},2\n'
            for t, d, f, a, to, b in deps))

class OperatorCheck(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.out = os.path.join(self.d, 'r.json')

    def run_check(self, *zips, src=None, extra=()):
        src = src or fixtures(os.path.join(self.d, 'fix'))
        env = dict(os.environ, OPERATOR_SOURCE_DIR=src, OPERATOR_TODAY='2026-12-19')
        p = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'operator_check.py'), self.out, *zips, '--days', '2', *extra],
                           env=env, capture_output=True, text=True)
        return p.returncode, json.load(open(self.out))

    def test_line_missing_from_the_state_data(self):
        rc, r = self.run_check()
        self.assertEqual(rc, 0)
        by = {l['direction']: l for l in r['lines']}
        self.assertEqual(by['MUN-KIH']['verdict'], 'missing in GTFS')
        self.assertEqual(by['MUN-KIH']['operator'], 6)       # Sun 12:00 17:45 20:15 (extra), Mon 08:30 14:30 17:45
        self.assertIn(['2026-12-21', '08:30'], by['MUN-KIH']['only_operator'])

    def test_same_when_the_state_data_has_it(self):
        z = os.path.join(self.d, 'ee.zip')
        mk = [('a', '20261220', 'Munalaiu sadam', '12:00', 'Kihnu sadam', '13:05'), ('b', '20261220', 'Munalaiu sadam', '17:45', 'Kihnu sadam', '18:50'),
              ('x', '20261220', 'Munalaiu sadam', '20:15', 'Kihnu sadam', '21:20'),
              ('c', '20261221', 'Munalaiu sadam', '08:30', 'Kihnu sadam', '09:35'), ('d', '20261221', 'Munalaiu sadam', '14:30', 'Kihnu sadam', '15:35'),
              ('e', '20261221', 'Munalaiu sadam', '17:45', 'Kihnu sadam', '18:50')]
        gtfs(z, mk)
        rc, r = self.run_check(z)
        by = {l['direction']: l for l in r['lines']}
        self.assertEqual(by['MUN-KIH']['verdict'], 'same')
        self.assertEqual(by['KIH-MUN']['verdict'], 'missing in GTFS')   # the other direction is not in this file

    def test_an_answer_not_understood_is_an_error(self):
        bad = fixtures(os.path.join(self.d, 'src'))
        with open(os.path.join(bad, 'MUN-KIH-2026-12-21.json'), 'w') as f: f.write('{"items": []}')
        rc, r = self.run_check(src=bad)
        self.assertEqual(rc, 1); self.assertFalse(r['ok']); self.assertIn('changed', r['error'])
        self.assertNotIn('lines', r)

    def test_far_fewer_than_last_night_is_not_trusted(self):
        prev = os.path.join(self.d, 'prev.json')
        json.dump({'operator_sailings': 100}, open(prev, 'w'))
        rc, r = self.run_check(extra=('--previous', prev))
        self.assertEqual(rc, 1); self.assertIn('not trusted', r['error'])

if __name__ == '__main__':
    unittest.main()
