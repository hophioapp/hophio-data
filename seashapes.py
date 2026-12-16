# Ferry lines along their real sea lanes (1.2, 02.12; owner: "the ferries cross straight over
# islands – they must follow the ferry lines on the map"). Sweden's and other feeds give ferries
# no shapes, so the app drew pier-to-pier straight lines – a web over the archipelago.
# OpenStreetMap has the ferry routes (route=ferry ways – the lines Apple's map draws, © OSM
# contributors, ODbL). For each ferry trip without a shape: every hop between two piers takes the
# part of an OSM ferry way that passes both piers (within 500 m). A trip gets the new shape only when
# EVERY hop is on a lane; otherwise it keeps what it had. One shape per stop sequence; the zip is
# rewritten in place.
#
# usage: python3 -I seashapes.py <region.zip> <lanes.json>
#        python3 -I seashapes.py --fetch <south,west,north,east> <lanes.json>   (OSM ferry ways)
import sys, os, json, csv, io, zipfile, math, hashlib, heapq, time, urllib.request, urllib.parse

NEAR = 500.0   # m: a pier "on" a way
DETOUR = 2.0   # a hop over joined ways: at most this many times the straight distance (+1 km)

def is_ferry(route_type):
    """4 and the extended types 1000–1021 (water) and 1200 (ferry). 16.12: only 4, 1000 and 1200
    were read, and Norway writes 1004 (car ferry) and 1014 (express boat) – every Norwegian boat
    kept its pier-to-pier straight line across the islands (Grytåga – Forvik)."""
    t = (route_type or '').strip()
    return t == '4' or t == '1200' or (len(t) == 4 and t.startswith('10'))

def dist(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * k)

def fetch(bbox, out):
    """OSM route=ferry ways in the box → [[(lat,lon),…],…]. Retries; raises if nothing answered."""
    q = f'[out:json][timeout:180];way["route"="ferry"]({bbox});out geom;'
    urls = ['https://overpass-api.de/api/interpreter', 'https://overpass.private.coffee/api/interpreter',
            'https://maps.mail.ru/osm/tools/overpass/api/interpreter']
    for attempt in range(6):
        for u in urls:
            try:
                req = urllib.request.Request(u, data=urllib.parse.urlencode({'data': q}).encode(),
                                             headers={'User-Agent': 'hophio-data (ferry lanes for an open timetable app)'})
                with urllib.request.urlopen(req, timeout=240) as r:
                    d = json.load(r)
                ways = [[(round(p['lat'], 5), round(p['lon'], 5)) for p in e['geometry']] for e in d['elements'] if e.get('geometry')]
                if ways:
                    json.dump(ways, open(out, 'w'))
                    return len(ways)
            except Exception:
                pass
        time.sleep(20 * (attempt + 1))
    raise RuntimeError('overpass: no answer')

END = (999.0, 999.0)   # the goal's own node

class Lanes:
    def __init__(self, ways):
        self.ways = ways
        # Coarse grid (≈2 km) of way points for quick "which ways pass near here".
        self.grid = {}
        for wi, w in enumerate(ways):
            for pi, p in enumerate(w):
                self.grid.setdefault((round(p[0] * 50), round(p[1] * 25)), set()).add(wi)

    def near_ways(self, p):
        gx, gy = round(p[0] * 50), round(p[1] * 25)
        out = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                out |= self.grid.get((gx + dx, gy + dy), set())
        return out

    def closest(self, w, p):
        best = (1e18, -1)
        for i, q in enumerate(w):
            d = dist(p, q)
            if d < best[0]: best = (d, i)
        return best

    def hop(self, a, b):
        """The part of one OSM ferry way that passes a and b (in order a→b), or None."""
        best = None
        for wi in self.near_ways(a) & self.near_ways(b):
            w = self.ways[wi]
            da, ia = self.closest(w, a)
            db, ib = self.closest(w, b)
            if da > NEAR or db > NEAR or ia == ib: continue
            part = w[ia:ib + 1] if ia < ib else list(reversed(w[ib:ia + 1]))
            score = da + db
            if best is None or score < best[0]: best = (score, part)
        return best[1] if best else self.joined(a, b)

    def graph(self):
        """The ways as one network: they meet where they share a point (a lane drawn in pieces, a
        branch to an island pier). Built on the first hop no single way covers."""
        if not hasattr(self, 'next'):
            self.next = {}
            for w in self.ways:
                for p, q in zip(w, w[1:]):
                    d = dist(p, q)
                    self.next.setdefault(tuple(p), []).append((tuple(q), d))
                    self.next.setdefault(tuple(q), []).append((tuple(p), d))
        return self.next

    def joined(self, a, b):
        """The shortest way a→b over joined ferry ways, or None: both piers within NEAR of the
        network, no longer than DETOUR times the straight line."""
        g = self.graph()
        def near(p):
            out = {}
            for wi in self.near_ways(p):
                d, i = self.closest(self.ways[wi], p)
                if d <= NEAR: out[tuple(self.ways[wi][i])] = d
            return out
        start, goal = near(a), near(b)
        if not start or not goal: return None
        limit = dist(a, b) * DETOUR + 1000
        best, prev, done = dict(start), {}, set()
        heap = [(d, p) for p, d in start.items()]
        heapq.heapify(heap)
        end = None
        while heap:
            d, p = heapq.heappop(heap)
            if p == END: end = p; break
            if p in done or d > limit: continue
            done.add(p)
            if p in goal and d + goal[p] < best.get(END, 1e18):
                best[END] = d + goal[p]; prev[END] = p; heapq.heappush(heap, (best[END], END))
            for q, l in g.get(p, ()):
                if d + l < best.get(q, 1e18):
                    best[q] = d + l; prev[q] = p; heapq.heappush(heap, (d + l, q))
        if end is None or best[END] > limit: return None
        line, p = [], prev[END]
        while p is not None: line.append(p); p = prev.get(p)
        line.reverse()
        return line if len(line) > 1 else None

def rewrite(zpath, lanes):
    z = zipfile.ZipFile(zpath)
    names = z.namelist()
    read = lambda n: list(csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8-sig')))
    routes = {r['route_id']: r for r in read('routes.txt')}
    ferry = {k for k, r in routes.items() if is_ferry(r.get('route_type'))}
    trips = read('trips.txt')
    # Every ferry trip: one without a shape gets the lanes (straight where there is none); one
    # with the operator's shape gets them only when EVERY hop is on an OSM lane (02.12: Sweden's
    # operator shapes are coarse zigzags across islands – the map's ferry lines are better).
    todo = {t['trip_id'] for t in trips if t['route_id'] in ferry}
    # 16.12: an operator "shape" that is only the piers joined (Entur draws the boats so) says
    # nothing about the way: there the hops that have a lane take it, the others stay straight.
    shape = {t['trip_id']: (t.get('shape_id') or '').strip() for t in trips if t['trip_id'] in todo}
    points, wanted = {}, set(shape.values()) - {''}
    if wanted and 'shapes.txt' in names:
        with z.open('shapes.txt') as f:
            for r in csv.DictReader(io.TextIOWrapper(f, 'utf-8-sig')):
                if r['shape_id'] in wanted: points[r['shape_id']] = points.get(r['shape_id'], 0) + 1
    if not todo:
        return 0, 0
    stops = {s['stop_id']: (float(s['stop_lat']), float(s['stop_lon'])) for s in read('stops.txt') if s.get('stop_lat')}
    seq = {}
    for r in read('stop_times.txt'):
        if r['trip_id'] in todo: seq.setdefault(r['trip_id'], []).append((int(r['stop_sequence']), r['stop_id']))
    shapes, shape_of, matched, hops = {}, {}, 0, 0
    for t, s in seq.items():
        ids = tuple(x[1] for x in sorted(s))
        if ids not in shape_of:
            pts = [p for p in (stops.get(i) for i in ids) if p]
            line = [pts[0]] if pts else []
            all_on_lanes, some = True, False
            for a, b in zip(pts, pts[1:]):
                hops += 1
                part = lanes.hop(a, b)
                if part: matched += 1; line += part; some = True
                else: all_on_lanes = False
                line.append(b)
            sid = 'sea_' + hashlib.sha1('|'.join(ids).encode()).hexdigest()[:12]
            shape_of[ids] = (sid, all_on_lanes, some and len(pts))
            shapes[sid] = line
        sid, full, piers = shape_of[ids]
        plain = piers and shape.get(t) and points.get(shape[t], 0) <= piers
        # Only a line that is on the map's lanes end to end (independent audit W15/T14: a hop with
        # no lane must not be drawn as if it were the real corridor). Otherwise the trip keeps
        # what it had – the operator's shape, or none (the app then joins the piers plainly).
        if full or plain: shape_of[t] = sid
    used = set()
    for t in trips:
        v = shape_of.get(t['trip_id'])
        if isinstance(v, str): t['shape_id'] = v; used.add(v)
    shapes = {k: v for k, v in shapes.items() if k in used}
    # Rewrite: trips.txt with shape ids, shapes.txt with the sea lanes added.
    tmp = zpath + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as out:
        for n in names:
            if n in ('trips.txt', 'shapes.txt'): continue
            out.writestr(n, z.read(n))
        b = io.StringIO()
        fields = list(trips[0].keys()) if 'shape_id' in trips[0] else list(trips[0].keys()) + ['shape_id']
        w = csv.DictWriter(b, fieldnames=fields, lineterminator='\n'); w.writeheader(); w.writerows(trips)
        out.writestr('trips.txt', b.getvalue())
        b = io.StringIO()
        old = z.read('shapes.txt').decode('utf-8-sig') if 'shapes.txt' in names else 'shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n'
        b.write(old if old.endswith('\n') else old + '\n')
        for sid, line in shapes.items():
            for i, (la, lo) in enumerate(line):
                b.write(f'{sid},{la:.5f},{lo:.5f},{i}\n')
        out.writestr('shapes.txt', b.getvalue())
    os.replace(tmp, zpath)
    return matched, hops

if __name__ == '__main__':
    if sys.argv[1] == '--fetch':
        print(fetch(sys.argv[2], sys.argv[3]), 'ferry ways')
    else:
        m, h = rewrite(sys.argv[1], Lanes(json.load(open(sys.argv[2]))))
        print(f'{m} of {h} ferry hops on OSM lanes')
