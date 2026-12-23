#!/usr/bin/env python3
# 23.12: is it time for a new copy, and is this folder whole? usage: keep.py <folder> <tag of the last copy>
# prints the new tag (data-YYYY-MM-DD) when the last one is 7 days older and every region's checksum is right; else why not.
import datetime as dt, hashlib, json, os, sys


def tag(folder, last):
    m = json.load(open(os.path.join(folder, 'manifest.json'))); day = m['generated'][:10]
    if (dt.date.fromisoformat(day) - dt.date.fromisoformat(last[5:])).days < 7: return f'the last copy {last} is fresh enough'
    def good(r):
        p = os.path.join(folder, r['id'] + '.zip')
        if not os.path.exists(p): return False
        with open(p, 'rb') as h: return hashlib.sha256(h.read()).hexdigest() == r['sha256']
    bad = [r['id'] for r in m['regions'] if not good(r)]
    if bad or len(m['regions']) < 60: return f"not kept: {len(m['regions'])} regions, missing or different {bad}"
    if m.get('problems'): return 'not kept: that build had problems'
    return 'data-' + day


if __name__ == '__main__': print(tag(*sys.argv[1:3]))
