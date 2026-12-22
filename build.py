# Nightly: download the Nordic timetables, cut them into regions, fold repeated runs, check each
# region and write out/<country>-<region>.zip plus out/manifest.json. A region that fails a check
# is left out (the app keeps yesterday's copy). usage: python3 -I build.py <workdir> [previous manifest.json]
import sys,os,json,subprocess,zipfile,csv,io,hashlib,datetime,unicodedata,re,shutil,urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trackbackup
BACKUP=os.environ.get('TRACKS_BACKUP') or None   # 15.12: the kept OSM tracks (unset: as before)
HERE=os.path.dirname(os.path.abspath(__file__)); work=os.path.abspath(sys.argv[1]); prev={}
prev_generated=None
if len(sys.argv)>2 and os.path.exists(sys.argv[2]):
    _pm=json.load(open(sys.argv[2])); prev={r['id']:r for r in _pm.get('regions',[])}; prev_generated=(_pm.get('generated') or '')[:10] or None
src=json.load(open(os.path.join(HERE,'sources.json'))); out=os.path.join(work,'out'); os.makedirs(out,exist_ok=True)
# Ferry lanes from OpenStreetMap per country (seashapes.py, 02.12): ferries without shapes follow them.
BOXES={'fi':'59.3,19.0,70.2,31.7','se':'55.0,10.5,69.2,24.3','no':'57.8,4.0,71.3,31.3'}
today=datetime.date.today(); start=today.strftime('%Y%m%d'); problems=[]; regions=[]
def slug(s):
    s=s.replace('ø','o').replace('Ø','O').replace('æ','ae').replace('Æ','Ae')
    s=unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+','-',s).strip('-')
def fetch(url,path,gzip=False):
    url=re.sub(r'\{(\w+)\}',lambda m: os.environ[m.group(1)],url)
    cmd=['curl','-sSLf','--retry','3','--max-time','1800','-o',path,url]+(['--compressed'] if gzip else [])
    # 16.12: the error text goes into the public manifest.json – never the address, it can hold a key.
    r=subprocess.run(cmd,stderr=subprocess.DEVNULL)
    if r.returncode: raise RuntimeError(f'curl exit {r.returncode}')
def kept_days(r):
    """How old the last good file of a region is, in days (99 when unknown)."""
    try: return (today-datetime.date.fromisoformat(r.get('built') or r.get('kept') or prev_generated)).days
    except Exception: return 99
def check(zp):
    z=zipfile.ZipFile(zp); n=lambda f: sum(1 for _ in io.TextIOWrapper(z.open(f),'utf-8'))-1
    trips,stops=n('trips.txt'),n('stops.txt')
    days={}
    for r in csv.DictReader(io.TextIOWrapper(z.open('calendar_dates.txt'),'utf-8')) if 'calendar_dates.txt' in z.namelist() else []:
        if r['exception_type']=='1': days.setdefault(r['date'],0); days[r['date']]+=1
    runs_today=any(d==start for d in days) or 'calendar.txt' in z.namelist()
    return trips,stops,runs_today
for country,c in src.items():
    d=os.path.join(work,country); os.makedirs(d,exist_ok=True); zips=[]
    border=os.path.join(d,'borders.json'); fetch(c['borders']['url'],border)
    for f in c['feeds']:
        p=os.path.join(d,f['id']+'.zip')
        try: fetch(f['url'],p,f.get('gzip',False)); zips.append(p)
        except Exception as e: problems.append(f"{country}/{f['id']}: download failed ({e})")
    if not zips: continue
    lanes=os.path.join(d,'ferry-lanes.json')
    try:
        subprocess.run([sys.executable,'-I',os.path.join(HERE,'seashapes.py'),'--fetch',BOXES[country],lanes],check=True,timeout=1500)
    except Exception as e:
        lanes=None; print(f'warning: {country}: OSM ferry lanes not fetched ({e}) – ferries stay straight')
    if lanes:   # published beside the regions (checking the lanes, 02.12); the app ignores it
        import zipfile as _z
        with _z.ZipFile(os.path.join(out,f'osm-ferry-lanes-{country}.zip'),'w',_z.ZIP_DEFLATED) as zz: zz.write(lanes,'ferry-lanes.json')
    # 10.12 (owner: Swedish trains drawn as straight lines): OSM tracks, trains follow them (railshapes.py).
    # 15.12 (Sergei + GPT): the last checked set is kept on the release (trackbackup.py) and used
    # when Overpass is silent; each set must fit the new timetable, the backup is renewed only by a
    # fresh set that passed everywhere.
    tracks=os.path.join(d,'rail-tracks.json') if country in ('se','no') else None
    track_sets=[]; fresh_cov={}; fresh_all_ok=False
    if tracks:
        kept,why_not=trackbackup.load(BACKUP,country,today)
        try:
            subprocess.run([sys.executable,'-I',os.path.join(HERE,'railshapes.py'),'--fetch',BOXES[country],tracks],check=True,timeout=3000)
            ok,info=trackbackup.fresh_ok(tracks,kept)
            if ok: track_sets.append(('fresh',tracks,kept[1] if kept else None)); fresh_all_ok=True
            else: print(f'warning: {country}: fresh OSM tracks not trusted ({info})')
        except Exception as e: print(f'warning: {country}: OSM tracks not fetched ({e})')
        if kept:
            track_sets.append((f'backup of {kept[1]["date"]}, {kept[1]["age"]} days old',kept[0],kept[1]))
            if not fresh_all_ok: print(f'{country}: OSM tracks from the backup of {kept[1]["date"]} ({kept[1]["age"]} days old, {kept[1]["ways"]} ways)')
        elif not fresh_all_ok: print(f'warning: {country}: no tracks ({why_not}) – trains stay as the feed draws them')
        if not track_sets: tracks=None
    cut=os.path.join(d,'cut'); shutil.rmtree(cut,ignore_errors=True)
    env=dict(os.environ,START=start,DAYS='60')
    subprocess.run([sys.executable,'-I',os.path.join(HERE,'slice.py'),country,border,c['borders']['name'],cut]+zips,check=True,env=env)
    for fn in sorted(os.listdir(cut)):
        if not fn.endswith('.zip'): continue
        name=fn[:-4]; rid=slug(name if name.startswith(country+'_') else f'{country}-{name}').replace('_','-')
        dst=os.path.join(out,rid+'.zip')
        try:
            import stopfix; m=stopfix.fix(os.path.join(cut,fn))   # 17.12: a stop 50 km off – before any path is drawn
            if m: print(f'{rid}: misplaced stops moved: {" ".join(m)}')
        except Exception as e: print(f'warning: {rid}: misplaced stops not looked at ({e})')
        try:
            for sid,n,pl in stopfix.name_platforms(os.path.join(cut,fn)): print(f'{rid}: stop named by a number only, now "{n}" platform "{pl}": {sid}')   # 21.12
        except Exception as e: print(f'warning: {rid}: number-only stop names not looked at ({e})')
        try:
            import ghosts   # 17.12: pattern runs every four hours round the clock (Skåne) – no bus comes
            for g in ghosts.drop(os.path.join(cut,fn)): print(f'{rid}: {g[1]} pattern runs dropped, calendar {g[0]}, every {g[2]:g} h, lines {" ".join(g[3])}')
        except Exception as e: print(f'warning: {rid}: pattern runs not looked for ({e})')
        if country=='fi':
            try:
                import traindays   # 22.12: a train ordered for one day stands in the file every such weekday
                for n,l,off in traindays.drop(os.path.join(cut,fn)): print(f'{rid}: train {n} ({l}) does not run on {len(off)} days, taken out: {" ".join(x.strftime("%d.%m") for x in off)}')
            except Exception as e: print(f'warning: {rid}: train days not looked at ({e})')
            try:
                import restdays   # 22.12: Härmän Liikenne's file knows no public holidays (Seinäjoki, 290 runs on Christmas Day)
                for day,n in restdays.drop(os.path.join(cut,fn)): print(f'{rid}: harma: no buses on {day:%d.%m}, a public holiday: {n} runs taken out')
                for day,w,n in restdays.epiphany(os.path.join(cut,fn)): print(f'{rid}: matka: {w}: weekday buses do not run on {day:%d.%m}: {n} runs taken out')
            except Exception as e: print(f'warning: {rid}: public holidays not looked at ({e})')
        subprocess.run([sys.executable,'-I',os.path.join(HERE,'fold.py'),os.path.join(cut,fn),dst],check=True)
        # 09.12 (Sergei): the same bus in two sources (HSL U-lines and Matkahuolto) – approved
        # rules in dedup.py; the removed ids stay as aliases for live data.
        for dd in c.get('dedup',[]):
            try:
                r=subprocess.run([sys.executable,'-I',os.path.join(HERE,'dedup.py'),'apply',dst,dd['preferred'],','.join(dd['others']),json.dumps(dd.get('links',[]))],
                                 check=True,capture_output=True,text=True,timeout=1800)
                print(f'{rid}: duplicates (dropped, aliases) {r.stdout.strip()}')
            except Exception as e: print(f'warning: {rid}: duplicate check failed ({e}) – region kept as built')
        # 16.12: a source that repeats part of the others' buses with its own minutes (VARELY).
        for dl in c.get('dedup_loose',[]):
            try:
                r=subprocess.run([sys.executable,'-I',os.path.join(HERE,'dedup.py'),'loose',dst,','.join(dl['existing']),dl['new']]+(['any-operator'] if dl.get('any_operator') else [])+(['existing-stays'] if dl.get('existing_stays') else []),
                                 check=True,capture_output=True,text=True,timeout=1800)
                print(f"{rid}: same buses in {dl['new']} (dropped old, dropped new, fewer dates) {r.stdout.strip()}")
            except Exception as e: print(f'warning: {rid}: {dl["new"]} duplicate check failed ({e}) – region kept as built')
        try:
            import ferries; n=ferries.snap_terminals(dst)
            if n: print(f'{rid}: {n} ferry quays moved onto the Tallinn terminal buildings')
        except Exception as e: print(f'warning: {rid}: Tallinn terminals not snapped ({e})')
        if lanes and country in BOXES:
            try: subprocess.run([sys.executable,'-I',os.path.join(HERE,'seashapes.py'),dst,lanes],check=True,timeout=900)
            except Exception as e: print(f'warning: {rid}: sea lanes failed ({e}) – ferries stay straight')
        if tracks:
            try:
                label,found,hops=trackbackup.apply(dst,rid,track_sets)
                if label=='fresh': fresh_cov[rid]=[found,hops]
                elif hops or label is None: fresh_all_ok=False   # the fresh set missed or did not fit here
                if label is None: print(f'warning: {rid}: no track set fits – trains stay as the feed draws them')
            except Exception as e: fresh_all_ok=False; print(f'warning: {rid}: rail tracks failed ({e}) – trains stay as the feed draws them')
        try:
            # 19.12: bus runs the source leaves without a road (Nordland: 7 %) – from the runs that have it,
            # in Norway also from Entur's planner. Nobody answers: the line stays as the source gives it.
            import roadshapes; n,g,a=roadshapes.fill(dst, roadshapes.ask_entur if country=='no' else None)
            if n: print(f'{rid}: {g} of {n} bus runs without a road drawn ({a} hops from the planner)')
        except Exception as e: print(f'warning: {rid}: missing roads not filled ({e})')
        try:
            import closed; n=closed.drop(dst)   # 17.12: stations only passed – last, the paths are drawn
            if n: print(f'{rid}: {n} rows where nobody gets on or off dropped')
        except Exception as e: print(f'warning: {rid}: passed stations kept ({e})')
        trips,stops,ok_today=check(dst); size=os.path.getsize(dst)
        why=None
        if trips==0 or stops==0: why='empty'
        elif not ok_today: why='no service today'
        elif rid in prev and size < prev[rid]['bytes']*0.5 and not (rid=='fi-trains' and start<='20261211'): why=f"size fell from {prev[rid]['bytes']} to {size}"   # 09.12: fi-trains is passenger-only, a third of the old size
        # 18.12: Fintraffic did not answer at 07:00 (vr, matka, fiferries) and 8 Finnish regions went out
        # without their trains and coaches (Etelä-Karjala -39 % trips) – only 5 fell below half the size.
        # A country with a source not downloaded keeps yesterday's files (up to 3 days: a dead address
        # must not freeze the country until its files are too old and drop out).
        elif rid in prev and any(p.startswith(country+'/') and 'download failed' in p for p in problems) and kept_days(prev[rid]) < 3:
            why='a source of the country was not downloaded'
        if why:
            problems.append(f'{rid}: {why} – not published'); os.remove(dst); continue
        regions.append({'id':rid,'country':country,'name':name,'bytes':size,'trips':trips,'stops':stops,'built':today.isoformat(),
                        'sha256':hashlib.sha256(open(dst,'rb').read()).hexdigest(),
                        'attribution':'; '.join(sorted({f['attribution'] for f in c['feeds']}))})
    if tracks and fresh_all_ok and track_sets and track_sets[0][0]=='fresh':
        trackbackup.save(out,country,tracks,fresh_cov,today); print(f'{country}: track backup renewed ({trackbackup.ways(tracks)} ways)')
    # 10.12: Sweden's full file stays for the coverage report (coverage.py, a later workflow step) –
    # only the server has its key. Moved out of the folder removed below; never published.
    if country=='se':
        for p in zips: shutil.move(p,os.path.join(work,os.path.basename(p)))
    shutil.rmtree(d,ignore_errors=True)
# Ferries Tallinn – Helsinki from the operators' booking timetables (ferries.py, 1.2).
try:
    import ferries
    dst=os.path.join(out,'ferry-tallinn-helsinki.zip')
    n=ferries.build(dst, today=today, previous=(prev.get('ferry-tallinn-helsinki') or {}).get('trips'))
    regions.append({'id':'ferry-tallinn-helsinki','country':'ee','name':'Ferries Tallinn – Helsinki','bytes':os.path.getsize(dst),
                    'trips':n,'stops':len(ferries.PIERS),'sha256':hashlib.sha256(open(dst,'rb').read()).hexdigest(),
                    'attribution':'Tallink, Viking Line, Eckerö Line (operators’ timetables)'})
except Exception as e:
    problems.append(f'ferry-tallinn-helsinki: {e} – not published')
# Ferries Sweden – Finland without open data (ferries_nordic.py, 06.12): Wasaline Umeå – Vaasa,
# Eckerö Linjen Grisslehamn – Eckerö, Finnlines Kapellskär – Långnäs – Naantali.
try:
    import ferries_nordic
    dst=os.path.join(out,'ferry-nordic.zip')
    n=ferries_nordic.build(dst, today=today, previous=(prev.get('ferry-nordic') or {}).get('trips'))
    # 20.12: these ships had no shape and were drawn straight over the islands (Långnäs – Naantali).
    try:
        lanes=os.path.join(work,'nordic-lanes.json')
        subprocess.run([sys.executable,'-I',os.path.join(HERE,'seashapes.py'),'--fetch','58.7,10.0,63.9,22.3',lanes],check=True,timeout=1500)
        subprocess.run([sys.executable,'-I',os.path.join(HERE,'seashapes.py'),dst,lanes],check=True,timeout=900)
    except Exception as e: print(f'warning: ferry-nordic: sea lanes failed ({e}) – ferries stay straight')
    regions.append({'id':'ferry-nordic','country':'se','name':'Ferries Sweden – Finland','bytes':os.path.getsize(dst),
                    'trips':n,'stops':len(ferries_nordic.PIERS),'sha256':hashlib.sha256(open(dst,'rb').read()).hexdigest(),
                    'attribution':'Wasaline, Eckerö Linjen, Finnlines (operators’ timetables)'})
except Exception as e:
    problems.append(f'ferry-nordic: {e} – not published')
# 15.12 (Sergei + GPT): a region left out tonight is still served – its file on the release is
# yesterday's (only what passed is uploaded, nothing is deleted). The manifest says so, with the
# file's age, so the checks see what the app gets. Not past 30 days; the problem stays listed.
built_ids={r['id'] for r in regions}
for rid,r in prev.items():
    if rid in built_ids or not any(p.startswith(rid+':') or p.startswith(r.get('country','')+'/') for p in problems): continue
    built=r.get('built') or r.get('kept') or prev_generated
    try: age=(today-datetime.date.fromisoformat(built)).days
    except Exception: age=None
    if age is None or age>30: problems.append(f'{rid}: last good file too old to keep ({built})'); continue
    regions.append(dict(r,built=built,kept=True)); print(f'{rid}: last good file of {built} ({age} days old) stays on the release')
json.dump({'generated':datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),'validFrom':start,'days':60,
           'regions':regions,'problems':problems},open(os.path.join(out,'manifest.json'),'w'),ensure_ascii=False,indent=1)
print(f'{len(regions)} regions, {len(problems)} problems'); [print(' -',p) for p in problems]
sys.exit(1 if not regions else 0)
