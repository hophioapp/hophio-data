#!/usr/bin/env python3
# 23.12: the watchman that needs no Mac. watch.yml runs it every few hours: is the timetable server up and today's build
# there, do live vehicles come, does the settings page answer, is the nightly schedule still switched on?
# usage: python3 -I watch.py → prints the faults, exit 1 when there is one
import datetime as dt, json, os, sys, time, urllib.request
R = 'https://api.github.com/repos/hophioapp/hophio-data'
DATA = 'https://github.com/hophioapp/hophio-data/releases/download/latest/'
SITE = 'https://hophioapp.github.io/config/v2/manifest.json'
LIVE = 'https://hophio-realtime.lyhio.workers.dev/v1/vehicles?'
CITIES = {'helsinki': 'city=helsinki&bbox=60.10,24.70,60.30,25.20', 'stockholm': 'city=stockholm&bbox=59.20,17.80,59.45,18.25', 'no-oslo': 'city=no-oslo&bbox=59.80,10.55,60.00,10.95'}


def get(url, head=False):
    err = None
    for i in range(3):
        try:
            q = urllib.request.Request(url, method='HEAD' if head else 'GET', headers={'User-Agent': 'transit-check'})
            if 'api.github.com' in url and os.environ.get('GH_TOKEN'): q.add_header('Authorization', 'Bearer ' + os.environ['GH_TOKEN'])
            with urllib.request.urlopen(q, timeout=30) as r: return r.read()
        except Exception as e: err = e; time.sleep(5 * i + 1)
    raise err


def faults(get, now):
    """now in UTC → list of faults. By 12:00 UTC the day's build must be out (it ends by 08:40, a late one by 10:40)."""
    out = []
    def ask(what, f):
        try: f()
        except Exception as e: out.append(f'{what}: {type(e).__name__} {str(e)[:120]}')
    def data():
        m = json.loads(get(DATA + 'manifest.json')); t = dt.datetime.strptime(m['generated'], '%Y-%m-%dT%H:%M:%SZ')
        need = now.date() if now.hour >= 12 else now.date() - dt.timedelta(1)
        if t.date() < need: out.append(f'timetables are of {t:%d.%m %H:%M} UTC, those of {need:%d.%m} are missing')
        if len(m['regions']) < 60: out.append(f"only {len(m['regions'])} regions on the server")
        for p in m.get('problems') or []: out.append(f'build: {p}')
        get(DATA + 'fi-uusimaa.zip', True)
    def settings():
        if not json.loads(get(SITE)).get('serial'): out.append('settings on the site: no serial')
    def schedule():
        s = json.loads(get(R + '/actions/workflows/nightly.yml'))['state']
        if s != 'active': out.append(f'the nightly schedule is off: {s}')
    ask('timetable server', data); ask('settings on the site', settings); ask('nightly schedule', schedule)
    if 5 <= now.hour <= 20:   # daytime in all four countries: a big city without one vehicle is a fault
        for c, q in CITIES.items():
            def live():
                if not json.loads(get(LIVE + q)).get('vehicles'): out.append(f'live vehicles, {c}: none')
            ask(f'live vehicles, {c}', live)
    return out


if __name__ == '__main__':
    f = faults(get, dt.datetime.now(dt.timezone.utc)); print('\n'.join(f) or 'all well'); sys.exit(bool(f))
