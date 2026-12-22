import contextlib, csv, datetime, io, os, sys, tempfile, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import traindays
D = datetime.date; MON = D(2027, 1, 4)


class TrainDays(unittest.TestCase):
    def make(self, more=200):
        p = os.path.join(tempfile.mkdtemp(), 'a.zip')
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr('routes.txt', 'route_id,route_short_name\nM,MUS 1920\nI,IC 1\n')
            z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                       'SAT,0,0,0,0,0,1,0,20270101,20271231\nALL,1,1,1,1,1,1,1,20270101,20271231\n')
            z.writestr('calendar_dates.txt', 'service_id,date,exception_type\nSAT,20270123,2\nONE,20270113,1\nONE,20270120,1\n')
            z.writestr('trips.txt', 'route_id,service_id,trip_id\nM,SAT,vr:1920_20270109\nI,SAT,vr:7_20270109\nM,ONE,vr:1009_20270113\nM,SAT,matka:1920_x\n'
                       + ''.join(f'I,ALL,vr:{5000 + i}_20270101\n' for i in range(more)))
            z.writestr('stops.txt', 'as is')
        return p
    def listed(self, without={}):
        always = set(range(5000, 5200)) | {7, 1920, 1009}
        return lambda d: None if d in without.get('silent', ()) else always - {n for n, real in without.items() if n != 'silent' and d not in real}
    def days(self, p, trip):
        z = zipfile.ZipFile(p); rd = lambda n: list(csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8')))
        s = next(t['service_id'] for t in rd('trips.txt') if t['trip_id'] == trip); ex = {e['date']: e['exception_type'] for e in rd('calendar_dates.txt') if e['service_id'] == s}
        c = next((c for c in rd('calendar.txt') if c['service_id'] == s), None); out = []
        for i in range(21):
            d = MON + datetime.timedelta(i); k = d.strftime('%Y%m%d'); e = ex.get(k)
            if e == '1' or (e is None and c and c[traindays.WEEK[d.weekday()]] == '1'): out.append(d.day)
        return out
    def run_(self, p, listed):
        with contextlib.redirect_stdout(io.StringIO()) as o: r = traindays.drop(p, MON, 21, listed)
        return r, o.getvalue()

    def test_only_the_days_the_railway_does_not_have_go(self):
        p = self.make(); r, _ = self.run_(p, self.listed({1920: [D(2027, 1, 9)], 1009: [D(2027, 1, 20)]}))
        self.assertEqual(r, [(1009, 'MUS 1920', [D(2027, 1, 13)]), (1920, 'MUS 1920', [D(2027, 1, 16)])])
        self.assertEqual(self.days(p, 'vr:1920_20270109'), [9]); self.assertEqual(self.days(p, 'vr:1009_20270113'), [20])
        self.assertEqual(self.days(p, 'vr:7_20270109'), [9, 16])        # the same calendar, another train: as it was
        self.assertEqual(self.days(p, 'matka:1920_x'), [9, 16])         # another source: never touched
        self.assertEqual(zipfile.ZipFile(p).read('stops.txt'), b'as is')
        self.assertEqual(self.run_(p, self.listed({1920: [D(2027, 1, 9)], 1009: [D(2027, 1, 20)]}))[0], [])   # nothing left the second time
    def test_a_day_without_an_answer_stays(self):
        p = self.make(); r, said = self.run_(p, self.listed({1920: [], 'silent': [D(2027, 1, 9)]}))
        self.assertEqual(r, [(1920, 'MUS 1920', [D(2027, 1, 16)])]); self.assertIn('no whole answer for 1', said)
        self.assertEqual(self.days(p, 'vr:1920_20270109'), [9])
    def test_too_many_and_nothing_goes(self):
        p = self.make(more=2); before = open(p, 'rb').read(); r, said = self.run_(p, self.listed({1920: [], 1009: []}))
        self.assertEqual(r, []); self.assertIn('NOTHING taken out', said); self.assertEqual(open(p, 'rb').read(), before)


if __name__ == '__main__': unittest.main()
