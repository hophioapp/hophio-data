"""17.12: a stop the source puts in the wrong place (found by Tools/trip_sanity.py: 54 km in a minute).
Moved only while the source still has the wrong point – once it is corrected there, nothing is done here.
Run before the paths are drawn; a point of the line's own shape on the wrong spot moves with it.
usage: python3 -I stopfix.py region.zip"""
import csv, io, math, os, re, sys, zipfile

# wrong point → right point, and how we know
FIXES = [
    # Luleå: the station and its platform 1 stand near Piteå; platform 4 of the same station is right.
    ('Notviken Station', (65.130612, 22.001116), (65.612010, 22.114760)),
    # The pier between Djupö and Vänoxa: degrees and minutes (59°57.44' 22°35.44') written as degrees.
    ('Grönvik', (59.5744, 22.3544), (59.95733, 22.59067)),
]


def near(a, b): return math.hypot((a[0] - b[0]) * 111200, (a[1] - b[1]) * 111200 * math.cos(math.radians(a[0]))) < 50


def fix(path):
    z = zipfile.ZipFile(path); changed = {}; moved = []
    def table(n):
        rd = csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8-sig')); rows = list(rd); return rd.fieldnames, rows
    def put(n, fields, rows):
        b = io.StringIO(); w = csv.DictWriter(b, fields, extrasaction='ignore'); w.writeheader(); w.writerows(rows); changed[n] = b.getvalue()
    fields, rows = table('stops.txt'); used = []
    for r in rows:
        if not r.get('stop_lat'): continue
        for name, wrong, right in FIXES:
            if r['stop_name'] == name and near((float(r['stop_lat']), float(r['stop_lon'])), wrong):
                r['stop_lat'], r['stop_lon'] = map(str, right); moved.append(r['stop_id']); used.append((wrong, right))
    if not moved: return []
    put('stops.txt', fields, rows)
    if 'shapes.txt' in z.namelist():
        fields, rows = table('shapes.txt')
        for r in rows:
            for wrong, right in set(used):
                if abs(float(r['shape_pt_lat']) - wrong[0]) < .001 and near((float(r['shape_pt_lat']), float(r['shape_pt_lon'])), wrong):
                    r['shape_pt_lat'], r['shape_pt_lon'] = map(str, right)
        put('shapes.txt', fields, rows)
    tmp = path + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as w:
        done = set()
        for i in z.infolist():
            if i.filename in done: continue
            done.add(i.filename); w.writestr(i.filename, changed.get(i.filename) or z.read(i.filename))
    os.replace(tmp, path)
    return moved


NUMBER = re.compile(r'\d{1,3}[A-Za-z]?')


def _rewrite(path, z, changed):
    tmp = path + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as w:
        done = set()
        for i in z.infolist():
            if i.filename in done: continue
            done.add(i.filename); w.writestr(i.filename, changed.get(i.filename) or z.read(i.filename))
    os.replace(tmp, path)


def name_platforms(path, reach=150, together=400):
    """21.12 (Sergei, "Да, делай"): a stop whose whole name is a number ("1", "12") – a stand at a station or bus
    terminal that the source never named (Korsisaari 22, Ingves 12; Digitransit shows "1" too).
    It takes the name of the nearest stop with a real name within `reach` m, and the number becomes its
    platform_code: the app then puts it with the station's other stands and shows "1" as the platform, as for any
    station. All numbered stands of one terminal (within `together` m of each other) take ONE name – the one most of
    them stand next to ("Klaukkala, Matkakeskus", not also "Matkakeskus") – without a trailing comma.
    No named stop near: "Pysäkki 1". Returns [(stop_id, new name, platform)]."""
    z = zipfile.ZipFile(path)
    rd = csv.DictReader(io.TextIOWrapper(z.open('stops.txt'), 'utf-8-sig')); fields, rows = list(rd.fieldnames), list(rd)
    bare = [r for r in rows if NUMBER.fullmatch((r.get('stop_name') or '').strip()) and r.get('stop_lat')]
    if not bare: return []
    named = [r for r in rows if r.get('stop_lat') and (r.get('stop_name') or '').strip() and not NUMBER.fullmatch(r['stop_name'].strip())]
    pt = lambda r: (float(r['stop_lat']), float(r['stop_lon']))
    def dist(a, b): return math.hypot((a[0] - b[0]) * 111200, (a[1] - b[1]) * 111200 * math.cos(math.radians(a[0])))
    near = []
    for r in bare:
        here = pt(r); best = None
        for n in named:
            p = pt(n)
            if abs(p[0] - here[0]) > .002: continue
            d = dist(p, here)
            if d <= reach and (best is None or d < best[0]): best = (d, n['stop_name'].strip().rstrip(',;. ').strip())
        near.append(best)
    # the stands of one terminal: chained within `together` m
    group = list(range(len(bare)))
    def root(i):
        while group[i] != i: group[i] = group[group[i]]; i = group[i]
        return i
    for i in range(len(bare)):
        for j in range(i):
            if dist(pt(bare[i]), pt(bare[j])) <= together: group[root(i)] = root(j)
    votes = {}
    for i, b in enumerate(near):
        if b: votes.setdefault(root(i), {}).setdefault(b[1], []).append(b[0])
    pick = {g: max(v.items(), key=lambda kv: (len(kv[1]), -min(kv[1])))[0] for g, v in votes.items()}
    if 'platform_code' not in fields: fields.append('platform_code')
    out = []
    for i, r in enumerate(bare):
        num = r['stop_name'].strip(); base = pick.get(root(i))
        if base:
            r['stop_name'] = base
            if not (r.get('platform_code') or '').strip(): r['platform_code'] = num
        else:
            r['stop_name'] = f'Pysäkki {num}'
        out.append((r['stop_id'], r['stop_name'], r.get('platform_code') or ''))
    b = io.StringIO(); w = csv.DictWriter(b, fields, extrasaction='ignore'); w.writeheader(); w.writerows(rows)
    _rewrite(path, z, {'stops.txt': b.getvalue()})
    return out


if __name__ == '__main__':
    print(' '.join(fix(sys.argv[1])))
    for sid, n, p in name_platforms(sys.argv[1]): print(f'{sid}: {n} · {p}')
