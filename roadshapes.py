# Bus runs without a drawn road (19.12, Sergei at Svolvær: "why are the bus lines straight, stop to stop?").
# The source file draws most runs of a line and leaves some out (Nordland: 238 of 3,352, the 743 22 of 54).
# A bare run takes every hop between two stops from
#   1. another run of the same file that drives the very same hop and is drawn;
#   2. Norway: Entur's journey planner, which draws every pattern hop by hop (open data, NLOD) – asked once a line.
# Only a run whose EVERY hop is found gets a line: the app still looks for the road itself where there is none.
#
# usage: python3 -I roadshapes.py <region.zip> [--entur]
import csv, hashlib, io, json, math, os, subprocess, sys, zipfile

NEAR = 80        # m: a stop further than this from the drawn line is not on it
ENTUR = 'https://api.entur.io/journey-planner/v3/graphql'


def is_bus(rt):
    rt = str(rt or '')
    return rt in ('3', '11') or (len(rt) == 3 and rt[0] in '27')


def dist(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot((a[0] - b[0]) * 110540, (a[1] - b[1]) * 111320 * k)


def length(line):
    return sum(dist(a, b) for a, b in zip(line, line[1:]))


def foot(p, a, b):
    """The nearest point to p on the segment a–b."""
    k = math.cos(math.radians(p[0]))
    ax, ay, bx, by, px, py = a[1] * k, a[0], b[1] * k, b[0], p[1] * k, p[0]
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    f = 0 if L == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L))
    return (ay + f * dy, (ax + f * dx) / k)


def cuts(line, pts):
    """The line cut at the stops, in order: a list of parts (None where a stop is off the line)."""
    at = []; i = 0; q0 = None
    for p in pts:
        best = None
        for k in range(i, len(line) - 1):
            q = foot(p, line[k], line[k + 1])
            if q0 is not None and k == i and dist(q, line[k]) < dist(q0, line[k]): q = q0      # never backwards
            d = dist(p, q)
            if best is None or d < best[0] - 1: best = (d, k, q)
            # The first pass by the stop is the one (a loop comes by again).
            if best[0] < 25 and d > 150: break
        if best is None or best[0] > NEAR: at.append(None); continue
        at.append(best); i = best[1]; q0 = best[2]
    out = []
    for a, b in zip(at, at[1:]):
        if a is None or b is None: out.append(None); continue
        out.append([a[2]] + line[a[1] + 1:b[1] + 1] + [b[2]])
    return out


def sound(part, a, b):
    """A part that goes from a to b and is no wild detour."""
    if not part or len(part) < 2 or dist(part[0], a) > NEAR or dist(part[-1], b) > NEAR: return False
    # The planner joins the stops of some coaches by a ruler too (N132, 274 km): that is no road.
    if len(part) <= 2 and dist(a, b) > 1500 or max(dist(p, q) for p, q in zip(part, part[1:])) > 6000: return False
    return length(part) <= max(1500, 6 * dist(a, b))


def decode(s):
    """Google's encoded polyline."""
    out = []; i = la = lo = 0
    while i < len(s):
        d = []
        for _ in range(2):
            sh = r = 0
            while True:
                c = ord(s[i]) - 63; i += 1; r |= (c & 31) << sh; sh += 5
                if c < 32: break
            d.append(~(r >> 1) if r & 1 else r >> 1)
        la += d[0]; lo += d[1]; out.append((la / 1e5, lo / 1e5))
    return out


def ask_entur(line):
    """{(from quay, to quay): points} of one line; {} when it does not answer."""
    q = '{line(id:"%s"){journeyPatterns{stopToStopGeometries{fromQuay{id} toQuay{id} pointsOnLink{points}}}}}' % line
    r = subprocess.run(['curl', '-s', '-m', '60', ENTUR, '-H', 'ET-Client-Name: transit-timetables', '-H', 'Content-Type: application/json',
                        '-d', json.dumps({'query': q})], capture_output=True, text=True).stdout
    out = {}
    try:
        for p in json.loads(r)['data']['line']['journeyPatterns']:
            for g in p['stopToStopGeometries'] or []:
                if g and g['fromQuay'] and g['toQuay'] and g['pointsOnLink'] and g['pointsOnLink']['points']:
                    out.setdefault((g['fromQuay']['id'], g['toQuay']['id']), decode(g['pointsOnLink']['points']))
    except (ValueError, KeyError, TypeError): return {}
    return out


def fill(zpath, ask=None):
    """→ (bare bus runs, runs given a line, hops taken from the planner)."""
    z = zipfile.ZipFile(zpath); names = z.namelist()
    read = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8-sig')) if n in names else iter(())
    route = {r['route_id']: r.get('route_type') for r in read('routes.txt')}
    trips = list(read('trips.txt'))
    bus = {t['trip_id']: t for t in trips if is_bus(route.get(t['route_id']))}
    drawn = {}
    want = {(t.get('shape_id') or '').strip() for t in bus.values()} - {''}
    for r in read('shapes.txt'):
        if r['shape_id'] in want: drawn.setdefault(r['shape_id'], []).append((int(r['shape_pt_sequence']), float(r['shape_pt_lat']), float(r['shape_pt_lon'])))
    drawn = {k: [(a, b) for _, a, b in sorted(v)] for k, v in drawn.items() if len(v) > 1}
    bare = {t for t, r in bus.items() if (r.get('shape_id') or '').strip() not in drawn}
    if not bare: return 0, 0, 0
    stop = {s['stop_id']: (float(s['stop_lat']), float(s['stop_lon'])) for s in read('stops.txt') if s.get('stop_lat')}
    seq = {}
    for r in read('stop_times.txt'):
        if r['trip_id'] in bus: seq.setdefault(r['trip_id'], []).append((int(r['stop_sequence']), r['stop_id']))
    seq = {t: tuple(s for _, s in sorted(v) if s in stop) for t, v in seq.items()}
    need = {h for t in bare for h in zip(seq.get(t, ()), seq.get(t, ())[1:])}
    known, seen = {}, set()
    for t, r in bus.items():
        if t in bare or t not in seq: continue
        key = (r['shape_id'], seq[t])
        if key in seen or not need.intersection(h for h in zip(seq[t], seq[t][1:]) if h not in known): continue
        seen.add(key)
        for h, part in zip(zip(seq[t], seq[t][1:]), cuts(drawn[r['shape_id']], [stop[s] for s in seq[t]])):
            if h in need and h not in known and sound(part, stop[h[0]], stop[h[1]]): known[h] = part
    asked = 0
    if ask:
        own = lambda i: i.split(':', 1)[1]        # entur:NSR:Quay:1 → NSR:Quay:1
        lines = {}
        for t in bare:
            for h in zip(seq.get(t, ()), seq.get(t, ())[1:]):
                if h not in known: lines.setdefault(bus[t]['route_id'], set()).add(h)
        for line in sorted(lines):
            left = {h for h in lines[line] if h not in known}
            if not left: continue
            got = ask(own(line))
            for h in left:
                part = got.get((own(h[0]), own(h[1])))
                if part and len(part) > 1 and sound(part, stop[h[0]], stop[h[1]]): known[h] = part; asked += 1
    new, given = {}, 0
    for t in bare:
        hops = list(zip(seq.get(t, ()), seq.get(t, ())[1:]))
        if not hops or any(h not in known for h in hops): continue
        sid = 'road_' + hashlib.sha1('|'.join(seq[t]).encode()).hexdigest()[:14]
        if sid not in new:
            line = []
            for h in hops:
                for p in known[h]:
                    if not line or dist(p, line[-1]) > 0.5: line.append(p)
            new[sid] = line
        bus[t]['shape_id'] = sid; given += 1
    if not given: return len(bare), 0, 0
    tmp = zpath + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as out:
        for n in names:
            if n not in ('trips.txt', 'shapes.txt'): out.writestr(n, z.read(n))
        fields = list(trips[0].keys()) + ([] if 'shape_id' in trips[0] else ['shape_id'])
        b = io.StringIO(); w = csv.DictWriter(b, fields, lineterminator='\n'); w.writeheader(); w.writerows(trips); out.writestr('trips.txt', b.getvalue())
        cols = list(next(read('shapes.txt'), {}).keys()) or ['shape_id', 'shape_pt_lat', 'shape_pt_lon', 'shape_pt_sequence']
        old = z.read('shapes.txt').decode('utf-8-sig') if 'shapes.txt' in names else ','.join(cols) + '\n'
        b = io.StringIO(); b.write(old if old.endswith('\n') else old + '\n')
        w = csv.DictWriter(b, cols, lineterminator='\n', extrasaction='ignore', restval='')
        for sid, line in sorted(new.items()):
            for i, (la, lo) in enumerate(line):
                w.writerow({'shape_id': sid, 'shape_pt_lat': f'{la:.5f}', 'shape_pt_lon': f'{lo:.5f}', 'shape_pt_sequence': i})
        out.writestr('shapes.txt', b.getvalue())
    os.replace(tmp, zpath)
    return len(bare), given, asked


if __name__ == '__main__':
    n, g, a = fill(sys.argv[1], ask_entur if '--entur' in sys.argv else None)
    print(f'{os.path.basename(sys.argv[1])[:-4]}: {g} of {n} bus runs without a road drawn now ({a} hops from the planner)')
