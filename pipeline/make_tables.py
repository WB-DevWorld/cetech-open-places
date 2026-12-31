"""Write the two small tables that a project needs when it only keeps a place_id.

releases/<version>/regions.csv   code, country, name, status (current or old), notes. A copy of regions/regions.csv.
releases/<version>/old_ids.csv   IDs that are no longer offered:
  old_id    the ID as it was given out
  use_now   the ID to use instead; empty when no place takes over
  reason    same_place, not_a_place, or left_the_sources
  name      the name it had
  version   the release in which it was first listed here

An ID is never given to another place. One that was listed before stays listed, unless its
place is back in the list. A place that is missing from a new build is added here as
left_the_sources, so that no ID ever disappears without a word.

Usage: python make_tables.py --release releases/current [--previous OLD_RELEASE_FOLDER] [--regions regions]
"""
import argparse, csv, glob, os, shutil, sys

COLUMNS = ["old_id", "use_now", "reason", "name", "version"]


def read(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def places(release):
    return {r["place_id"]: r for p in glob.glob(os.path.join(release, "*-*", "places.csv")) for r in read(p)}


def final(pid, now):
    """Follow merges to the place that is offered today, or '' when there is none."""
    seen = set()
    while pid in now and now[pid]["status"] == "merged" and pid not in seen:
        seen.add(pid)
        pid = now[pid]["merged_into"]
    return pid if pid in now and now[pid]["status"] not in ("merged", "rejected") else ""


def old_ids(now, listed, before, version):
    first = {r["old_id"]: r for r in listed}
    out = {}
    for pid, p in now.items():
        if p["status"] in ("merged", "rejected"):
            use = final(pid, now) if p["status"] == "merged" else ""
            out[pid] = [use, "same_place" if p["status"] == "merged" else "not_a_place", p["name"]]
    for pid in set(first) | set(before):
        if pid not in now:
            was = first.get(pid, {})
            name = was.get("name") or before.get(pid, {}).get("name", "")
            target = was.get("use_now") or before.get(pid, {}).get("merged_into", "")
            use = final(target, now) if target else ""
            out[pid] = [use, "same_place" if use else (was.get("reason") or "left_the_sources"), name]
    return [[pid, *out[pid], first.get(pid, {}).get("version") or version] for pid in sorted(out)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--release", default="releases/current")
    ap.add_argument("--previous", help="the release before this one; without it, only this release's own table is read")
    ap.add_argument("--regions", default="regions")
    a = ap.parse_args()
    with open(os.path.join(a.release, "VERSION"), encoding="utf-8") as f:
        version = f.read().strip()
    path = os.path.join(a.release, "old_ids.csv")
    listed = read(os.path.join(a.previous, "old_ids.csv")) if a.previous else read(path)
    rows = old_ids(places(a.release), listed, places(a.previous) if a.previous else {}, version)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLUMNS)
        w.writerows(rows)
    shutil.copy(os.path.join(a.regions, "regions.csv"), os.path.join(a.release, "regions.csv"))
    print(len(rows), "old IDs")


if __name__ == "__main__":
    sys.exit(main())
