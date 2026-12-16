# Fold repeated runs in a region zip: trips with the same route, direction, headsign and the same
# stops and times become one trip whose calendar is the union of the copies' days (written as
# calendar_dates). Same idea as GTFSBuilder.mergeRepeatedTrips, done on the server so the phone
# reads a small file. usage: python3 -I fold.py in.zip out.zip
import sys,zipfile,csv,io,datetime,collections
src,dst=sys.argv[1:3]; z=zipfile.ZipFile(src)
def R(n): return list(csv.DictReader(io.TextIOWrapper(z.open(n),'utf-8-sig'))) if n in z.namelist() else []
cal=R('calendar.txt'); cd=R('calendar_dates.txt')
days=collections.defaultdict(set)
for r in cal:
    a=datetime.datetime.strptime(r['start_date'],'%Y%m%d').date(); b=datetime.datetime.strptime(r['end_date'],'%Y%m%d').date()
    wd=[r[k]=='1' for k in ('monday','tuesday','wednesday','thursday','friday','saturday','sunday')]
    d=a
    while d<=b:
        if wd[d.weekday()]: days[r['service_id']].add(d.strftime('%Y%m%d'))
        d+=datetime.timedelta(days=1)
for r in cd:
    (days[r['service_id']].add if r['exception_type']=='1' else days[r['service_id']].discard)(r['date'])
trips={r['trip_id']:r for r in R('trips.txt')}
rows=collections.defaultdict(list); fields=None
with z.open('stop_times.txt') as f:
    rd=csv.DictReader(io.TextIOWrapper(f,'utf-8-sig')); fields=rd.fieldnames
    for r in rd:
        rows[r['trip_id']].append((int(r['stop_sequence'] or 0),r['stop_id'],r['arrival_time'],r['departure_time'],r.get('pickup_type',''),r.get('drop_off_type','')))
first={}; group=collections.defaultdict(list)
for t,rs in rows.items():
    rs.sort(); tr=trips[t]
    # 16.12: a run whose calendar has not one day (Varsinais-Suomi's 28A) – its line stood at its
    # stops with "no departures" on every tab. It never runs: it does not go into the app.
    if not days[tr['service_id']]: continue
    # 13.12: the train number too – Västtågen 13892 (weekends) was folded into 13846 and shown as 13846.
    key=(tr['route_id'],tr.get('direction_id',''),tr.get('trip_headsign',''),tr.get('wheelchair_accessible',''),tr.get('trip_short_name',''),tuple(x[1:] for x in rs))
    if key in first: group[first[key]].append(t)
    else: first[key]=t; group[t]=[t]
union={}; newcal={}
for keep,ts in group.items():
    svcs=frozenset(trips[t]['service_id'] for t in ts)
    if len(svcs)==1: continue
    if svcs not in union:
        sid='fold%d'%len(union); union[svcs]=sid
        newcal[sid]=sorted(set().union(*(days[s] for s in svcs)))
    trips[keep]=dict(trips[keep],service_id=union[svcs])
kept=set(group)
used_svc={trips[t]['service_id'] for t in kept}
with zipfile.ZipFile(dst,'w',zipfile.ZIP_DEFLATED) as out:
    for n in z.namelist():
        if n in ('trips.txt','stop_times.txt','calendar.txt','calendar_dates.txt'): continue
        out.writestr(n,z.read(n))
    def put(name,fl,items):
        b=io.StringIO(); w=csv.DictWriter(b,fl,extrasaction='ignore'); w.writeheader(); [w.writerow(x) for x in items]; out.writestr(name,b.getvalue())
    tf=list(next(iter(trips.values())).keys())
    put('trips.txt',tf,(trips[t] for t in kept))
    if cal: put('calendar.txt',list(cal[0].keys()),(r for r in cal if r['service_id'] in used_svc))
    cds=[r for r in cd if r['service_id'] in used_svc]+[{'service_id':s,'date':d,'exception_type':'1'} for s,ds in newcal.items() for d in ds]
    put('calendar_dates.txt',['service_id','date','exception_type'],cds)
    b=io.StringIO(); w=csv.writer(b); w.writerow(['trip_id','arrival_time','departure_time','stop_id','stop_sequence','pickup_type','drop_off_type'])
    for t in kept:
        for s,stop,a,d,p,o in rows[t]: w.writerow([t,a,d,stop,s,p,o])
    out.writestr('stop_times.txt',b.getvalue())
    # The folded copies' ids, so live data that names any of them still finds the run (1.2).
    b=io.StringIO(); w=csv.writer(b); w.writerow(['trip_id','alias_trip_id'])
    for keep,ts in group.items():
        for t in ts[1:]: w.writerow([keep,t])
    out.writestr('trip_aliases.txt',b.getvalue())
print(f'{src}: trips {len(rows)} -> {len(kept)}, merged calendars {len(union)}')
