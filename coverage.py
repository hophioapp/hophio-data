# Coverage (10.12, Sergei: "I think everything is loaded, but it is not"): which lines run in a
# country's full official file in the next days, but are in none of the regions we publish?
# Runs on the server for Sweden (its full file needs the Trafiklab key, which only the server has)
# and is imported by Tools/coverage_audit.py for Norway and Finland on our side.
# A line is "in the app" when its route_id is in a region, or – after the build's duplicate merge –
# a line with the same number and kind is; a ferry also when its operator runs in a ferry file.
# usage: python3 -I coverage.py <cc> <app data dir> <out.json> <reference.zip>... [--days 14]
import csv, collections, datetime, glob, io, json, os, sys, zipfile

KIND = lambda t: ("bus" if t in (3, 700, 701, 702, 704, 705, 711, 712, 715) or 700 <= t < 800 else
                  "tram" if t in (0, 900) or 900 <= t < 1000 else
                  "metro" if t in (1, 400, 401) else
                  "train" if t == 2 or 100 <= t < 200 else
                  "ferry" if t in (4, 1000, 1200) else
                  "coach" if 200 <= t < 300 else
                  "air" if 1100 <= t < 1200 else "other")

def rows(z, name):
    try:
        return csv.DictReader(io.TextIOWrapper(z.open(name), "utf-8-sig"))
    except KeyError:
        return iter(())

def kind_of(r):
    try:
        return KIND(int(r.get("route_type") or 3))
    except ValueError:
        return "bus"

def active_services(z, days, today=None):
    today = today or datetime.date.today()
    window = {(today + datetime.timedelta(d)).strftime("%Y%m%d") for d in range(days)}
    names = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    wd = {d: datetime.datetime.strptime(d, "%Y%m%d").weekday() for d in window}
    on = set()
    for c in rows(z, "calendar.txt"):
        for d in window:
            if c["start_date"] <= d <= c["end_date"] and c.get(names[wd[d]]) == "1":
                on.add(c["service_id"]); break
    for c in rows(z, "calendar_dates.txt"):
        if c["date"] in window and c["exception_type"] == "1":
            on.add(c["service_id"])
    return on

def routes_running(path, prefix, days, today=None):
    """route_id (with the build's prefix) → (agency, number, kind) for lines running soon."""
    z = zipfile.ZipFile(path)
    svc = active_services(z, days, today)
    running = collections.defaultdict(list)   # route → its trips that run in the window
    for t in rows(z, "trips.txt"):
        if t["service_id"] in svc:
            running[t["route_id"]].append(prefix + t["trip_id"])
    ag = {a.get("agency_id", ""): a["agency_name"] for a in rows(z, "agency.txt")}
    out = {}
    for r in rows(z, "routes.txt"):
        # flights and taxis on call (1501) are not in the app by design (slice.py drops them)
        if r["route_id"] not in running or kind_of(r) == "air" or (r.get("route_type") or "").strip() == "1501":
            continue
        num = (r.get("route_short_name") or r.get("route_long_name") or "").strip()
        out[prefix + r["route_id"]] = (ag.get(r.get("agency_id", ""), next(iter(ag.values()), "")), num, kind_of(r),
                                       tuple(running[r["route_id"]]))
    return out

def on_call(path, days, today=None):
    """16.12 (Östersund 154 and 164: in the national planner as plain buses, in none of our files):
    the lines of type 1501 that slice.py leaves out as taxis on call – said aloud, so that a town's
    missing line (Tools/town_official.py) can be told from a lost one."""
    z = zipfile.ZipFile(path)
    svc = active_services(z, days, today)
    n = collections.Counter(t["route_id"] for t in rows(z, "trips.txt") if t["service_id"] in svc)
    ag = {a.get("agency_id", ""): a["agency_name"] for a in rows(z, "agency.txt")}
    return sorted([ag.get(r.get("agency_id", ""), ""), (r.get("route_short_name") or "").strip(), (r.get("route_long_name") or "").strip(), n[r["route_id"]]]
                  for r in rows(z, "routes.txt") if n[r["route_id"]] and (r.get("route_type") or "").strip() == "1501")

def on_call_plain(path, days, today=None):
    """23.12 (Sörmland 306): lines of type 1501 with runs that nobody has to order (no pickup_type 2) – [operator, line,
    ordinary runs, ordered runs]. slice.py keeps those with more ordinary runs than ordered ones; the rest is to be read."""
    z = zipfile.ZipFile(path); svc = active_services(z, days, today)
    ag = {a.get("agency_id", ""): a["agency_name"] for a in rows(z, "agency.txt")}
    line = {r["route_id"]: (ag.get(r.get("agency_id", ""), ""), (r.get("route_short_name") or "").strip()) for r in rows(z, "routes.txt") if (r.get("route_type") or "").strip() == "1501"}
    trip = {t["trip_id"]: line[t["route_id"]] for t in rows(z, "trips.txt") if t["route_id"] in line and t["service_id"] in svc}
    ordered = {x["trip_id"] for x in rows(z, "stop_times.txt") if x["trip_id"] in trip and x.get("pickup_type") == "2"}
    n = collections.Counter((l, t in ordered) for t, l in trip.items())
    return sorted(([*l, n[l, False], n[l, True]] for l in set(trip.values()) if n[l, False]), key=lambda x: -x[2])

def compare(cc, ref, app_dir):
    """ref from routes_running; app_dir holds <cc>-*.zip and ferry-*.zip as the app gets them."""
    ids, keys, ferry_ops, trips = set(), set(), set(), set()
    # ferries between countries sit in their own files (ferry-*.zip, fi-ferries.zip…) – any of them counts
    files = sorted(set(glob.glob(os.path.join(app_dir, f"{cc}-*.zip")) + glob.glob(os.path.join(app_dir, "ferry-*.zip"))
                       + glob.glob(os.path.join(app_dir, "*-ferries.zip"))))
    for zp in files:
        z = zipfile.ZipFile(zp)
        kinds = {}
        for r in rows(z, "routes.txt"):
            ids.add(r["route_id"]); kinds[r["route_id"]] = kind_of(r)
            keys.add(((r.get("route_short_name") or r.get("route_long_name") or "").strip().lower(), kind_of(r)))
        # 10.12: Sweden's trains are gathered into one line per operator (se-trains) – a line of
        # the official file still counts when one of its trips, or a train of its number, is there.
        for t in rows(z, "trips.txt"):
            trips.add(t["trip_id"])
        # 13.12: a run folded into another one (fold.py) is still there – under its alias.
        if "trip_aliases.txt" in z.namelist():
            trips |= {a["alias_trip_id"] for a in rows(z, "trip_aliases.txt")}
        for t in rows(z, "trips.txt"):
            if t.get("trip_short_name"):
                keys.add((t["trip_short_name"].strip().lower(), kinds.get(t["route_id"], "bus")))
        if "ferr" in os.path.basename(zp):
            ferry_ops |= {a["agency_name"].split()[0].lower() for a in rows(z, "agency.txt")}
    missing = {rid: v for rid, v in ref.items() if rid not in ids and (v[1].lower(), v[2]) not in keys
               and not any(t in trips for t in v[3])
               and not (v[2] == "ferry" and v[0].split()[0].lower() in ferry_ops)}
    by = collections.defaultdict(list)
    for rid, (ag, num, kind, *_) in missing.items():
        by[(ag, kind)].append(num or rid)
    groups = sorted(({"agency": a, "kind": k, "count": len(v), "lines": sorted(set(v))[:40]} for (a, k), v in by.items()),
                    key=lambda g: -g["count"])
    return {"country": cc, "reference": len(ref), "missing": len(missing), "app_files": len(files), "groups": groups,
            "missing_routes": sorted(missing)}

def describe(path, prefix, ref, rids, days, today=None, limit=60):
    """11.12 night: what the missing lines are – the line's name, its trips' end stops, how many
    stops they have and how many of those have no usable place, and the days they run – so the
    report itself says why the build left them out (one stop, stops without a place, no stops)."""
    z = zipfile.ZipFile(path)
    want = {}   # trip id without prefix -> route id with prefix
    for rid in rids:
        if rid.startswith(prefix):
            for t in ref[rid][3][:3]:
                want[t[len(prefix):]] = rid
    if not want:
        return []
    names = {r["route_id"]: (r.get("route_long_name") or "").strip() for r in rows(z, "routes.txt") if prefix + r["route_id"] in rids}
    svc = {t["trip_id"]: t["service_id"] for t in rows(z, "trips.txt") if t["trip_id"] in want}
    seq = collections.defaultdict(list)
    for r in rows(z, "stop_times.txt"):
        if r["trip_id"] in want:
            seq[r["trip_id"]].append((int(r.get("stop_sequence") or 0), r["stop_id"]))
    used = {s for v in seq.values() for _, s in v}
    stops = {}
    for s in rows(z, "stops.txt"):
        if s["stop_id"] in used:
            try:
                la, lo = float(s.get("stop_lat") or "nan"), float(s.get("stop_lon") or "nan")
                ok = 34 <= la <= 72 and -25 <= lo <= 45   # slice.py badpoint
            except ValueError:
                ok = False
            stops[s["stop_id"]] = (s.get("stop_name", ""), ok)
    today = today or datetime.date.today()
    window = [(today + datetime.timedelta(d)).strftime("%Y%m%d") for d in range(days)]
    on = collections.defaultdict(set)
    want_svc = set(svc.values())
    wdn = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    for c in rows(z, "calendar.txt"):
        if c["service_id"] in want_svc:
            for d in window:
                if c["start_date"] <= d <= c["end_date"] and c.get(wdn[datetime.datetime.strptime(d, "%Y%m%d").weekday()]) == "1":
                    on[c["service_id"]].add(d)
    for c in rows(z, "calendar_dates.txt"):
        if c["service_id"] in want_svc and c["date"] in window:
            (on[c["service_id"]].add if c["exception_type"] == "1" else on[c["service_id"]].discard)(c["date"])
    out = []
    for t, rid in sorted(want.items(), key=lambda kv: (kv[1], kv[0])):
        st = [s for _, s in sorted(seq.get(t, []))]
        out.append({"agency": ref[rid][0], "line": ref[rid][1], "name": names.get(rid[len(prefix):], ""), "trip": t,
                    "from": stops.get(st[0], ("?",))[0] if st else "", "to": stops.get(st[-1], ("?",))[0] if st else "",
                    "stops": len(st), "stops_without_place": sum(1 for s in st if not stops.get(s, ("", False))[1]),
                    "days": sorted(on.get(svc.get(t), ()))})
    return out[:limit]

def main():
    a = sys.argv[1:]
    days = 14
    if "--days" in a:
        i = a.index("--days"); days = int(a[i + 1]); del a[i:i + 2]
    cc, app_dir, out, refs = a[0], a[1], a[2], a[3:]
    ref = {}
    for p in refs:
        ref.update(routes_running(p, os.path.basename(p)[:-4] + ":", days))
    res = compare(cc, ref, app_dir)
    res["details"] = [d for p in refs for d in describe(p, os.path.basename(p)[:-4] + ":", ref, set(res["missing_routes"]), days)][:60]
    res["on_call"] = [x for p in refs for x in on_call(p, days)]
    try: res["on_call_plain"] = [x for p in refs for x in on_call_plain(p, days)]
    except Exception as e: res["on_call_plain"] = []; print(f"warning: on_call_plain: {type(e).__name__} {e}")
    res.update(at=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), days=days, skipped_feeds=[])
    if res["app_files"] == 0 or res["reference"] == 0:
        sys.exit(f"coverage {cc}: nothing to compare (app files {res['app_files']}, reference lines {res['reference']})")
    json.dump(res, open(out, "w"), ensure_ascii=False, indent=1)
    print(f"coverage {cc}: reference {res['reference']} · missing {res['missing']} · app files {res['app_files']}")
    for g in res["groups"][:15]:
        print(f"  {g['agency']} · {g['kind']}: {g['count']} – {', '.join(g['lines'][:12])}")
    for d in res["details"][:20]:
        print(f"    {d['line']} {d['name']}: {d['from']} – {d['to']}, stops {d['stops']} (no place {d['stops_without_place']}), days {len(d['days'])}")

if __name__ == "__main__":
    main()
