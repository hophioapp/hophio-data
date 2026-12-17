"""17.12: rows of stop_times closed both ways (pickup 1 and drop-off 1) are no stops: the 25 stations a
fast VR train passes between Helsinki and Turku, Roslagsbanan's expresses, a terminus written twice, a
depot. The app listed them as stops, with times. Run last, when the trip's path is drawn: rail paths are
laid station by station and the path stays as it is. Kept: a trip without a path, a trip that would have
fewer than two stops, and a quay inside a coach's run (the coach is on the ferry there – NW400).
usage: python3 -I closed.py region.zip"""
import csv, io, os, sys, zipfile


def drop(path):
    z = zipfile.ZipFile(path)
    R = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8-sig'))
    quay = {r['stop_id'] for r in R('stops.txt') if 'kai' in (r.get('stop_name') or '').lower().split()}
    drawn = {r['trip_id'] for r in R('trips.txt') if r.get('shape_id')}
    rd = R('stop_times.txt'); rows = list(rd); fields = rd.fieldnames
    closed = [r.get('pickup_type') == '1' and r.get('drop_off_type') == '1' and r['trip_id'] in drawn and r['stop_id'] not in quay for r in rows]
    if not any(closed): return 0
    left = {}
    for r, c in zip(rows, closed): left[r['trip_id']] = left.get(r['trip_id'], 0) + (not c)
    out = [r for r, c in zip(rows, closed) if not c or left[r['trip_id']] < 2]
    n = len(rows) - len(out)
    if not n: return 0
    tmp = path + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as w:
        done = set()
        for i in z.infolist():
            if i.filename in done: continue
            done.add(i.filename)
            if i.filename != 'stop_times.txt': w.writestr(i.filename, z.read(i.filename)); continue
            b = io.StringIO(); c = csv.DictWriter(b, fields, extrasaction='ignore'); c.writeheader(); c.writerows(out)
            w.writestr('stop_times.txt', b.getvalue())
    os.replace(tmp, path)
    return n


if __name__ == '__main__': print(drop(sys.argv[1]))
