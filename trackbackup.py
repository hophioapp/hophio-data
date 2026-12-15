# Rail tracks backup (15.12, Sergei + GPT: "we must not depend on Overpass answering during the
# nightly build"). The last OSM tracks that were fetched AND passed the checks are kept on the
# release (rail-tracks-<cc>.json.gz + rail-tracks-<cc>.meta.json). When Overpass gives nothing, or
# gives a set clearly smaller than the kept one, the kept set is used. Either set must fit the new
# timetable: on each train region the share of hops it lays on the tracks may not fall more than
# MAX_DROP below what the kept set reached. A set that does not fit is taken back off the region
# (it keeps the feed's own lines and then meets the usual size guard – the last good file stays).
# The backup is replaced only when a fresh set passed everywhere. Used backups are logged with
# their age. Rollback: without TRACKS_BACKUP the build behaves as before 15.12.
import os, json, gzip, shutil, datetime, subprocess, sys, re

MIN_WAYS_SHARE = 0.8     # a fresh set with fewer than this × the kept set's ways is not trusted
MAX_DROP = 0.10          # hop coverage may fall at most 10 points below the kept set's
MIN_FIRST = 0.5          # without a kept set: at least half of the hops on the tracks
MAX_AGE_DAYS = 120       # an older backup is not used (tracks change slowly, but not never)

def paths(folder, cc):
    return (os.path.join(folder, f'rail-tracks-{cc}.json.gz'), os.path.join(folder, f'rail-tracks-{cc}.meta.json'))

def load(folder, cc, today):
    """The kept set as (json path, meta) – unpacked next to the archive – or (None, reason)."""
    if not folder: return None, 'no backup folder'
    gz, mp = paths(folder, cc)
    if not (os.path.exists(gz) and os.path.exists(mp)): return None, 'no backup yet'
    try:
        meta = json.load(open(mp))
        age = (today - datetime.date.fromisoformat(meta['date'])).days
        if age > MAX_AGE_DAYS: return None, f'backup of {meta["date"]} is {age} days old (limit {MAX_AGE_DAYS})'
        js = gz[:-3]
        with gzip.open(gz, 'rb') as f, open(js, 'wb') as o: shutil.copyfileobj(f, o)
        json.load(open(js))['ways']   # readable
        meta['age'] = age
        return (js, meta), None
    except Exception as e:
        return None, f'backup unreadable ({e})'

def ways(path):
    return len(json.load(open(path))['ways'])

def fresh_ok(path, kept):
    """A fresh set is trusted when it is not clearly smaller than the kept one."""
    n = ways(path)
    if kept and n < kept[1]['ways'] * MIN_WAYS_SHARE:
        return False, f'{n} ways, the kept set has {kept[1]["ways"]}'
    return True, f'{n} ways'

def fits(rid, found, hops, meta):
    """Does a set fit this region of the new timetable?"""
    if hops == 0: return True
    share = found / hops
    ref = (meta or {}).get('coverage', {}).get(rid)
    floor = (ref[0] / ref[1] - MAX_DROP) if ref and ref[1] else MIN_FIRST
    return share >= floor

def apply(dst, rid, sets, here=None, run=subprocess.run):
    """Lay the trains of one region on the first set that fits. sets: [(label, tracks.json, meta)].
    Returns (label or None, found, hops). The region file is left as it was when none fits."""
    here = here or os.path.dirname(os.path.abspath(__file__))
    pre = dst + '.pre'; shutil.copyfile(dst, pre)
    try:
        for label, tracks, meta in sets:
            r = run([sys.executable, '-I', os.path.join(here, 'railshapes.py'), dst, tracks],
                    check=True, timeout=1800, capture_output=True, text=True)
            m = re.search(r'(\d+) of (\d+) hops', r.stdout)
            found, hops = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
            if fits(rid, found, hops, meta):
                print(f'{rid}: {r.stdout.strip()} [{label}]')
                return label, found, hops
            print(f'warning: {rid}: {label} tracks do not fit the new timetable ({found} of {hops} hops) – taken back')
            shutil.copyfile(pre, dst)
        return None, 0, 0
    finally:
        os.remove(pre)

def save(folder, cc, tracks, coverage, today):
    """Keep a fresh set that passed everywhere (written to the release beside the regions)."""
    gz, mp = paths(folder, cc)
    with open(tracks, 'rb') as f, gzip.open(gz, 'wb', compresslevel=9) as o: shutil.copyfileobj(f, o)
    json.dump({'date': today.isoformat(), 'ways': ways(tracks), 'coverage': coverage}, open(mp, 'w'), indent=1)
