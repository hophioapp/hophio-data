# Cut GTFS feeds into regions (one zip per region + trains + intercity + shared lines).
# usage: DAYS=60 START=20261129 python3 -I slice.py <country> <regions.geojson> <name_key> <outdir> <feed.zip> ...
# A stop goes to the region its point is in; a trip to the region of most of its stops; trips over 3+ regions
# and coaches (200-204) go to <country>_intercity; rail to <country>_trains (HSL commuter rail stays in Uusimaa;
# VR's copy of it inside Uusimaa is dropped). Only services active in the window are kept; shapes are kept, simplified (~3 m, 1.2: lines drawn along the street, not stop to stop); air is dropped.
import sys,zipfile,csv,io,json,os,collections,datetime,time,math
country,geo,key,out=sys.argv[1:5]; feeds=sys.argv[5:]
T0=time.time()
START=datetime.datetime.strptime(os.environ.get('START','20261129'),'%Y%m%d').date()
END=START+datetime.timedelta(days=int(os.environ.get('DAYS','60')))
S8,E8=START.strftime('%Y%m%d'),END.strftime('%Y%m%d')
polys=[]
# 11.12 (Sergei + GPT): lines that serve two regions of equal weight go to ONE shared file,
# <country>_shared, which both regions list (like <country>_trains) – stored and loaded once, no
# copies. First: Flybussen's airport lines (Oslo and Akershus/Gardermoen), only in the Oslo file
# before, so Akershus's live buses named lines it did not have. (route_short_name, route_id part)
SHARED_LINES={'no':{('FB1','NBU:Line'),('FB3','NBU:Line'),('FB5','NBU:Line')}}
# 19.12 (Tools/region_audit.py): Oslo and Akershus are one network (Ruter). 6,500 runs cross the border, and
# each lay in one of the two files: with one area picked, 2.8 % (Oslo) and 4.6 % (Akershus) of the departures
# at its own stops were missing. Every run that calls in both goes to the shared file both areas load.
SHARED_PAIRS={'no':[{'Oslo','Akershus'}]}
def ferry_lead(agency_name, route_type):
    """Check-in lead of a big ship (ferries.py / ferries_nordic.py use the same): foot passengers'
    check-in closes before sailing. Small road and archipelago ferries: none."""
    if str(route_type) != '4': return 0
    n=agency_name.lower()
    for k,v in (('finnlines',3600),('eckerö line',2700),('eckero line',2700),('tallink',1800),('silja',1800),('viking',1800)):
        if k in n: return v
    return 0
def shared_line(r):
    return any(r.get('route_short_name','')==n and part in r.get('route_id','') for n,part in SHARED_LINES.get(country,()))
for f in json.load(open(geo))['features']:
    g=f['geometry']; ps=g['coordinates'] if g['type']=='MultiPolygon' else [g['coordinates']]
    for p in ps:
        ring=p[0]; xs=[c[0] for c in ring]; ys=[c[1] for c in ring]
        polys.append((f['properties'][key],(min(xs),min(ys),max(xs),max(ys)),p))
def inring(x,y,r):
    c=False; j=len(r)-1
    for i in range(len(r)):
        xi,yi=r[i][0],r[i][1]; xj,yj=r[j][0],r[j][1]
        if (yi>y)!=(yj>y) and x<(xj-xi)*(y-yi)/(yj-yi+1e-15)+xi: c=not c
        j=i
    return c
def inside(lat,lon):
    return any(b[0]<=lon<=b[2] and b[1]<=lat<=b[3] and inring(lon,lat,p[0]) and not any(inring(lon,lat,h) for h in p[1:]) for _,b,p in polys)
# 06.12 (ferries between EE, FI, SE, NO in 1.2): a ferry trip that leaves the country goes to
# <country>_ferries, one file every coastal region of the four countries loads. Trips that only
# join Tallinn and Helsinki are dropped: ferry-tallinn-helsinki (ferries.py) has them all.
# 06.12 (Åland not published): the borders are generalised (1:1 000 000) – a pier on a
# skerry lies "in the sea", outside every polygon, and archipelago ferries went abroad. A stop
# is abroad only when it is also more than 10 km from the country's land (the nearest foreign
# piers – Kapellskär, Grisslehamn, Tallinn, Holmsund – are 40 km and more away).
def near_land(lat,lon,km=10.0):
    import math
    kx=math.cos(math.radians(lat))*111.32; ky=110.57; dx=km/kx; dy=km/ky
    for _,b,p in polys:
        if not (b[0]-dx<=lon<=b[2]+dx and b[1]-dy<=lat<=b[3]+dy): continue
        r=p[0]
        for i in range(len(r)-1):
            ax,ay=(r[i][0]-lon)*kx,(r[i][1]-lat)*ky; bx,by=(r[i+1][0]-lon)*kx,(r[i+1][1]-lat)*ky
            vx,vy=bx-ax,by-ay; L=vx*vx+vy*vy
            t=0 if L==0 else max(0,min(1,-(ax*vx+ay*vy)/L))
            if (ax+t*vx)**2+(ay+t*vy)**2<=km*km: return True
    return False
FERRY=lambda rt: rt=='4' or rt.startswith('10') or rt.startswith('12')
TLL,HEL=(59.44,24.76),(60.16,24.94)
def near(p,q,km=25): return ((p[0]-q[0])*111)**2+((p[1]-q[1])*55)**2 < km*km
# 07.12: Fintraffic gives every pier Europe/Helsinki (stop_timezone and the agency) – Stockholm
# would show its arrivals an hour late. Its own clock, from where it is: Estonia or Sweden.
# Tight on purpose: a Finnish skerry with a stray point (Grönvik at 59.57, 22.35) keeps its own.
def abroad_zone(lat,lon):
    if 57.5<=lat<=59.7 and 23.4<=lon<=28.3 or 57.5<=lat<=59.15 and 21.6<=lon<=23.4: return 'Europe/Tallinn'
    if 55.0<=lat<=69.1 and 10.9<=lon<=19.4 or lat>=63.4 and lon<=20.9 or lat>=65.0 and lon<=24.16: return 'Europe/Stockholm'
    return ''
# 22.12: VR's Haparanda is in Sweden, its times come on Finland's clock: IC 408 at 21:45, on VR's own
# page 20:45. The station (HPA) and its platforms (HPA_21) show the clock of the town.
OWN_ZONE={('fi_trains','HPA'):'Europe/Stockholm'}
def region(lat,lon):
    for n,b,p in polys:
        if b[0]<=lon<=b[2] and b[1]<=lat<=b[3] and inring(lon,lat,p[0]) and not any(inring(lon,lat,h) for h in p[1:]): return n
    # In the sea by the generalised borders (a pier, a skerry): the region of the nearest shore. 19.12: it was
    # the nearest CENTRE, and of each region's last little island at that – Nesna, Herøy and half of Nordland's
    # ferries lay in Trøndelag's file, 200 km off, and nobody in Nordland saw them.
    kx=math.cos(math.radians(lat))*111.32; ky=110.57; best=(1e18,None)
    for n,b,p in polys:
        ex=max(b[0]-lon,0,lon-b[2])*kx; ey=max(b[1]-lat,0,lat-b[3])*ky
        if ex*ex+ey*ey>=best[0]: continue
        r=p[0]
        for i in range(len(r)-1):
            ax,ay=(r[i][0]-lon)*kx,(r[i][1]-lat)*ky; vx,vy=(r[i+1][0]-lon)*kx-ax,(r[i+1][1]-lat)*ky-ay; L=vx*vx+vy*vy
            f=0 if L==0 else max(0,min(1,-(ax*vx+ay*vy)/L)); d=(ax+f*vx)**2+(ay+f*vy)**2
            if d<best[0]: best=(d,n)
    return best[1]
def thin(line,tol=3.0):
    # Douglas–Peucker in metres (flat projection; fine at street scale).
    if len(line)<3: return line
    import math
    k=math.cos(math.radians(line[0][0]))*111320; m=110540
    xy=[(lo*k,la*m) for la,lo in line]
    keep=[False]*len(line); keep[0]=keep[-1]=True; st=[(0,len(line)-1)]
    while st:
        a,b=st.pop(); ax,ay=xy[a]; bx,by=xy[b]; dx,dy=bx-ax,by-ay; L=math.hypot(dx,dy)
        best,bi=0,-1
        for i in range(a+1,b):
            # A loop (first point = last, 09.12): no segment to measure from – the distance to that
            # point instead, else every point read 0 m off and the whole loop thinned to its two ends.
            px,py=xy[i]; d=abs(dy*(px-ax)-dx*(py-ay))/L if L>1e-6 else math.hypot(px-ax,py-ay)
            if d>best: best,bi=d,i
        if best>tol: keep[bi]=True; st+=[(a,bi),(bi,b)]
    return [p for p,f in zip(line,keep) if f]
RAIL={'2','100','101','102','103','105','106','107','109','116','117'}
AIR=lambda t: t.startswith('11') and len(t)==4
COACH={'200','201','202','203','204'}
# Stops whose point in the source is wrong (02.12 stop audit): dropped from every trip, the rest of the
# trip stays. Also any stop off the map of Europe (a lost digit, 0/0).
BAD_STOPS={'9022050000287004',   # Väse station (se-trains) at lat 5.96
           '9022050047034001'}   # Prästgatan (Dalarna) at lon -0.62
def badpoint(la,lo): return not (34<=la<=72 and -25<=lo<=45)
# 09.12 (Sergei, variant Б): Swedish rail feeds give every train number its own route (Lund C:
# 361 "lines"). Rail routes are folded into one line per train product (Pågatåg, Öresundståg,
# Västtågen…) or, without a product name, per operator (SJ, Vy, Snälltåget); the train number
# goes to trips.trip_short_name, where the app shows it as "Pågatåg · 1757".
def train_line(long_name, agency_name):
    ln=(long_name or '').strip(); ag=(agency_name or '').strip()
    if ln.startswith('Ø ') or ln=='Öresundståg': return 'Öresundståg'
    if ln and not ln.isdigit() and ' - ' not in ln and ln.count('-')<2: return ln
    if not ag or ag.isdigit(): return None
    for tail in (' Tåg AB',' Tåg',' AB'):
        if ag.endswith(tail): ag=ag[:-len(tail)]; break
    return ag
def R(z,n):
    return csv.DictReader(io.TextIOWrapper(z.open(n),'utf-8-sig')) if n in z.namelist() else iter(())
# 16.12 (the map-town check: Hurtigruten and Havila never called at Tromsø): one sailing of eleven
# days, its times counted from the day it left Bergen ("278:45"). The app looks for runs that set out
# yesterday, today or tomorrow – from the third day on the ship was nowhere, or on the wrong day.
# A ship that sails past the end of its second day is cut into parts, each a run of its own days:
# a part ends at the longest call of its second day and the next one starts there (the same ship).
def hms(t): h,m,s=t.split(':'); return int(h)*3600+int(m)*60+int(s)
def clock(t): return f'{t//3600:02}:{t//60%60:02}:{t%60:02}'
DAY=86400
def parts(calls):
    """calls: [(arrival, departure)] → [(first, last, day)]: every time of a part is under 48 h after
    the start of its own day (the day-th after the sailing's)."""
    out=[]; i=0; n=len(calls)
    while i<n-1:
        day=calls[i][1]//DAY; end=(day+2)*DAY
        fits=[j for j in range(i+1,n) if calls[j][0]<end]
        if not fits: return None                       # two days at sea: leave the sailing as it is
        if fits[-1]==n-1: out.append((i,n-1,day)); break
        late=[j for j in fits if calls[j][0]>=end-DAY] or fits[-1:]
        j=max(late,key=lambda j:(calls[j][1]-calls[j][0],j)); out.append((i,j,day)); i=j
    return out
def buses_marked_taxi(z,routes):
    # 23.12 (chat 1.3 found it): Sörmland's bus 306, 26 runs a day to the train at Läggesta, was gone from 19.12 – the source
    # had turned the whole line into 1501 (taxi on call) for its two late runs. A run that must be ordered says so itself
    # (pickup_type 2). A 1501 line with such runs, but with more ordinary ones, is a bus; one that marks none stays out.
    taxi={r['trip_id']:r['route_id'] for r in R(z,'trips.txt') if routes[r['route_id']]['route_type']=='1501'}
    if not taxi: return
    ordered={r['trip_id'] for r in R(z,'stop_times.txt') if r['trip_id'] in taxi and r.get('pickup_type')=='2'}
    n=collections.Counter((rid,t in ordered) for t,rid in taxi.items())
    for rid in sorted(set(taxi.values())):
        if 0<n[rid,True]<n[rid,False]:
            routes[rid]['route_type']='700'; stat['taxi_line_is_a_bus']+=1
            print(f"line {routes[rid].get('route_short_name')} is marked as a taxi on call, {n[rid,False]} of its {n[rid,False]+n[rid,True]} runs are ordinary: kept as a bus")
def split_sailings(z,routes,cal,cd):
    """→ (trip ids replaced, new trips, {new trip: its stop_times rows}, calendar_dates rows)."""
    sail={r['trip_id']:r for r in R(z,'trips.txt') if FERRY(routes[r['route_id']]['route_type'])}
    if not sail: return set(),[],{},[]
    far=set()
    for r in R(z,'stop_times.txt'):
        if r['trip_id'] in sail and int((r['arrival_time'] or '0').split(':')[0])>=48: far.add(r['trip_id'])
    if not far: return set(),[],{},[]
    names={r['stop_id']:r.get('stop_name') or '' for r in R(z,'stops.txt')}
    rows=collections.defaultdict(list)
    for r in R(z,'stop_times.txt'):
        if r['trip_id'] in far and r['arrival_time'] and r['departure_time']: rows[r['trip_id']].append(r)
    wd=['monday','tuesday','wednesday','thursday','friday','saturday','sunday']
    def dates(sid):
        d=set(); lo=START-datetime.timedelta(days=40)
        for c in cal:
            if c['service_id']==sid:
                for k in range((END-lo).days+1):
                    x=lo+datetime.timedelta(days=k)
                    if c['start_date']<=x.strftime('%Y%m%d')<=c['end_date'] and c[wd[x.weekday()]]=='1': d.add(x)
        for c in cd:
            if c['service_id']==sid:
                x=datetime.datetime.strptime(c['date'],'%Y%m%d').date()
                (d.add if c['exception_type']=='1' else d.discard)(x)
        return d
    gone,new,times,days=set(),[],{},[]
    for t in sorted(far):
        rs=sorted(rows[t],key=lambda r:int(r['stop_sequence'])); ps=parts([(hms(r['arrival_time']),hms(r['departure_time'])) for r in rs])
        if not ps: continue
        # 17.12: the sign says "Kirkenes" all the way, also on the way back to Bergen: once the ship
        # has called there and sails on, its sign is where the run ends (as Entur shows it).
        sign=(sail[t].get('trip_headsign') or '').strip().lower(); nm=[names.get(r['stop_id'],'') for r in rs]
        turn=max((i for i,n in enumerate(nm[:-1]) if sign and n.lower().startswith(sign)),default=None)
        gone.add(t); sails=dates(sail[t]['service_id'])
        for a,b,day in ps:
            id_=f'{t}~day{day}'; on=sorted(x for x in (s+datetime.timedelta(days=day) for s in sails) if START<=x<=END)
            if not on: continue
            # Its own drawing would lead the ship over the same water twice: the sea lanes draw it.
            back={'trip_headsign':nm[-1]} if turn is not None and a>=turn and nm[-1] else {}
            new.append(dict(sail[t],trip_id=id_,service_id=id_,shape_id='',**back))
            days+=[{'service_id':id_,'date':x.strftime('%Y%m%d'),'exception_type':'1'} for x in on]
            times[id_]=[dict(r,trip_id=id_,arrival_time=clock(hms(r['arrival_time'])-day*DAY),departure_time=clock(hms(r['departure_time'])-day*DAY)) for r in rs[a:b+1]]
    return gone,new,times,days
stat=collections.Counter(); writers={}
def W(b,fname,fields):
    k=(b,fname)
    if k not in writers:
        d=f'{out}/{b}'; os.makedirs(d,exist_ok=True)
        fh=open(f'{d}/{fname}','w',newline='',encoding='utf-8'); w=csv.DictWriter(fh,fields,extrasaction='ignore'); w.writeheader(); writers[k]=(fh,w)
    return writers[k][1]
for fp in feeds:
    name=os.path.basename(fp)[:-4]; z=zipfile.ZipFile(fp); P=name+':'
    act=set(); cal=list(R(z,'calendar.txt')); cd=list(R(z,'calendar_dates.txt'))
    routes={r['route_id']:r for r in R(z,'routes.txt')}
    buses_marked_taxi(z,routes)
    gone,sail_trips,sail_times,sail_days=split_sailings(z,routes,cal,cd); cd+=sail_days
    stat['sailings_split']+=len(gone); stat['sailing_parts']+=len(sail_trips)
    def stop_times():
        rd=R(z,'stop_times.txt')
        for r in rd:
            if r['trip_id'] not in gone: yield r
        for rs in sail_times.values(): yield from (dict(r) for r in rs)
    for r in cal:
        if r['start_date']<=E8 and r['end_date']>=S8: act.add(r['service_id'])
    for r in cd:
        if r['exception_type']=='1' and S8<=r['date']<=E8: act.add(r['service_id'])
    trips={}
    for r in [x for x in R(z,'trips.txt') if x['trip_id'] not in gone]+sail_trips:
        if r['service_id'] not in act: stat['drop_inactive']+=1; continue
        rt=routes[r['route_id']]['route_type']
        if AIR(rt): stat['drop_air']+=1; continue
        if rt=='1501': stat['drop_demand_taxi']+=1; continue
        trips[r['trip_id']]=r
    stops={r['stop_id']:r for r in R(z,'stops.txt')}
    def parent(s): return (s.get('parent_station') or '').strip()
    def where(s):
        if not s.get('stop_lat'): s=stops.get(parent(s),s)
        return float(s['stop_lat']),float(s['stop_lon'])
    # Fintraffic's national feed has stops at a stray (lon 20.142573) point – Digitransit drops them too.
    bad={sid for sid,s in stops.items() if sid in BAD_STOPS or s.get('stop_lon')=='20.142573' or (s.get('stop_lat') or parent(s) in stops) and badpoint(*where(s))}
    stat['drop_bad_stop']+=len(bad)
    # 04.12 round 2 (independent audit 04-12b §6): a station's correction is decided ONCE per feed,
    # from all its valid quays (not per region file), so one stop_id has one point in every file.
    # A station (location_type 1) more than 2 km from the middle of its quays is moved there – only
    # when the quays lie within 1 km of that middle. Every case is written to station_audit.csv.
    import math
    def km(p,q):
        la1,lo1,la2,lo2=map(math.radians,(p[0],p[1],q[0],q[1]))
        return 6371*2*math.asin(math.sqrt(math.sin((la2-la1)/2)**2+math.cos(la1)*math.cos(la2)*math.sin((lo2-lo1)/2)**2))
    def fpt(s):
        try:
            la,lo=float(s['stop_lat']),float(s['stop_lon'])
        except (KeyError,TypeError,ValueError): return None
        return (la,lo) if math.isfinite(la) and math.isfinite(lo) and not badpoint(la,lo) else None
    quays=collections.defaultdict(list)
    for qid,q in stops.items():
        if qid in bad or (q.get('location_type') or '0') not in ('0',''): continue
        pq=fpt(q)
        if pq and parent(q) in stops: quays[parent(q)].append(pq)
    fix={}
    audit=W('_audit','station_audit.csv',['feed','stop_id','stop_name','case','km','old_lat','old_lon','new_lat','new_lon','quays'])
    for sid,st in stops.items():
        if st.get('location_type')!='1': continue
        here=fpt(st); k=quays.get(sid,[])
        if not k: case='no_quays'; stat['station_no_quays']+=1; continue
        if here is None: case='station_point_invalid'
        else:
            mid=(sum(p[0] for p in k)/len(k),sum(p[1] for p in k)/len(k)); d=km(here,mid)
            if d<=2: continue
            if max(km(p,mid) for p in k)>1: case='far_quays_scattered'
            else:
                case='moved_one_quay' if len(k)==1 else 'moved'; fix[sid]=(f'{mid[0]:.6f}',f'{mid[1]:.6f}')
        stat['station_'+case]+=1
        audit.writerow({'feed':name,'stop_id':sid,'stop_name':st.get('stop_name',''),'case':case,'km':'' if here is None else round(km(here,(sum(p[0] for p in k)/len(k),sum(p[1] for p in k)/len(k))),2),
                        'old_lat':st.get('stop_lat',''),'old_lon':st.get('stop_lon',''),'new_lat':fix.get(sid,('',''))[0],'new_lon':fix.get(sid,('',''))[1],'quays':len(k)})
    sreg={}
    def sr(sid):
        if sid not in sreg:
            sreg[sid]=region(*where(stops[sid]))
        return sreg[sid]
    treg=collections.defaultdict(collections.Counter)
    sea={t for t,r in trips.items() if FERRY(routes[r['route_id']]['route_type'])}
    out_=set(); th=collections.defaultdict(lambda: True); sin={}
    for r in stop_times():
        if r['trip_id'] in trips and r['stop_id'] not in bad:
            treg[r['trip_id']][sr(r['stop_id'])]+=1
            if r['trip_id'] in sea:
                sid=r['stop_id']; pt=where(stops[sid])
                if sid not in sin: sin[sid]=inside(*pt) or near_land(*pt)
                if not sin[sid]: out_.add(r['trip_id'])
                if not (near(pt,TLL) or near(pt,HEL)): th[r['trip_id']]=False
    tb={}
    fold={}   # route_id -> (new route_id, line name): Swedish rail only (train_line)
    if country=='se':
        agn={x.get('agency_id',''):x.get('agency_name','') for x in R(z,'agency.txt')}
        for rid,r0 in routes.items():
            if r0['route_type'] in RAIL:
                ln=train_line(r0.get('route_long_name',''),agn.get(r0.get('agency_id',''),''))
                if ln: fold[rid]=('line:'+r0.get('agency_id','')+':'+ln, ln)
    for t,c in treg.items():
        if sum(c.values())<2: stat['drop_trip_one_stop']+=1; continue
        rt=routes[trips[t]['route_id']]['route_type']
        # VR's commuter trains (109) that stay inside Uusimaa are HSL's own (in the HSL file);
        # the ones beyond (R/T to Riihimäki, Tampere's M/O, H, G…) are kept (02.12 audit).
        if name=='vr' and rt=='109' and set(c)=={'Uusimaa'}: stat['drop_vr_commuter_dup']+=1; continue
        if country!='fi': out_.discard(t)   # Sweden's and Norway's feeds carry none of the four countries' lines
        if t in out_ and th[t]: stat['drop_tallinn_helsinki_dup']+=1; continue
        if t in out_: b=f'{country}_ferries'
        elif name=='hsl' and rt=='109': b='Uusimaa'
        elif rt in RAIL: b=f'{country}_trains'
        elif shared_line(routes[trips[t]['route_id']]): b=f'{country}_shared'
        elif rt in COACH or len(c)>=3: b=f'{country}_intercity'
        elif t in sail_times: b=f'{country}_intercity'   # the parts of one sailing stay together
        elif set(c) in SHARED_PAIRS.get(country,()): b=f'{country}_shared'
        else: b=c.most_common(1)[0][0]
        tb[t]=b; stat['trips_'+b]+=1
    useds=collections.defaultdict(set); used=collections.defaultdict(set); usedr=collections.defaultdict(set); useshape=collections.defaultdict(set)
    fl=R(z,'stop_times.txt').fieldnames
    for r in stop_times():
        b=tb.get(r['trip_id'])
        if b is None or r['stop_id'] in bad: continue
        useds[b].add(r['stop_id']); r['trip_id']=P+r['trip_id']; r['stop_id']=P+r['stop_id']
        W(b,'stop_times.txt',fl).writerow(r)
    for t,b in tb.items():
        r=dict(trips[t])
        if r['route_id'] in fold:
            r['trip_short_name']=r.get('trip_short_name') or routes[r['route_id']].get('route_short_name','')
            r['route_id']=fold[r['route_id']][0]
        usedr[b].add(r['route_id']); used[b].add(r['service_id'])
        sh=(r.get('shape_id') or '').strip()
        if sh: useshape[b].add(sh); r['shape_id']=P+sh
        else: r['shape_id']=''
        r['trip_id']=P+t; r['route_id']=P+r['route_id']; r['service_id']=P+r['service_id']
        W(b,'trips.txt',['route_id','service_id','trip_id','trip_headsign','trip_short_name','direction_id','block_id','wheelchair_accessible','shape_id']).writerow(r)
    # shapes.txt: only the shapes this region's trips use, thinned (Douglas–Peucker, ~3 m).
    want={sh for v in useshape.values() for sh in v}
    if want and 'shapes.txt' in z.namelist():
        pts=collections.defaultdict(list)
        for r in R(z,'shapes.txt'):
            if r['shape_id'] in want: pts[r['shape_id']].append((int(r['shape_pt_sequence']),float(r['shape_pt_lat']),float(r['shape_pt_lon'])))
        for b,shs in useshape.items():
            w=W(b,'shapes.txt',['shape_id','shape_pt_lat','shape_pt_lon','shape_pt_sequence'])
            for sh in sorted(shs):
                line=[(la,lo) for _,la,lo in sorted(pts.get(sh,[]))]
                for i,(la,lo) in enumerate(thin(line)):
                    w.writerow({'shape_id':P+sh,'shape_pt_lat':f'{la:.5f}','shape_pt_lon':f'{lo:.5f}','shape_pt_sequence':i})
                stat['shapes_'+b]+=1
    agf=list(R(z,'agency.txt'))
    agn={a.get('agency_id',''):a.get('agency_name','') for a in agf}
    tr=list(R(z,'transfers.txt'))
    for b in useds:
        par={parent(stops[s]) for s in useds[b]} & stops.keys()
        for sid in useds[b]|par:
            r=dict(stops[sid]); r['stop_id']=P+sid; ps=parent(r); r['parent_station']=(P+ps) if ps in stops else ''
            if sid in fix: r['stop_lat'],r['stop_lon']=fix[sid]
            cols=['stop_id','stop_name','stop_lat','stop_lon','location_type','parent_station','platform_code']
            if b.endswith('_ferries'):
                cols=cols+['stop_timezone']
                # Fintraffic writes Europe/Helsinki even for Stockholm: abroad, where it is wins.
                z=abroad_zone(*where(stops[sid])) if sin.get(sid) is False else ''
                if z: r['stop_timezone']=z
            elif b in {k for k,_ in OWN_ZONE}:
                cols=cols+['stop_timezone']; r['stop_timezone']=OWN_ZONE.get((b,sid.split('_')[0]),'')
            W(b,'stops.txt',cols).writerow(r)
        ags=set()
        folded={v[0]:(k,v[1]) for k,v in fold.items()}
        for rid in usedr[b]:
            if rid in folded:
                src,ln=folded[rid]; r=dict(routes[src]); r['route_short_name']=ln; r['route_long_name']=''
            else: r=dict(routes[rid])
            ags.add(r.get('agency_id','')); r['route_id']=P+rid
            cols=['route_id','agency_id','route_short_name','route_long_name','route_type','route_color','route_text_color']
            if b.endswith('_ferries'):
                # 13.12 (night: Turku → Stockholm boarded 18 min before sailing): the big ships in
                # Fintraffic's file close check-in as in our own ferry files (ferries.py).
                cols=cols+['boarding_lead_seconds']
                r['boarding_lead_seconds']=ferry_lead(agn.get(r.get('agency_id',''),''), r.get('route_type',''))
            r['agency_id']=P+r.get('agency_id','')
            W(b,'routes.txt',cols).writerow(r)
        for a in agf:
            if a.get('agency_id','') in ags:
                a=dict(a); a['agency_id']=P+a.get('agency_id',''); W(b,'agency.txt',['agency_id','agency_name','agency_url','agency_timezone','agency_lang']).writerow(a)
        for r in cal:
            if r['service_id'] in used[b]: r=dict(r); r['service_id']=P+r['service_id']; W(b,'calendar.txt',list(cal[0].keys())).writerow(r)
        for r in cd:
            if r['service_id'] in used[b] and S8<=r['date']<=E8: r=dict(r); r['service_id']=P+r['service_id']; W(b,'calendar_dates.txt',['service_id','date','exception_type']).writerow(r)
        # transfers.txt: station rules (minimum time, bans, 1.2) between stops of this region.
        # Stop-to-stop rows only (route/trip ones the app does not read yet).
        keep=useds[b]|par
        for r in tr:
            if r.get('from_route_id') or r.get('to_route_id') or r.get('from_trip_id') or r.get('to_trip_id'): continue
            if r.get('transfer_type') not in ('2','3'): continue
            if r.get('from_stop_id') in keep and r.get('to_stop_id') in keep:
                W(b,'transfers.txt',['from_stop_id','to_stop_id','transfer_type','min_transfer_time']).writerow(
                    {'from_stop_id':P+r['from_stop_id'],'to_stop_id':P+r['to_stop_id'],'transfer_type':r['transfer_type'],'min_transfer_time':r.get('min_transfer_time','')})
    print(name,'done',round(time.time()-T0),'s',flush=True)
for fh,_ in writers.values(): fh.close()
rep=[]
for b in sorted(os.listdir(out)):
    d=f'{out}/{b}'
    if not os.path.isdir(d) or b=='_audit': continue
    zp=f'{out}/{b}.zip'
    with zipfile.ZipFile(zp,'w',zipfile.ZIP_DEFLATED) as zz:
        for fn in os.listdir(d): zz.write(f'{d}/{fn}',fn)
    cnt=lambda fn: sum(1 for _ in open(f'{d}/{fn}'))-1
    rep.append((b,os.path.getsize(zp)/1e6,cnt('stops.txt'),cnt('trips.txt'),cnt('stop_times.txt')))
for r in sorted(rep,key=lambda r:-r[1]): print(f'{r[0]:22} {r[1]:7.1f} MB  stops {r[2]:6} trips {r[3]:7} stop_times {r[4]:9}')
print(dict(stat))
