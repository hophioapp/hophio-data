#!/usr/bin/env python3
"""04.12 (owner: start the server-side OSM walking links, ROUTE-PLANNER-PLAN 03.12 §2).

Real walks between stops along OSM streets and paths, computed at the nightly build; the phone
stays fully offline and only reads the result. Written into each region zip as `hophio_walks.txt`:

    from_stop_id,to_stop_id,meters,step_free
    A,B,412,1

- `meters` is the real walked distance (never time: the app turns it into time at the person's
  own pace, plan §2 "store distance and time separately").
- Directed: a row A→B says nothing about B→A (one-way footways, a no-entry passage).
- `step_free` 0 when the shortest walk uses steps (highway=steps) or a step-only passage; the
  step-free walk, if one exists and is longer, is a second row with step_free 1. So the
  accessibility profile never gets a staircase.
- Stops of NEIGHBOURING regions: walks are computed on the whole country's stops; a region file
  carries every row whose from-stop is in that region (the to-stop may be in the next region).

This module is the pure core (graph + search), with no OSM library: the reader that turns a
.osm.pbf into ways (osmium, on the nightly machine) feeds `Graph.add_way`. Tested on small
graphs in test_walks.py.
"""
import heapq, math

# What a person may walk on. Motorways and their links, and anything foot=no, are left out.
WALKABLE = {"footway", "path", "pedestrian", "steps", "living_street", "residential", "service",
            "unclassified", "tertiary", "tertiary_link", "secondary", "secondary_link", "primary",
            "primary_link", "track", "cycleway", "corridor", "platform", "road", "trunk", "trunk_link"}
MAX_SNAP_M = 120      # a stop farther than this from any walkable way gets no OSM walks (falls back)
DETOUR_MAX = 3.0      # a walk longer than 3× the straight line is a sign of a bad snap: dropped


def meters(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12_742_000 * math.asin(math.sqrt(h))


def walkable(tags):
    """(may walk, one-way for walkers, has steps) for an OSM way's tags; None if not walkable."""
    hw = tags.get("highway")
    if tags.get("foot") in ("no", "private") or tags.get("access") in ("no", "private") and tags.get("foot") not in ("yes", "designated", "permissive"):
        return None
    if hw not in WALKABLE and tags.get("public_transport") != "platform" and tags.get("railway") != "platform":
        return None
    # Walkers ignore oneway=yes on roads; only oneway:foot or oneway on footways/steps binds them.
    one = tags.get("oneway:foot") or (tags.get("oneway") if hw in ("footway", "path", "steps", "pedestrian", "corridor") else None)
    steps = hw == "steps" or tags.get("wheelchair") == "no"
    return (one in ("yes", "1", "true"), one == "-1", steps)


class Graph:
    def __init__(self):
        self.pt = {}      # node id -> (lat, lon)
        self.adj = {}     # node id -> [(node, meters, steps)]

    def add_node(self, nid, lat, lon):
        self.pt[nid] = (lat, lon)

    def add_way(self, nodes, tags):
        w = walkable(tags)
        if w is None:
            return
        fwd_only, back_only, steps = w
        for a, b in zip(nodes, nodes[1:]):
            if a not in self.pt or b not in self.pt:
                continue
            d = meters(self.pt[a], self.pt[b])
            self.adj.setdefault(a, []); self.adj.setdefault(b, [])   # both ends snap, even one-way
            if not back_only:
                self.adj.setdefault(a, []).append((b, d, steps))
            if not fwd_only:
                self.adj.setdefault(b, []).append((a, d, steps))

    def nearest(self, p):
        """The nearest graph node to a stop and the distance to it (a plain scan; the nightly build
        uses `Grid`)."""
        best = min(((meters(p, q), n) for n, q in self.pt.items() if n in self.adj), default=None)
        return (best[1], best[0]) if best and best[0] <= MAX_SNAP_M else None

    def walks_from(self, src, limit, step_free):
        """Shortest walked metres from node `src` to every node within `limit`."""
        dist = {src: 0.0}
        h = [(0.0, src)]
        while h:
            d, n = heapq.heappop(h)
            if d > dist.get(n, math.inf):
                continue
            for m, w, steps in self.adj.get(n, ()):
                if step_free and steps:
                    continue
                nd = d + w
                if nd <= limit and nd < dist.get(m, math.inf):
                    dist[m] = nd
                    heapq.heappush(h, (nd, m))
        return dist


class Grid:
    """Nodes in ~200 m cells, for snapping thousands of stops fast."""
    def __init__(self, g, cell=0.002):
        self.g, self.c, self.cells = g, cell, {}
        for n, p in g.pt.items():
            if n in g.adj:
                self.cells.setdefault((int(p[0] / cell), int(p[1] / cell * 0.5)), []).append(n)

    def nearest(self, p):
        i, j = int(p[0] / self.c), int(p[1] / self.c * 0.5)
        cand = [n for di in (-1, 0, 1) for dj in (-1, 0, 1) for n in self.cells.get((i + di, j + dj), ())]
        best = min(((meters(p, self.g.pt[n]), n) for n in cand), default=None)
        return (best[1], best[0]) if best and best[0] <= MAX_SNAP_M else None


def stop_walks(g, stops, radius, snap=None):
    """stops: {stop_id: (lat, lon)}. Returns [(from, to, meters, step_free)] for every ordered pair
    of stops within `radius` of real walk (snap distance at both ends included)."""
    snap = snap or Grid(g)
    at = {}
    for sid, p in stops.items():
        s = snap.nearest(p)
        if s:
            at.setdefault(s[0], []).append((sid, s[1]))
    rows = []
    for sid, p in stops.items():
        s = snap.nearest(p)
        if not s:
            continue
        node, d0 = s
        for step_free in (False, True):
            dist = g.walks_from(node, radius - d0, step_free)
            for n, d in dist.items():
                for tid, d1 in at.get(n, ()):
                    if tid == sid:
                        continue
                    total = d0 + d + d1
                    if total > radius or total > DETOUR_MAX * max(meters(p, stops[tid]), 30):
                        continue
                    rows.append((sid, tid, round(total), step_free))
    # One row per (from, to, step_free); a step-free row only when it differs from the plain one.
    best = {}
    for a, b, m, sf in rows:
        k = (a, b, sf)
        if k not in best or m < best[k]:
            best[k] = m
    out = []
    for (a, b, sf), m in sorted(best.items()):
        if sf:
            plain = best.get((a, b, False))
            if plain is not None and plain == m:
                continue   # the shortest walk is already step-free: the plain row says so
            out.append((a, b, m, 1))
        else:
            free = best.get((a, b, True))
            out.append((a, b, m, 1 if free == m else 0))
    return out


def write(rows, path):
    with open(path, "w", newline="") as fh:
        fh.write("from_stop_id,to_stop_id,meters,step_free\n")
        for a, b, m, sf in rows:
            fh.write(f"{a},{b},{m},{sf}\n")


def graph_from_pbf(path, bbox=None):
    """Read the walkable ways of an .osm.pbf (Geofabrik extract) into a Graph. Needs pyosmium
    (pip install osmium) – on the nightly machine only; the core above has no dependency.
    bbox = (min_lat, min_lon, max_lat, max_lon) keeps only nodes inside (a region plus a margin)."""
    import osmium  # noqa: imported here on purpose

    g = Graph()

    class H(osmium.SimpleHandler):
        def way(self, w):
            tags = {t.k: t.v for t in w.tags}
            if walkable(tags) is None:
                return
            ids = []
            for n in w.nodes:
                if not n.location.valid():
                    continue
                lat, lon = n.location.lat, n.location.lon
                if bbox and not (bbox[0] <= lat <= bbox[2] and bbox[1] <= lon <= bbox[3]):
                    continue
                g.add_node(n.ref, lat, lon)
                ids.append(n.ref)
            g.add_way(ids, tags)

    H().apply_file(path, locations=True)
    return g


def region_rows(rows, region_stops):
    """The rows a region file carries: every walk that starts at one of its stops (the other end
    may be in the next region – walks across a region border)."""
    return [r for r in rows if r[0] in region_stops]
