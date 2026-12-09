# slice.py drops stops with a wrong point (02.12 stop audit: Väse station at lat 5.96,
# Prästgatan at lon -0.62): they leave stops.txt and stop_times.txt, the trips they were on stay
# with the rest of their stops, and a trip left with one stop is dropped. Self-contained.
import unittest, zipfile, csv, os, subprocess, sys, tempfile, json

HERE = os.path.dirname(os.path.abspath(__file__))

def feed(path):
    stops = ('stop_id,stop_name,stop_lat,stop_lon\n'
             'A,Karlstad,59.38,13.50\nB,Kil,59.50,13.32\n'
             '9022050000287004,Väse station,5.957212,14.803992\n'
             '9022050047034001,Prästgatan,59.088137,-0.621839\n'
             'Z,Null island,0,0\n')
    st = 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
    for i, s in enumerate(['A', '9022050000287004', 'B']): st += f'T1,08:0{i}:00,08:0{i}:00,{s},{i + 1}\n'
    for i, s in enumerate(['A', '9022050047034001', 'Z']): st += f'T2,09:0{i}:00,09:0{i}:00,{s},{i + 1}\n'
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Stockholm\n')
        z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR1,A,1,3\n')
        z.writestr('trips.txt', 'route_id,service_id,trip_id\nR1,S,T1\nR1,S,T2\n')
        z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                                   'S,1,1,1,1,1,1,1,20261201,20261231\n')
        z.writestr('stops.txt', stops); z.writestr('stop_times.txt', st)

class SliceBadStops(unittest.TestCase):
    def test_bad_points_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'sweden3.zip'); feed(fz)
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Varmland'}, 'geometry': {'type': 'Polygon',
                       'coordinates': [[[11, 58], [15, 58], [15, 61], [11, 61], [11, 58]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'se', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            rows = lambda f: list(csv.DictReader(open(os.path.join(out, 'Varmland', f), encoding='utf-8')))
            self.assertEqual(sorted(r['stop_id'] for r in rows('stops.txt')), ['sweden3:A', 'sweden3:B'])
            self.assertEqual([(r['trip_id'], r['stop_id']) for r in rows('stop_times.txt')],
                             [('sweden3:T1', 'sweden3:A'), ('sweden3:T1', 'sweden3:B')])
            self.assertEqual([r['trip_id'] for r in rows('trips.txt')], ['sweden3:T1'])

    def test_station_far_from_quays_moved(self):
        # 04.12: Prästgatan's station sat in Norway (lon 7.61) while its quay is in Dalarna.
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'sweden3.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\nA,X,https://x,Europe/Stockholm\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_type\nR1,A,1,3\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id\nR1,S,T1\n')
                z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                                           'S,1,1,1,1,1,1,1,20261201,20261231\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n'
                                        'P,Prästgatan,59.883990,7.614356,1,\nQ,Prästgatan,60.145157,14.161113,0,P\n'
                                        'K,Kil,59.50,13.32,1,\nK1,Kil,59.501,13.321,0,K\n')
                z.writestr('stop_times.txt', 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
                                             'T1,08:00:00,08:00:00,Q,1\nT1,08:10:00,08:10:00,K1,2\n')
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Varmland'}, 'geometry': {'type': 'Polygon',
                       'coordinates': [[[11, 58], [15, 58], [15, 61], [11, 61], [11, 58]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'se', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            st = {r['stop_id']: r for r in csv.DictReader(open(os.path.join(out, 'Varmland', 'stops.txt'), encoding='utf-8'))}
            self.assertEqual((st['sweden3:P']['stop_lat'], st['sweden3:P']['stop_lon']), ('60.145157', '14.161113'))
            self.assertEqual((st['sweden3:K']['stop_lat'], st['sweden3:K']['stop_lon']), ('59.50', '13.32'))

if __name__ == '__main__':
    unittest.main()

class SliceTrainLines(unittest.TestCase):
    # 09.12 (Sergei, variant Б): Swedish train numbers fold into lines; the number stays on the trip.
    def test_train_numbers_fold_into_lines(self):
        with tempfile.TemporaryDirectory() as d:
            fz = os.path.join(d, 'sweden3.zip')
            with zipfile.ZipFile(fz, 'w') as z:
                z.writestr('agency.txt', 'agency_id,agency_name,agency_url,agency_timezone\n186,186,https://x,Europe/Stockholm\n'
                                         'SJ,SJ AB,https://x,Europe/Stockholm\nV,Vy Tåg AB,https://x,Europe/Stockholm\n')
                z.writestr('routes.txt', 'route_id,agency_id,route_short_name,route_long_name,route_type\n'
                                         'P1,186,1757,Pågatåg,106\nP2,186,1554,Pågatåg,106\n'
                                         'O1,186,804,Ø Göteborg-Halmstad-Malmö-København,100\n'
                                         'S1,SJ,482,,101\nV1,V,30,Oslo-Kornsjø-Gøteborg,101\nB1,186,5,,3\n')
                z.writestr('trips.txt', 'route_id,service_id,trip_id\nP1,S,T1\nP2,S,T2\nO1,S,T3\nS1,S,T4\nV1,S,T5\nB1,S,T6\n')
                z.writestr('calendar.txt', 'service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n'
                                           'S,1,1,1,1,1,1,1,20261201,20261231\n')
                z.writestr('stops.txt', 'stop_id,stop_name,stop_lat,stop_lon\nA,Karlstad,59.38,13.50\nB,Kil,59.50,13.32\n')
                st = 'trip_id,arrival_time,departure_time,stop_id,stop_sequence\n'
                for t in ['T1', 'T2', 'T3', 'T4', 'T5', 'T6']: st += f'{t},08:00:00,08:00:00,A,1\n{t},08:10:00,08:10:00,B,2\n'
                z.writestr('stop_times.txt', st)
            geo = os.path.join(d, 'r.geojson')
            json.dump({'features': [{'properties': {'n': 'Varmland'}, 'geometry': {'type': 'Polygon',
                       'coordinates': [[[11, 58], [15, 58], [15, 61], [11, 61], [11, 58]]]}}]}, open(geo, 'w'))
            out = os.path.join(d, 'out')
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'slice.py'), 'se', geo, 'n', out, fz],
                           check=True, capture_output=True, env={**os.environ, 'START': '20261201', 'DAYS': '30'})
            rows = lambda b, f: list(csv.DictReader(open(os.path.join(out, b, f), encoding='utf-8')))
            names = sorted(r['route_short_name'] for r in rows('se_trains', 'routes.txt'))
            self.assertEqual(names, sorted(['Pågatåg', 'Öresundståg', 'SJ', 'Vy']))
            trips = {r['trip_id']: r for r in rows('se_trains', 'trips.txt')}
            self.assertEqual(trips['sweden3:T1']['route_id'], trips['sweden3:T2']['route_id'])
            self.assertEqual(trips['sweden3:T1']['trip_short_name'], '1757')
            self.assertEqual(trips['sweden3:T4']['trip_short_name'], '482')
            self.assertEqual([r['route_short_name'] for r in rows('Varmland', 'routes.txt')], ['5'])   # buses untouched
