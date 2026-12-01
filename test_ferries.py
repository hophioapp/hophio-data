# The owner's rule (01.12): the ferry script is trusted only after it is shown to notice and apply
# every change of the timetable, and to refuse – never silently keep or invent – when the page breaks.
# Run: python3 -I -m unittest test_ferries   (from Tools/data-server)
import unittest, json, os, shutil, tempfile, zipfile, csv, io, datetime, copy
import ferries

FIX = os.path.dirname(os.path.abspath(__file__))
TODAY = datetime.date(2026, 12, 3)

def load(name):
    with open(os.path.join(FIX, name)) as f: return json.load(f)

class FerryScriptTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.environ['FERRY_SOURCE_DIR'] = self.dir
        self.data = {n: load('fixture-' + n) for n in ('tallink-tal-hel.json', 'tallink-hel-tal.json')}
        self.write()

    def tearDown(self):
        shutil.rmtree(self.dir); os.environ.pop('FERRY_SOURCE_DIR', None)

    def write(self):
        for n, d in self.data.items():
            with open(os.path.join(self.dir, n), 'w') as f: json.dump(d, f)

    def build(self, previous=None):
        out = os.path.join(self.dir, 'out.zip')
        n = ferries.build(out, today=TODAY, previous=previous)
        z = zipfile.ZipFile(out)
        times = list(csv.DictReader(io.TextIOWrapper(z.open('stop_times.txt'), 'utf-8')))
        return n, {(r['trip_id'], r['stop_sequence']): r['departure_time'] for r in times}

    def first(self):
        day = sorted(self.data['tallink-tal-hel.json']['trips'])[0]
        return self.data['tallink-tal-hel.json']['trips'][day]['outwards']

    def test_reads_todays_sailings(self):
        n, t = self.build()
        self.assertGreater(n, 10)
        s = self.first()[0]
        self.assertEqual(t[(f"tallink-{s['sailId']}", '1')], s['departureIsoDate'][11:16] + ':00')

    def test_changed_time_is_applied(self):
        s = self.first()[0]
        s['departureIsoDate'] = s['departureIsoDate'][:11] + '06:45'
        self.write()
        _, t = self.build()
        self.assertEqual(t[(f"tallink-{s['sailId']}", '1')], '06:45:00')

    def test_added_sailing_appears(self):
        extra = copy.deepcopy(self.first()[0]); extra['sailId'] = 9999999
        extra['departureIsoDate'] = extra['departureIsoDate'][:11] + '23:00'; extra['arrivalIsoDate'] = extra['arrivalIsoDate'][:11] + '23:59'
        self.first().append(extra); self.write()
        _, t = self.build()
        self.assertEqual(t[('tallink-9999999', '1')], '23:00:00')

    def test_cancelled_sailing_disappears(self):
        gone = self.first().pop(0)['sailId']; self.write()
        _, t = self.build()
        self.assertNotIn((f'tallink-{gone}', '1'), t)

    def test_broken_answer_is_refused(self):
        self.data['tallink-tal-hel.json'] = {'error': 'maintenance'}; self.write()
        with self.assertRaises(ferries.FerryError): self.build()

    def test_unknown_pier_is_refused(self):
        self.first()[0]['pierFrom'] = 'NEWT'; self.write()
        with self.assertRaises(ferries.FerryError): self.build()

    def test_empty_is_refused(self):
        for d in self.data.values():
            for v in d['trips'].values(): v['outwards'] = []
        self.write()
        with self.assertRaises(ferries.FerryError): self.build()

    def test_sudden_drop_is_refused(self):
        n, _ = self.build()
        with self.assertRaises(ferries.FerryError): self.build(previous=n * 3)

    def test_arrival_before_departure_is_refused(self):
        s = self.first()[0]; s['arrivalIsoDate'] = s['departureIsoDate'][:11] + '00:01'; self.write()
        with self.assertRaises(ferries.FerryError): self.build()

if __name__ == '__main__':
    unittest.main()
