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
        for f in sorted(os.listdir(FIX)):
            if f.startswith('fixture-viking-'): self.data[f[len('fixture-'):]] = load(f)
        with open(os.path.join(FIX, 'fixture-eckero-soidugraafik.html'), encoding='utf-8') as f: self.eckero = f.read()
        self.write()

    def tearDown(self):
        shutil.rmtree(self.dir); os.environ.pop('FERRY_SOURCE_DIR', None)

    def write(self):
        for n, d in self.data.items():
            with open(os.path.join(self.dir, n), 'w') as f: json.dump(d, f)
        with open(os.path.join(self.dir, 'eckero.html'), 'w', encoding='utf-8') as f: f.write(self.eckero)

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
            for v in d.get('trips', {}).values(): v['outwards'] = []
            for dh in d.get('result', {}).get('dateHits', []): dh['hits'] = []
        self.write()
        with self.assertRaises(ferries.FerryError): self.build()

    def test_sudden_drop_is_refused(self):
        n, _ = self.build()
        with self.assertRaises(ferries.FerryError): self.build(previous=n * 3)

    def test_arrival_before_departure_is_refused(self):
        s = self.first()[0]; s['arrivalIsoDate'] = s['departureIsoDate'][:11] + '00:01'; self.write()
        with self.assertRaises(ferries.FerryError): self.build()

    # Viking Line (the same rule: every change noticed and applied, a broken answer refused).
    def viking(self):
        return self.data['viking-TAL-HEL-2026-12-03.json']['result']['dateHits'][0]['hits']

    def test_viking_sailings_are_read(self):
        _, t = self.build()
        o = self.viking()[0]['booking']['outwardJourney']
        self.assertEqual(t[(f"viking-{o['departureKey']}", '1')], o['departureDate']['localDateTime'][11:16] + ':00')

    def test_viking_changed_time_is_applied(self):
        o = self.viking()[0]['booking']['outwardJourney']
        o['departureDate']['localDateTime'] = o['departureDate']['localDateTime'][:11] + '06:10:00'
        self.write()
        _, t = self.build()
        self.assertEqual(t[(f"viking-{o['departureKey']}", '1')], '06:10:00')

    def test_viking_cancelled_sailing_disappears(self):
        gone = self.viking().pop(0)['booking']['outwardJourney']['departureKey']; self.write()
        _, t = self.build()
        self.assertNotIn((f'viking-{gone}', '1'), t)

    def test_viking_unknown_port_is_refused(self):
        self.viking()[0]['booking']['outwardJourney']['departurePort'] = 'TKU'; self.write()
        with self.assertRaises(ferries.FerryError): self.build()

    def test_viking_other_ship_is_skipped(self):
        o = self.viking()[0]['booking']['outwardJourney']
        key = o['departureKey']; o['ship'] = 'CI'; del o['departureKey']; self.write()
        _, t = self.build()
        self.assertNotIn((f'viking-{key}', '1'), t)

    def test_viking_closed_booking_keeps_the_sailing(self):
        o = self.viking()[0]['booking']['outwardJourney']; del o['departureKey']; self.write()
        _, t = self.build()
        dep = o['departureDate']['localDateTime']
        key = dep[:16].replace('-', '').replace(':', '').replace('T', '') + o['departurePort'] + o['arrivalPort']
        self.assertEqual(t[(f'viking-{key}', '1')], dep[11:16] + ':00')

    def test_viking_without_times_is_refused(self):
        del self.viking()[0]['booking']['outwardJourney']['departureDate']; self.write()
        with self.assertRaises(ferries.FerryError): self.build()

    def test_viking_broken_answer_is_refused(self):
        self.data['viking-TAL-HEL-2026-12-03.json'] = {'status': 'error'}; self.write()
        with self.assertRaises(ferries.FerryError): self.build()

    # Eckerö Line: the weekly table and its exceptions on the timetable page.
    def test_eckero_sailings_are_read(self):
        _, t = self.build()
        self.assertEqual(t[('eckero-202612040900h', '1')], '09:00:00')     # Fri 09.00 Helsinki → Tallinn
        self.assertEqual(t[('eckero-202612050600t', '1')], '06:00:00')     # Sat 06.00 Tallinn → Helsinki (E-L)
        self.assertNotIn(('eckero-202612060600t', '1'), t)                 # not on Sunday

    def test_eckero_changed_time_is_applied(self):
        self.eckero = self.eckero.replace('09.00', '09.10'); self.write()
        _, t = self.build()
        self.assertEqual(t[('eckero-202612040910h', '1')], '09:10:00')
        self.assertNotIn(('eckero-202612040900h', '1'), t)

    def test_eckero_new_exception_is_applied(self):
        self.eckero = self.eckero.replace('31.12.26 kel 21.40', '04.12.26 kell 09.00'); self.write()
        _, t = self.build()
        self.assertNotIn(('eckero-202612040900h', '1'), t)
        self.assertIn(('eckero-202612050900h', '1'), t)

    def test_eckero_holiday_span_is_skipped(self):
        _, t = self.build()
        self.assertIn(('eckero-202612240900h', '1'), t)
        self.assertNotIn(('eckero-202612241515h', '1'), t)
        self.assertNotIn(('eckero-202612250900h', '1'), t)

    def test_eckero_changed_page_is_refused(self):
        self.eckero = self.eckero.replace('ERANDID GRAAFIKUS', 'Erandid'); self.write()
        with self.assertRaises(ferries.FerryError): self.build()

    def test_eckero_unknown_days_are_refused(self):
        self.eckero = self.eckero.replace('E-R &amp; P', 'E-X &amp; P').replace('E-R & P', 'E-X & P'); self.write()
        with self.assertRaises(ferries.FerryError): self.build()

if __name__ == '__main__':
    unittest.main()


class LaneTests(unittest.TestCase):
    """02.12: the dashed line follows the real ferry corridor (OpenStreetMap) from the terminal building."""
    def test_lanes_start_and_end_at_the_terminals(self):
        import ferries as f
        for a, b in [('TAL-D', 'HEL-T2'), ('HEL-T2', 'TAL-D'), ('TAL-A', 'HEL-KAT'), ('HEL-KAT', 'TAL-A'), ('TAL-A', 'HEL-T2'), ('HEL-T2', 'TAL-A')]:
            pts = f.lane(a, b)
            self.assertEqual(pts[0], f.PIERS_BY_ID[a]); self.assertEqual(pts[-1], f.PIERS_BY_ID[b])
            self.assertGreater(len(pts), 15, f'{a}→{b}: a real corridor, not a few hand-drawn points')
            for p, q in zip(pts, pts[1:]):
                d = ((p[0] - q[0]) * 111.0) ** 2 + ((p[1] - q[1]) * 55.0) ** 2
                self.assertLess(d ** 0.5, 60, f'{a}→{b}: a jump of {d ** 0.5:.0f} km')

    def test_d_terminal_is_not_on_tuukri_street(self):
        import ferries as f
        lat, lon = f.PIERS_BY_ID['TAL-D']
        self.assertGreater(lat, 59.443, 'the old point stood on Tuukri street, 59.4405')
