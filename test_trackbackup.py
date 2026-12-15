# trackbackup.py (15.12): the kept OSM tracks are used when Overpass is silent or gives a clearly
# smaller set; a set that does not fit the new timetable is taken back off the region; the backup is
# kept only from a fresh set; an old or broken backup is not used. railshapes.py itself is real here:
# the model line of test_railshapes (A → B → C on a track, C → D with none).
import unittest, os, json, gzip, tempfile, datetime, shutil
import trackbackup as T
import test_railshapes as RS

TODAY = datetime.date(2026, 12, 15)

def tracks_file(folder, ways=RS.WAYS, nodes=RS.NODES, name='tracks.json'):
    p = os.path.join(folder, name)
    json.dump({'nodes': {str(k): v for k, v in nodes.items()}, 'ways': ways}, open(p, 'w'))
    return p

class TrackBackup(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.zip = os.path.join(self.d, 'se-trains.zip'); RS.gtfs(self.zip)
        self.orig = open(self.zip, 'rb').read()

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def keep(self, date='2026-12-14', cov=None, ways=RS.WAYS):
        folder = os.path.join(self.d, 'backup'); os.makedirs(folder, exist_ok=True)
        T.save(folder, 'se', tracks_file(self.d, ways=ways, name='k.json'), cov or {'se-trains': [2, 3]}, datetime.date.fromisoformat(date))
        return folder

    def test_no_backup_folder_or_file(self):
        self.assertEqual(T.load(None, 'se', TODAY), (None, 'no backup folder'))
        self.assertEqual(T.load(self.d, 'se', TODAY)[1], 'no backup yet')

    def test_backup_round_trip_with_age(self):
        (js, meta), why = T.load(self.keep(), 'se', TODAY)
        self.assertIsNone(why); self.assertEqual((meta['date'], meta['age'], meta['ways']), ('2026-12-14', 1, 3))
        self.assertEqual(json.load(open(js))['ways'], RS.WAYS)

    def test_old_backup_not_used(self):
        kept, why = T.load(self.keep(date='2026-07-01'), 'se', TODAY)
        self.assertIsNone(kept); self.assertIn('days old', why)

    def test_broken_backup_not_used(self):
        folder = self.keep(); open(T.paths(folder, 'se')[0], 'wb').write(b'not gzip')
        kept, why = T.load(folder, 'se', TODAY)
        self.assertIsNone(kept); self.assertIn('unreadable', why)

    def test_clearly_smaller_fresh_set_not_trusted(self):
        kept, _ = T.load(self.keep(), 'se', TODAY)
        ok, info = T.fresh_ok(tracks_file(self.d, ways=RS.WAYS[:1], name='f.json'), kept)
        self.assertFalse(ok); self.assertIn('1 ways', info)
        self.assertTrue(T.fresh_ok(tracks_file(self.d, name='f2.json'), kept)[0])
        self.assertTrue(T.fresh_ok(tracks_file(self.d, name='f3.json'), None)[0], 'no kept set: nothing to compare with')

    def test_backup_lays_trains_when_fresh_is_missing(self):
        (js, meta), _ = T.load(self.keep(), 'se', TODAY)
        label, found, hops = T.apply(self.zip, 'se-trains', [('backup', js, meta)])
        self.assertEqual((label, found, hops), ('backup', 2, 3))
        self.assertNotEqual(open(self.zip, 'rb').read(), self.orig)

    def test_set_that_does_not_fit_is_taken_back(self):
        # The kept set reached 3 of 3 hops; tonight's tracks reach 2 of 3 → 67 % < 100 % − 10 points.
        (js, meta), _ = T.load(self.keep(cov={'se-trains': [3, 3]}), 'se', TODAY)
        label, found, hops = T.apply(self.zip, 'se-trains', [('backup', js, meta)])
        self.assertIsNone(label)
        self.assertEqual(open(self.zip, 'rb').read(), self.orig, 'the region keeps the feed\'s own lines')

    def test_second_set_used_when_first_does_not_fit(self):
        bad = tracks_file(self.d, ways=[[4, 5, 6, 7]], name='bad.json')   # only B → C
        (js, meta), _ = T.load(self.keep(), 'se', TODAY)
        label, found, _ = T.apply(self.zip, 'se-trains', [('fresh', bad, meta), ('backup', js, meta)])
        self.assertEqual((label, found), ('backup', 2))

    def test_first_backup_needs_half_the_hops(self):
        self.assertTrue(T.fits('se-trains', 2, 3, None))
        self.assertFalse(T.fits('se-trains', 1, 3, None))
        self.assertTrue(T.fits('se-x', 0, 0, None), 'a region without trains always fits')

if __name__ == '__main__':
    unittest.main()
