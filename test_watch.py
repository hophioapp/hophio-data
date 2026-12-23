import datetime as dt, json, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import watch
NOON = dt.datetime(2026, 12, 23, 12, 5, tzinfo=dt.timezone.utc)
def web(gen='2026-12-23T08:16:45Z', regions=65, problems=(), state='active', cars=1, down=''):
    def get(u, head=False):
        if down and down in u: raise OSError('no answer')
        if 'manifest.json' in u and 'config' in u: return b'{"serial": 24}'
        if 'manifest.json' in u: return json.dumps({'generated': gen, 'regions': [0] * regions, 'problems': list(problems)}).encode()
        if 'nightly.yml' in u: return json.dumps({'state': state}).encode()
        return json.dumps({'vehicles': [0] * cars}).encode()
    return get
class T(unittest.TestCase):
    def one(self, words, now=NOON, **k):
        f = watch.faults(web(**k), now); self.assertTrue(any(words in x for x in f), f)
    def test_well(self): self.assertEqual(watch.faults(web(), NOON), [])
    def test_yesterday_at_noon(self): self.one('are missing', gen='2026-12-22T21:51:19Z')
    def test_yesterday_in_the_morning_is_fine(self): self.assertEqual(watch.faults(web(gen='2026-12-22T08:32:14Z'), NOON.replace(hour=7)), [])
    def test_regions(self): self.one('only 40', regions=40)
    def test_problem(self): self.one('build: x', problems=['x'])
    def test_schedule_off(self): self.one('schedule is off', state='disabled_inactivity')
    def test_no_vehicles(self): self.one('helsinki: none', cars=0)
    def test_silent(self):
        for d in ('releases/download', 'github.io', 'workers.dev', 'api.github.com'): self.one('OSError', down=d)
    def test_night(self): self.assertEqual(watch.faults(web(cars=0), NOON.replace(hour=2)), [])
if __name__ == '__main__': unittest.main()
