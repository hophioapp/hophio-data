"""22.12: Härmän Liikenne's file (Seinäjoki's town buses and the lines around it) knows no public holidays: "Monday to Friday
until 31.12.2027" with no exception, 293 runs on Christmas Day. The operator's own page: the town buses do not run on public
holidays that fall on weekdays, nor on Christmas and Midsummer Eve (harmanliikenne.fi/seinajoen-kaupunkiliikenne/info/poikkeuspaivat/).
The days are worked out from the law's own rule, so there is no list to run out. Only this source, only its weekly calendars;
a run the file names for that very date stays; a day the operator has marked itself stays as it is.
usage: python3 -I restdays.py region.zip      (before fold.py)"""
import csv, datetime, io, os, sys, zipfile
SOURCE = 'harma:'
WEEK = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')


def rest_days(y):
    a, b, c = y % 19, y // 100, y % 100; d, e = b // 4, b % 4; g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30; i, k = c // 4, c % 4; l = (32 + 2 * e + 2 * i - h - k) % 7; m = (a + 11 * h + 19 * l) // 433
    n = (h + l - 7 * m + 90) // 25; easter = datetime.date(y, n, (h + l - 7 * m + 33 * n + 19) % 32)
    first = lambda mo, da, wd: next(q for q in (datetime.date(y, mo, da) + datetime.timedelta(x) for x in range(7)) if q.weekday() == wd)
    shift = lambda x: easter + datetime.timedelta(x)
    return {datetime.date(y, 1, 1), datetime.date(y, 1, 6), shift(-2), easter, shift(1), datetime.date(y, 5, 1), shift(39), shift(49),
            first(6, 19, 4), first(6, 20, 5), first(10, 31, 5), datetime.date(y, 12, 6), datetime.date(y, 12, 24), datetime.date(y, 12, 25), datetime.date(y, 12, 26)}


def drop(path, start=None, days=90):
    """[(day, runs taken out)]; the file is written again only when something goes."""
    z = zipfile.ZipFile(path)
    if 'calendar.txt' not in z.namelist(): return []
    read = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), 'utf-8-sig'))
    cal = [c for c in read('calendar.txt') if c['service_id'].startswith(SOURCE)]
    if not cal: return []
    trips = {}
    for t in read('trips.txt'): trips[t['service_id']] = trips.get(t['service_id'], 0) + 1
    rd = read('calendar_dates.txt') if 'calendar_dates.txt' in z.namelist() else None
    rows = list(rd) if rd else []; fields = rd.fieldnames if rd else ['service_id', 'date', 'exception_type']
    marked = {(e['service_id'], e['date']) for e in rows}; start = start or datetime.date.today(); out = []
    rest = {q for y in (start.year, start.year + 1) for q in rest_days(y)}
    for d in sorted(q for q in rest if start <= q < start + datetime.timedelta(days)):
        k = d.strftime('%Y%m%d'); n = 0
        for c in cal:
            if c[WEEK[d.weekday()]] == '1' and c['start_date'] <= k <= c['end_date'] and (c['service_id'], k) not in marked:
                rows.append({**dict.fromkeys(fields), 'service_id': c['service_id'], 'date': k, 'exception_type': '2'}); n += trips.get(c['service_id'], 0)
        if n: out.append((d, n))
    if not out: return []
    b = io.StringIO(); w = csv.DictWriter(b, fields, extrasaction='ignore', lineterminator='\n'); w.writeheader(); w.writerows(rows); tmp = path + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as o:
        for n in dict.fromkeys(z.namelist() + ['calendar_dates.txt']): o.writestr(n, b.getvalue() if n == 'calendar_dates.txt' else z.read(n))
    z.close(); os.replace(tmp, path); return out


if __name__ == '__main__':
    for d, n in drop(sys.argv[1]): print(f'{SOURCE} no buses on {d:%d.%m.%Y}: {n} runs taken out')
