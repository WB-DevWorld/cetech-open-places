"""Show what changed between two builds of one region, before anything is released.

Lists places added, gone, renamed, moved more than --move-km, put in another district, or
whose status changed. A place that is gone from the sources is never dropped from a release:
it is listed here so staff can retire or merge it (it may still be used by zones or orders).

Usage: python diff_release.py OLD/places.csv NEW/places.csv [--md report.md] [--csv changes.csv]
"""
import argparse, csv, math


def km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def load(path):
    return {r["place_id"]: r for r in csv.DictReader(open(path, encoding="utf-8"))}


def coords(r):
    try:
        return float(r["lat"]), float(r["lon"])
    except (TypeError, ValueError):
        return None


def diff(old, new, move_km=0.5):
    out = []
    for pid in sorted(set(old) | set(new)):
        o, n = old.get(pid), new.get(pid)
        if not o:
            out.append((pid, n["name"], "added", f"{n['kind']}, {n['district'] or 'no district'}")); continue
        if not n:
            out.append((pid, o["name"], "gone from sources", "keep or retire: may be used by zones or orders")); continue
        if n.get("left_sources") and not o.get("left_sources"):
            out.append((pid, n["name"], "not in the sources", f"kept and marked for checking, {n.get('status')}"))
        if o["name"] != n["name"]:
            out.append((pid, n["name"], "renamed", f"{o['name']} -> {n['name']}"))
        if o["district"] != n["district"]:
            out.append((pid, n["name"], "district changed", f"{o['district']} -> {n['district']}"))
        if o.get("status") != n.get("status"):
            out.append((pid, n["name"], "status changed", f"{o.get('status')} -> {n.get('status')}"))
        co, cn = coords(o), coords(n)
        if co and cn and km(co, cn) > move_km:
            out.append((pid, n["name"], "moved", f"{km(co, cn):.1f} km"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("old"); ap.add_argument("new")
    ap.add_argument("--move-km", type=float, default=0.5)
    ap.add_argument("--md"); ap.add_argument("--csv")
    a = ap.parse_args()
    old, new = load(a.old), load(a.new)
    changes = diff(old, new, a.move_km)
    counts = {}
    for c in changes:
        counts[c[2]] = counts.get(c[2], 0) + 1
    summary = f"{len(old)} -> {len(new)} places. " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items())) if changes else "No changes."
    print(summary)
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(["place_id", "name", "change", "detail"]); w.writerows(changes)
    if a.md:
        with open(a.md, "w", encoding="utf-8") as f:
            f.write(f"# Changes\n\n{summary}\n\n| place_id | name | change | detail |\n|---|---|---|---|\n")
            for c in changes:
                f.write("| " + " | ".join(str(x).replace("|", "/") for x in c) + " |\n")


if __name__ == "__main__":
    main()
