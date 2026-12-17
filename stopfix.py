"""17.12: a stop the source puts in the wrong place (found by Tools/trip_sanity.py: 54 km in a minute).
Moved only while the source still has the wrong point – once it is corrected there, nothing is done here.
Run before the paths are drawn; a point of the line's own shape on the wrong spot moves with it.
usage: python3 -I stopfix.py region.zip"""
import csv, io, math, os, sys, zipfile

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


if __name__ == '__main__': print(' '.join(fix(sys.argv[1])))
