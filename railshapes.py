# Trains along the real tracks (1.2, 10.12; owner: "the trains are drawn as straight lines – show
# the railway on the map"). Sweden's train feed gives shapes made of the stops only (10 stops, 10
# points) and Norway's lacks them on a third of its trains, so the app joined stations with straight
# lines across lakes and forests. OpenStreetMap has the tracks (railway=rail ways – the lines Apple's
# map draws, © OSM contributors, ODbL). For each train trip whose shape is only its stops: every hop
# between two stations takes the shortest way along the tracks (A* over the OSM track graph, both
# stations within 400 m of a track). A hop whose track way is far longer than the straight line
# (more than 1.6 × + 3 km: a wrong branch, a missing piece of track) stays straight. One shape per
# stop sequence; the zip is rewritten in place. A trip with a real shape keeps it.
#
# usage: python3 -I railshapes.py <region.zip> <tracks.json>
#        python3 -I railshapes.py --fetch <south,west,north,east> <tracks.json>   (OSM tracks)
import sys, os, json, csv, io, zipfile, math, hashlib, time, heapq, urllib.request, urllib.parse, urllib.error

RAIL = {'2', '100', '101', '102', '103', '105', '106', '107', '109', '116', '117'}
NEAR = 400.0      # m: a station "on" a track
DETOUR = 1.6      # a hop along the tracks may be at most this × the straight line …
SLACK = 3000.0    # … plus this many metres

def dist(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * k)

def fetch(bbox, out):
    """OSM running tracks in the box (no yards, sidings or spurs) → {"nodes": {id: [lat, lon]},
    "ways": [[id, …], …]}. Retries; raises if nothing answered."""
    q = (f'[out:json][timeout:600][maxsize:1073741824];'
         f'way["railway"="rail"]["service"!~"yard|siding|spur"]({bbox});out geom;')
    urls = ['https://overpass-api.de/api/interpreter', 'https://overpass.private.coffee/api/interpreter',
            'https://maps.mail.ru/osm/tools/overpass/api/interpreter']
    for attempt in range(6):
        for u in urls:
            try:
                req = urllib.request.Request(u, data=urllib.parse.urlencode({'data': q}).encode(),
                                             headers={'User-Agent': 'hophio-data (railway lines for an open timetable app)'})
                try:
                    with urllib.request.urlopen(req, timeout=900) as r:
                        d = json.load(r)
                except urllib.error.URLError:
                    # Python without the system's certificates (a Mac): the same request by curl.
                    import subprocess
                    d = json.loads(subprocess.run(['curl', '-sSf', '--max-time', '900', '-A', 'hophio-data (railway lines for an open timetable app)',
                                                   '--data-urlencode', 'data=' + q, u], check=True, capture_output=True).stdout)
                nodes, ways = {}, []
                for e in d['elements']:
                    if not e.get('geometry') or len(e.get('nodes', [])) != len(e['geometry']): continue
                    for n, p in zip(e['nodes'], e['geometry']):
                        nodes[n] = (round(p['lat'], 5), round(p['lon'], 5))
                    ways.append(e['nodes'])
                if ways:
                    json.dump({'nodes': nodes, 'ways': ways}, open(out, 'w'), separators=(',', ':'))
                    return len(ways)
            except Exception:
                pass
        time.sleep(20 * (attempt + 1))
    raise RuntimeError('overpass: no answer')

class Tracks:
    def __init__(self, d):
        self.pt = {int(k): tuple(v) for k, v in d['nodes'].items()}
        self.adj = {}
        for w in d['ways']:
            for a, b in zip(w, w[1:]):
                if a not in self.pt or b not in self.pt: continue
                l = dist(self.pt[a], self.pt[b])
                self.adj.setdefault(a, []).append((b, l))
                self.adj.setdefault(b, []).append((a, l))
        # Grid (≈1 km) of track nodes for "which tracks pass near this station".
        self.grid = {}
        for n, p in self.pt.items():
            if n in self.adj: self.grid.setdefault((round(p[0] * 100), round(p[1] * 50)), []).append(n)

    def near(self, p):
        """Track nodes within NEAR of p, each with its distance."""
        gx, gy = round(p[0] * 100), round(p[1] * 50)
        out = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for n in self.grid.get((gx + dx, gy + dy), ()):
                    d = dist(p, self.pt[n])
                    if d <= NEAR: out.append((d, n))
        return out

    def hop(self, a, b):
        """The way along the tracks from station a to station b ([(lat, lon), …]), or None."""
        starts, ends = self.near(a), self.near(b)
        if not starts or not ends: return None
        straight = dist(a, b)
        limit = straight * DETOUR + SLACK
        goal = {n: d for d, n in ends}
        h = lambda n: dist(self.pt[n], b)
        # Leaving a station from a track 300 m off counts double, so the nearer track wins.
        g = {n: 2 * d for d, n in starts}
        prev = {}
        heap = [(g[n] + h(n), g[n], n) for n in g]
        heapq.heapify(heap)
        best, bestn = math.inf, None
        while heap:
            f, gn, n = heapq.heappop(heap)
            if f >= best or f > limit + 2 * NEAR: break
            if gn > g.get(n, math.inf): continue
            if n in goal and gn + 2 * goal[n] < best:
                best, bestn = gn + 2 * goal[n], n
            for m, l in self.adj.get(n, ()):
                gm = gn + l
                if gm < g.get(m, math.inf):
                    g[m] = gm; prev[m] = n
                    heapq.heappush(heap, (gm + h(m), gm, m))
        if bestn is None: return None
        path = [bestn]
        while path[-1] in prev: path.append(prev[path[-1]])
        line = [self.pt[n] for n in reversed(path)]
        length = sum(dist(p, q) for p, q in zip(line, line[1:]))
        if length > limit: return None
        return line

GAP = 3000.0      # m: two points of an operator's line this far apart may be a missing piece (19.12)

def bridged(line, tracks, known):
    """19.12: a drawn line with a piece left out (Öresundståg Falkenberg – Halmstad, 35 km straight; 13 % of
    Sweden's trains): that piece takes the tracks, the rest stays the operator's. None: nothing to add –
    no such piece, no way along the tracks, or the track really is straight there."""
    out, added = [line[0]], False
    for a, b in zip(line, line[1:]):
        if dist(a, b) > GAP:
            if (a, b) not in known:
                part = tracks.hop(a, b)
                known[(a, b)] = part if part and any(off(p, a, b) > 60 for p in part) else None
            if known[(a, b)]: out += known[(a, b)]; added = True
        out.append(b)
    return thin(out) if added else None

def off(p, a, b):
    """Metres from p to the straight line a–b."""
    k = math.cos(math.radians(p[0]))
    ax, ay, bx, by = (a[1] - p[1]) * 111320 * k, (a[0] - p[0]) * 111320, (b[1] - p[1]) * 111320 * k, (b[0] - p[0]) * 111320
    d = math.hypot(bx - ax, by - ay)
    return abs(ax * by - ay * bx) / d if d else math.hypot(ax, ay)

def rewrite(zpath, tracks):
    z = zipfile.ZipFile(zpath)
    names = z.namelist()
    read = lambda n: list(csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8-sig')))
    rail = {r['route_id'] for r in read('routes.txt') if r.get('route_type', '').strip() in RAIL}
    trips = read('trips.txt')
    todo = {t['trip_id'] for t in trips if t['route_id'] in rail}
    if not todo:
        return 0, 0, 0
    seq = {}
    for r in read('stop_times.txt'):
        if r['trip_id'] in todo: seq.setdefault(r['trip_id'], []).append((int(r['stop_sequence']), r['stop_id']))
    # A shape is "only the stops" when it has no more points than the trip has stops (+2).
    npts = {}
    if 'shapes.txt' in names:
        for r in read('shapes.txt'): npts[r['shape_id']] = npts.get(r['shape_id'], 0) + 1
    shape_id = {t['trip_id']: (t.get('shape_id') or '').strip() for t in trips if t['trip_id'] in todo}
    drawn = {shape_id[t] for t in todo if t in seq and npts.get(shape_id[t], 0) > len(seq[t]) + 2}
    todo = {t for t in todo if t in seq and npts.get(shape_id[t], 0) <= len(seq[t]) + 2}
    # Lines the operator drew, with a piece missing: only that piece.
    filled = {}
    if drawn:
        pts_of = {}
        for r in read('shapes.txt'):
            if r['shape_id'] in drawn: pts_of.setdefault(r['shape_id'], []).append((int(float(r['shape_pt_sequence'])), (float(r['shape_pt_lat']), float(r['shape_pt_lon']))))
        known = {}
        for sid, p in pts_of.items():
            line = bridged([q for _, q in sorted(p)], tracks, known)
            if line: filled[sid] = ('railg_' + hashlib.sha1(sid.encode()).hexdigest()[:12], line)
        if filled: print(f'{os.path.basename(zpath)}: {len(filled)} drawn train lines had a piece missing – on the tracks now')
    if not todo and not filled:
        return 0, 0, 0
    stops = {s['stop_id']: (float(s['stop_lat']), float(s['stop_lon'])) for s in read('stops.txt') if s.get('stop_lat')}
    hops, shapes, shape_of = {}, {}, {}
    for t in todo:
        ids = tuple(x[1] for x in sorted(seq[t]))
        if ids not in shape_of:
            pts = [p for p in (stops.get(i) for i in ids) if p]
            line = [pts[0]] if pts else []
            on = 0
            for a, b in zip(pts, pts[1:]):
                if (a, b) not in hops: hops[(a, b)] = tracks.hop(a, b)
                part = hops[(a, b)]
                if part: on += 1; line += part
                line.append(b)
            sid = 'rail_' + hashlib.sha1('|'.join(ids).encode()).hexdigest()[:12]
            # Only when the tracks were found for at least one hop – else it stays as it was.
            shape_of[ids] = sid if on else None
            if on: shapes[sid] = thin(line)
        shape_of[t] = shape_of[ids]
    used = set()
    for t in trips:
        v = shape_of.get(t['trip_id'])
        if isinstance(v, str): t['shape_id'] = v; used.add(v)
        elif t['route_id'] in rail and (t.get('shape_id') or '').strip() in filled: t['shape_id'] = filled[t['shape_id'].strip()][0]
    shapes = {k: v for k, v in shapes.items() if k in used}
    shapes.update(filled.values())
    tmp = zpath + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as out:
        for n in names:
            if n in ('trips.txt', 'shapes.txt'): continue
            out.writestr(n, z.read(n))
        b = io.StringIO()
        fields = list(trips[0].keys()) if 'shape_id' in trips[0] else list(trips[0].keys()) + ['shape_id']
        w = csv.DictWriter(b, fieldnames=fields, lineterminator='\n', extrasaction='ignore'); w.writeheader(); w.writerows(trips)
        out.writestr('trips.txt', b.getvalue())
        b = io.StringIO()
        old = z.read('shapes.txt').decode('utf-8-sig') if 'shapes.txt' in names else 'shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n'
        b.write(old if old.endswith('\n') else old + '\n')
        for sid, line in shapes.items():
            for i, (la, lo) in enumerate(line):
                b.write(f'{sid},{la:.5f},{lo:.5f},{i}\n')
        out.writestr('shapes.txt', b.getvalue())
    os.replace(tmp, zpath)
    found = sum(1 for v in hops.values() if v)
    return len(used), found, len(hops)

def thin(line, tol=8.0):
    """Drops points that lie within tol metres of the line through their neighbours (the tracks
    have a point every few metres in curves); keeps the first and the last."""
    if len(line) < 3: return line
    keep = [line[0]]
    for i in range(1, len(line) - 1):
        a, p, c = keep[-1], line[i], line[i + 1]
        ac = dist(a, c)
        if ac < 1: continue
        # Distance of p from the segment a–c (flat, metres).
        k = math.cos(math.radians(p[0]))
        ax, ay = (a[1] - p[1]) * 111320 * k, (a[0] - p[0]) * 111320
        cx, cy = (c[1] - p[1]) * 111320 * k, (c[0] - p[0]) * 111320
        off = abs(ax * cy - ay * cx) / ac
        if off > tol or dist(a, p) > 2000: keep.append(p)
    keep.append(line[-1])
    return keep

if __name__ == '__main__':
    if sys.argv[1] == '--fetch':
        print(fetch(sys.argv[2], sys.argv[3]), 'track ways')
    else:
        t0 = time.time()
        n, f, h = rewrite(sys.argv[1], Tracks(json.load(open(sys.argv[2]))))
        print(f'{n} train shapes along the tracks · {f} of {h} hops on OSM tracks · {time.time() - t0:.0f} s')
