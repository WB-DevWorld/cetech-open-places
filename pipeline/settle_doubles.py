"""Find places that stand twice in a release, where the sources themselves show that the two are one.

Three rules, all within one region and only for the same display name. Nothing else is settled here:
  moved   the place left the sources because its one source record now belongs to the other place
          (left_sources and linked_id)
  record  both carry the same Wikidata item and lie at most 15 km apart
  rough   one is known only from dr5hn, whose positions are rough, and exactly one other place of that name
          lies in the same district, at most 6 km away
A place that staff have decided on is never touched. Of two places the one with more sources stays; then the
older ID. The rest stays in possible_duplicates.csv for a person who knows the country.

Writes rows for regions/<region>/decisions.csv, so that every build applies them and a person can overrule them.

Usage: python settle_doubles.py --release releases/current --regions regions --countries NG KE ZA --date 2027-01-02 [--keep-apart ID ...]
"""
import argparse, collections, csv, glob, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_draft as b  # noqa: E402
from diff_release import coords, km  # noqa: E402

COLUMNS = ["place_id", "staff_decision", "staff_name_fix", "staff_notes", "reviewed_by", "reviewed_at"]
BY = "Source comparison (not staff-checked)"
OPEN = ("draft", "needs_check")
MAX_KM = 15
ROUGH_KM = 6


def same_name(p, q):
    """Same display name, apart from accents, spaces and words like Estate. Two different names of one place
    (Bauchi and Yakubu) are left to a person, who also decides which one is shown."""
    return bool(b.key(p["name"])) and b.key(p["name"]) == b.key(q["name"]) and b.quals(p["name"]) == b.quals(q["name"])


def find(places, decided=(), apart=()):
    """[(place that goes, place that stays, reason)]"""
    byid = {p["place_id"]: p for p in places}
    free = lambda p: p["status"] in OPEN and p["place_id"] not in decided and p["place_id"] not in apart
    out = {}
    for p in places:
        q = byid.get(p["linked_id"])
        if p["left_sources"] and q and free(p) and q["status"] not in ("merged", "rejected") and p["region"] == q["region"] \
                and not (p["overture_id"] or p["geonames_id"] or p["dr5hn_id"]) and same_name(p, q):
            out[p["place_id"]] = (q["place_id"], "its only source record now belongs to the other place")
    groups = collections.defaultdict(list)
    for p in places:
        if p["status"] not in ("merged", "rejected") and p["place_id"] not in out:
            for w in filter(None, p["wikidata"].split(";")):
                groups[p["region"], w].append(p)
    for (_, w), g in sorted(groups.items()):
        g.sort(key=lambda p: (not p["status"] in ("confirmed", "supported"), -int(p["source_count"]), p["place_id"]))
        stays = g[0]
        for p in g[1:]:
            a, c = coords(p), coords(stays)
            if free(p) and p["place_id"] not in out and stays["place_id"] not in out and same_name(p, stays) and a and c and km(a, c) <= MAX_KM:
                out[p["place_id"]] = (stays["place_id"], f"both are Wikidata {w}")
    named = collections.defaultdict(list)
    for p in places:
        if p["status"] not in ("merged", "rejected") and p["place_id"] not in out and coords(p):
            named[p["region"], p["district"], b.key(p["name"])].append(p)
    stay = {v[0] for v in out.values()}
    for g in named.values():
        for p in g:
            near = [q for q in g if q is not p and same_name(p, q) and km(coords(p), coords(q)) <= ROUGH_KM]
            if p["sources"] == "dr5hn" and p["district"] and free(p) and p["place_id"] not in stay and len(near) == 1 \
                    and near[0]["sources"] != "dr5hn":
                out[p["place_id"]] = (near[0]["place_id"], "known only from dr5hn's rough position, same name and district, close by")
    return [(byid[k], byid[v[0]], v[1]) for k, v in sorted(out.items())]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--release", default="releases/current")
    ap.add_argument("--regions", default="regions")
    ap.add_argument("--countries", nargs="+", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--keep-apart", nargs="*", default=[])
    a = ap.parse_args()
    decided = {r["place_id"] for r in b.read_rows(a.regions, "decisions.csv")}
    for cc in a.countries:
        b.CC = cc
        total = 0
        for path in sorted(glob.glob(os.path.join(a.release, f"{cc}-*", "places.csv"))):
            with open(path, encoding="utf-8", newline="") as f:
                found = find(list(csv.DictReader(f)), decided, a.keep_apart)
            if not found:
                continue
            total += len(found)
            out = os.path.join(a.regions, os.path.basename(os.path.dirname(path)), "decisions.csv")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            new = not os.path.exists(out)
            with open(out, "a", encoding="utf-8", newline="") as f:
                w = csv.writer(f, lineterminator="\n")
                if new:
                    w.writerow(COLUMNS)
                for p, q, why in found:
                    w.writerow([p["place_id"], "merge into another place", "", f"Merge into {q['place_id']} {q['name']}: {why}", BY, a.date])
                    print(p["place_id"], p["name"], "->", q["place_id"], q["name"], "|", why)
        print(cc, total, "doubles settled")


if __name__ == "__main__":
    sys.exit(main())
