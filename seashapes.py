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
JOIN = 400.0   # m: two lanes this close at a node are one water (17.12: they cross without a shared point)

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

    def graph(self, loose=False):
        """The ways as one network: they meet where they share a point (a lane drawn in pieces, a
        branch to an island pier). Built on the first hop no single way covers."""
        if loose and not hasattr(self, 'loose'):
            strict = self.graph()
            self.loose = {p: list(v) for p, v in strict.items()}
            # 17.12 (B320, Bergsfjord – Sandland): lanes cross or end beside each other without a
            # shared point – a boat changes from one to the other there.
            cells = {}
            for p in strict: cells.setdefault((round(p[0] * 200), round(p[1] * 100)), []).append(p)
            for p in strict:
                gx, gy = round(p[0] * 200), round(p[1] * 100)
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        for q in cells.get((gx + dx, gy + dy), ()):
                            if q != p and dist(p, q) <= JOIN: self.loose[p].append((q, dist(p, q)))
        if loose: return self.loose
        if not hasattr(self, 'next'):
            self.next = {}
            for w in self.ways:
                for p, q in zip(w, w[1:]):
                    d = dist(p, q)
                    self.next.setdefault(tuple(p), []).append((tuple(q), d))
                    self.next.setdefault(tuple(q), []).append((tuple(p), d))
        return self.next

    def joined(self, a, b, loose=False):
        """The shortest way a→b over joined ferry ways, or None: both piers within NEAR of the
        network, no longer than DETOUR times the straight line."""
        g = self.graph(loose)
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

ROUND = 150.0  # m: how far before and after a corner a ship begins and ends its turn

def rounded(line, piers):
    """19.12 (Sergei, line 80 at Saltsjöqvarn: straight, then a right angle): OSM draws a lane with
    few points and a ship does not turn on the spot. Corners at sea become short curves (at most about
    50 m inside the corner); at a pier the line stays as it is."""
    out = []
    for i, p in enumerate(line):
        if 0 < i < len(line) - 1:
            a, b = line[i - 1], line[i + 1]
            la, lb = dist(a, p), dist(p, b)
            if la > 40 and lb > 40 and all(dist(p, s) > 60 for s in piers):
                k = math.cos(math.radians(p[0]))
                u = ((p[0] - a[0]) * 111320, (p[1] - a[1]) * 111320 * k)
                v = ((b[0] - p[0]) * 111320, (b[1] - p[1]) * 111320 * k)
                turn = math.degrees(math.acos(max(-1, min(1, (u[0] * v[0] + u[1] * v[1]) / (math.hypot(*u) * math.hypot(*v))))))
                if 20 < turn < 160:
                    fa, fb = min(ROUND, la * .45) / la, min(ROUND, lb * .45) / lb
                    s = (p[0] + (a[0] - p[0]) * fa, p[1] + (a[1] - p[1]) * fa)
                    e = (p[0] + (b[0] - p[0]) * fb, p[1] + (b[1] - p[1]) * fb)
                    for n in range(7):
                        t = n / 6
                        out.append(tuple((1 - t) ** 2 * s[c] + 2 * t * (1 - t) * p[c] + t * t * e[c] for c in (0, 1)))
                    continue
        out.append(p)
    return out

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
    # Our own line from an earlier run is not the operator's: it is drawn anew.
    shape = {k: '' if v.startswith('sea_') else v for k, v in shape.items()}
    drawn, wanted = {}, set(shape.values()) - {''}
    if wanted and 'shapes.txt' in names:
        with z.open('shapes.txt') as f:
            for r in csv.DictReader(io.TextIOWrapper(f, 'utf-8-sig')):
                if r['shape_id'] in wanted: drawn.setdefault(r['shape_id'], []).append((int(r['shape_pt_sequence']), float(r['shape_pt_lat']), float(r['shape_pt_lon'])))
    drawn = {k: [(a, b) for _, a, b in sorted(v)] for k, v in drawn.items()}
    points = {k: len(v) for k, v in drawn.items()}
    if not todo:
        return 0, 0
    stops = {s['stop_id']: (float(s['stop_lat']), float(s['stop_lon'])) for s in read('stops.txt') if s.get('stop_lat')}
    seq = {}
    for r in read('stop_times.txt'):
        if r['trip_id'] in todo: seq.setdefault(r['trip_id'], []).append((int(r['stop_sequence']), r['stop_id']))
    # 17.12: the way another run of the operator's draws between the same two piers (either way
    # round), for a hop without a lane: B320 has a line on some of its runs and none on the others.
    known = {}
    for t, s in seq.items():
        line = drawn.get(shape.get(t, ''))
        ids = [x[1] for x in sorted(s) if x[1] in stops]
        if not line or len(line) <= len(ids): continue
        at = 0
        for a, b in zip(ids, ids[1:]):
            i = min(range(at, len(line)), key=lambda k: dist(line[k], stops[a]))
            j = min(range(i, len(line)), key=lambda k: dist(line[k], stops[b]))
            at = j
            if (a, b) in known or j - i < 2 or dist(line[i], stops[a]) > NEAR or dist(line[j], stops[b]) > NEAR: continue
            known[(a, b)] = line[i:j + 1]; known.setdefault((b, a), line[i:j + 1][::-1])
    shapes, shape_of, matched, hops = {}, {}, 0, 0
    for t, s in seq.items():
        ids = tuple(x[1] for x in sorted(s))
        if ids not in shape_of:
            here = [i for i in ids if i in stops]
            pts = [stops[i] for i in here]
            line = [pts[0]] if pts else []
            bare = list(line)      # for a run without a shape: every hop there is
            all_on_lanes, some, any_way = True, False, False
            for ia, ib in zip(here, here[1:]):
                a, b = stops[ia], stops[ib]
                hops += 1
                part = lanes.hop(a, b)
                way = part or known.get((ia, ib)) or lanes.joined(a, b, loose=True)
                if way: bare += way; any_way = True
                bare.append(b)
                if part: matched += 1; line += part; some = True
                else: all_on_lanes = False
                line.append(b)
            sid = 'sea_' + hashlib.sha1('|'.join(ids).encode()).hexdigest()[:12]
            shape_of[ids] = (sid, all_on_lanes, some and len(pts), any_way)
            shapes[sid] = rounded(line, pts); shapes[sid + 'w'] = rounded(bare, pts)
        sid, full, piers, any_way = shape_of[ids]
        plain = piers and shape.get(t) and points.get(shape[t], 0) <= piers
        # An operator's real shape is replaced only by a line on the lanes end to end. 17.12 (Sergei:
        # B320 across the mountains): a run WITHOUT a shape takes every hop there is – before, one
        # hop without a lane left all ten straight. A hop with none stays the plain line it was.
        if not shape.get(t):
            if any_way: shape_of[t] = sid + 'w'
        elif full or plain: shape_of[t] = sid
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
