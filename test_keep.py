import hashlib, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import keep
class T(unittest.TestCase):
    def make(self, n=65, **more):
        d = tempfile.mkdtemp(); R = []
        for i in range(n):
            with open(f'{d}/r{i}.zip', 'wb') as h: h.write(b'%d' % i)
            R.append({'id': f'r{i}', 'sha256': hashlib.sha256(b'%d' % i).hexdigest()})
        with open(d + '/manifest.json', 'w') as h: json.dump({'generated': '2026-12-30T08:00:00Z', 'regions': R, **more}, h)
        return d
    def test_a_week_later(self): self.assertEqual(keep.tag(self.make(), 'data-2026-12-23'), 'data-2026-12-30')
    def test_none_yet(self): self.assertEqual(keep.tag(self.make(), 'data-2000-01-01'), 'data-2026-12-30')
    def test_too_early(self): self.assertIn('fresh enough', keep.tag(self.make(), 'data-2026-12-24'))
    def test_broken(self):
        d = self.make(); open(d + '/r3.zip', 'w').close(); self.assertIn("['r3']", keep.tag(d, 'data-2026-12-01'))
        d = self.make(); os.remove(d + '/r4.zip'); self.assertIn("['r4']", keep.tag(d, 'data-2026-12-01'))
    def test_few(self): self.assertIn('not kept', keep.tag(self.make(20), 'data-2026-12-01'))
    def test_problems(self): self.assertIn('problems', keep.tag(self.make(problems=['x']), 'data-2026-12-01'))
if __name__ == '__main__': unittest.main()
