import csv, datetime, io, os, sys, tempfile, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import restdays
D = datetime.date


class RestDays(unittest.TestCase):
    def test_the_operators_own_list(self):   # the page, 2026 and 2027 (its Midsummer 2027 says July – a slip, it is 25 and 26 June)
        page26 = {(1, 1), (1, 6), (4, 3), (4, 6), (5, 1), (5, 14), (6, 19), (6, 20), (10, 31), (12, 24), (12, 25), (12, 26)}
        page27 = {(1, 1), (1, 6), (3, 26), (3, 29), (5, 1), (5, 6), (6, 25), (6, 26), (11, 6), (12, 6), (12, 24), (12, 25)}
        for y, page in ((2026, page26), (2027, page27)):
            ours = {(d.month, d.day) for d in restdays.rest_days(y)}; self.assertLessEqual(page, ours)
            self.assertTrue(all(D(y, *q).weekday() == 6 or (y, q) == (2027, (12, 26)) for q in ours - page), ours - page)
    def test_only_this_source_and_only_days_not_marked(self):
        p = os.path.join(tempfile.mkdtemp(), 'a.zip')
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                       'harma:MP,1,1,1,1,1,0,0,20240808,20271231\nharma:LA,0,0,0,0,0,1,0,20240808,20271231\nwaltti1:MP,1,1,1,1,1,0,0,20240808,20271231\n')
            z.writestr('calendar_dates.txt', 'service_id,date,exception_type\nharma:MP,20261224,2\nharma:MP,20270106,1\nharma:one~days,20270101,1\n')
            z.writestr('trips.txt', 'route_id,service_id,trip_id\n1,harma:MP,a\n1,harma:MP,b\n1,harma:LA,c\n1,waltti1:MP,d\n1,harma:one~days,e\n')
        self.assertEqual(restdays.drop(p, D(2026, 12, 22), 30), [(D(2026, 12, 25), 2), (D(2026, 12, 26), 1), (D(2027, 1, 1), 2)])
        with zipfile.ZipFile(p) as z: got = {tuple(r.values()) for r in csv.DictReader(io.TextIOWrapper(z.open('calendar_dates.txt'), 'utf-8'))}
        self.assertEqual(got, {('harma:MP', '20261224', '2'), ('harma:MP', '20270106', '1'), ('harma:one~days', '20270101', '1'),
                               ('harma:MP', '20261225', '2'), ('harma:LA', '20261226', '2'), ('harma:MP', '20270101', '2')})
        self.assertEqual(restdays.drop(p, D(2026, 12, 22), 30), [])


if __name__ == '__main__': unittest.main()
