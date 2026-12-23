#!/usr/bin/env python3
# 23.12 (Sergei + GPT: stop an incomplete file before people get it, not after). The size rule in build.py holds a region
# back only when it falls by half; a carrier or a line can vanish without that. Here the new files are compared with the
# ones people have now, on the SAME dates: tomorrow and the six days after it.
#   python3 -I guard.py <new folder> <old folder> [report.json]
#   python3 -I guard.py --newest <folder of releases>      the two newest of them, by the time they were built
# vanished – every run of a line (or of a whole carrier) is gone on every one of those days it ran before; fell – a carrier
# or a region lost a large part. A line is its carrier + number + kind, looked for in the whole country: a line that only
# moved to a neighbour region is not lost. A feed's new ids do not matter. Report only: exit 0 clean, 1 something to look at.
import collections, concurrent.futures as cf, csv, datetime as dt, glob, io, json, os, sys, zipfile
DAYS = 7


def runs(path, days):
    """{(carrier, line, kind): [runs per day]} of one region file."""
    z = zipfile.ZipFile(path); names = set(z.namelist())
    def rd(n): return csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8-sig')) if n in names else []
    on = collections.defaultdict(lambda: [0] * len(days)); key = [(d.strftime('%Y%m%d'), d.strftime('%A').lower()) for d in days]
    for c in rd('calendar.txt'):
        for i, (y, w) in enumerate(key):
            if c['start_date'] <= y <= c['end_date'] and c[w] == '1': on[c['service_id']][i] = 1
    at = {y: i for i, (y, _) in enumerate(key)}
    for c in rd('calendar_dates.txt'):
        if c['date'] in at: on[c['service_id']][at[c['date']]] = int(c['exception_type'] == '1')
    ag = {a.get('agency_id', ''): a['agency_name'].strip() for a in rd('agency.txt')}; one = next(iter(ag.values()), '') if len(ag) == 1 else ''
    line = {r['route_id']: (ag.get(r.get('agency_id', ''), one), (r['route_short_name'] or r['route_long_name']).strip(), r['route_type']) for r in rd('routes.txt')}
    out = {}
    for t in rd('trips.txt'):
        s = on.get(t['service_id'])
        if s and any(s):
            row = out.setdefault(line[t['route_id']], [0] * len(days))
            for i, v in enumerate(s): row[i] += v
    return out


def compare(new, old, days):
    """new, old: {region: runs()} of one country → findings, worst first."""
    def total(part, cut):
        t = {}
        for reg in part.values():
            for k, v in reg.items():
                row = t.setdefault(k[:cut], [0] * len(days))
                for i, x in enumerate(v): row[i] += x
        return t
    out = []; ln, lo = total(new, 3), total(old, 3); an, ao = total(new, 1), total(old, 1)
    gone = {a for a, v in ao.items() if sum(v) >= 5 and not sum(an.get(a, [0]))}
    moved = collections.Counter(k[1:] for k in ln if k not in lo)   # the same number with a carrier of another name: renamed, not lost
    for a in sorted(gone):
        mine = [k[1:] for k in lo if k[:1] == a]
        if mine and sum(moved[m] > 0 for m in mine) >= 0.8 * len(mine): out.append(('renamed', a[0], f'{len(mine)} lines go on under another carrier name'))
        else: out.append(('carrier gone', a[0], f'{sum(ao[a])} runs in {DAYS} days, {len(mine)} lines'))
    for a, v in sorted(ao.items()):
        now = sum(an.get(a, [0]))
        if a not in gone and sum(v) >= 70 and now < 0.7 * sum(v): out.append(('carrier fell', a[0], f'{sum(v)} → {now} runs'))
    for k, v in sorted(lo.items()):
        if k[:1] in gone or sum(ln.get(k, [0])) or sum(1 for x in v if x) < 3 or moved[k[1:]]: continue   # one or two odd days are not a line
        # Another carrier in the same region took the runs over (23.12: Helsinki's 465 went from HSL to Korsisaari, 9 + 14 = 23).
        here = [r for r, reg in old.items() if k in reg]
        number = lambda part: sum(sum(v) for r in here for q, v in part.get(r, {}).items() if q[1] == k[1])
        if number(new) >= 0.9 * number(old): continue
        out.append(('line gone', k[0], f'{k[1]} ({k[2]}): {sum(v)} runs on {sum(1 for x in v if x)} days'))
    lost = collections.Counter(f[1] for f in out if f[0] == 'line gone')
    for a, n in lost.items():   # Oslo without Ruter's 71 lines: Ruter still runs next door, so the carrier is not gone
        if n >= 10 and n >= 0.1 * sum(k[0] == a for k in lo): out.insert(0, ('many lines gone', a, f'{n} lines at once'))
    for r, reg in sorted(old.items()):
        was, now = sum(map(sum, reg.values())), sum(map(sum, new.get(r, {}).values()))
        if r in new and was >= 100 and now < 0.8 * was: out.append(('region fell', r, f'{was} → {now} runs'))
    return out


def job(a): return a[0], a[1], runs(a[2], a[3])


def main(new, old, report=None):
    m = [json.load(open(os.path.join(d, 'manifest.json'))) for d in (new, old)]
    first = dt.date.fromisoformat(m[0]['generated'][:10]) + dt.timedelta(1); days = [first + dt.timedelta(i) for i in range(DAYS)]
    have = [{r['id']: r['country'] for r in x['regions'] if os.path.exists(os.path.join(d, r['id'] + '.zip'))} for x, d in zip(m, (new, old))]
    jobs = [(i, r, os.path.join(d, r + '.zip'), days) for i, d in enumerate((new, old)) for r in have[i]]
    lack = [r['id'] for r in m[1]['regions'] if r['id'] not in have[1]]
    data = [{}, {}]
    with cf.ProcessPoolExecutor() as ex:
        for i, r, v in ex.map(job, jobs): data[i][r] = v
    found = [('region gone', r, c) for r, c in have[1].items() if r not in {x['id'] for x in m[0]['regions']}]
    for cc in sorted(set(have[1].values())):
        # a region that is only carried over (kept, not in the new folder) counts with its old file: people keep it
        n = {r: data[0].get(r, data[1].get(r)) for r in {**have[1], **have[0]} if (have[0].get(r) or have[1].get(r)) == cc}
        found += compare(n, {r: data[1][r] for r, c in have[1].items() if c == cc}, days)
    found += [('not compared', r, 'its old file did not come') for r in lack]
    hold = [f for f in found if f[0] in ('region gone', 'many lines gone') or f[0] == 'carrier gone' and int(f[2].split()[0]) >= 20]   # a few seasonal runs only report
    if report: json.dump({'days': [str(d) for d in (days[0], days[-1])], 'would_hold': len(hold), 'found': found}, open(report, 'w'), ensure_ascii=False, indent=1)
    print(f'guard: {len(jobs)} files, {days[0]:%d.%m}–{days[-1]:%d.%m}, {len(found)} findings, would hold {len(hold)}')
    for f in found: print(' -', ' · '.join(f))
    return 1 if found else 0


if __name__ == '__main__':
    if sys.argv[1] == '--newest':
        built = lambda d: json.load(open(d + '/manifest.json'))['generated']
        two = sorted((os.path.dirname(f) for f in glob.glob(os.path.expanduser(sys.argv[2]) + '/*/manifest.json')), key=built)[-2:]
        print('older', built(two[0]), 'newer', built(two[1])); sys.exit(main(two[1], two[0]))
    sys.exit(main(*sys.argv[1:4]))
