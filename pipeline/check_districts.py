"""Check a list of Ghana district names (any era, old 10 regions or new 16) against
Overture/OpenStreetMap districts, and show the current region of each.

Usage: python check_districts.py --data DIR --checklist reference/checklist_ghana_districts.csv --out FILE
"""
import argparse, csv, os, re
import pyarrow.parquet as pq
from rapidfuzz import fuzz, process

# ISO 3166-2 codes of the 16 regions (2019 reorganisation) and what they were split from
REGIONS = {
    "GH-AA": ("Greater Accra", "Greater Accra"), "GH-AH": ("Ashanti", "Ashanti"), "GH-CP": ("Central", "Central"),
    "GH-EP": ("Eastern", "Eastern"), "GH-TV": ("Volta", "Volta"), "GH-OT": ("Oti", "Volta"),
    "GH-NP": ("Northern", "Northern"), "GH-NE": ("North East", "Northern"), "GH-SV": ("Savannah", "Northern"),
    "GH-UE": ("Upper East", "Upper East"), "GH-UW": ("Upper West", "Upper West"),
    "GH-WP": ("Western", "Western"), "GH-WN": ("Western North", "Western"),
    "GH-BO": ("Bono", "Brong Ahafo"), "GH-BE": ("Bono East", "Brong Ahafo"), "GH-AF": ("Ahafo", "Brong Ahafo"),
}
WORDS = re.compile(r"\b(municipal|metropolitan|district|assembly)\b", re.I)


def base(s):
    s = WORDS.sub("", s.lower())
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


QUAL = {"north", "south", "east", "west", "central", "upper", "lower"}


def quals(s):
    return set(base(s).split()) & QUAL


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--checklist", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    # Ghana only: the REGIONS table above is Ghana's
    rows = pq.read_table(os.path.join(a.data, "ov_gh_division.parquet")).to_pylist()
    counties = [r for r in rows if r["subtype"] == "county"]
    choices = {r["id"]: base(r["names"]["primary"]) for r in counties}
    byid = {r["id"]: r for r in counties}
    out = []
    for c in csv.DictReader(open(a.checklist, encoding="utf-8")):
        q = base(c["checklist_district"])
        best = process.extract(q, choices, scorer=fuzz.token_set_ratio, limit=3)
        best = process.extract(q, choices, scorer=fuzz.token_set_ratio, limit=8)
        exact = [b for b in best if b[1] >= 85 and quals(byid[b[2]]["names"]["primary"]) == quals(q)][:3]
        if not exact:
            # an old district with no qualifier that was later split (Atiwa -> Atiwa East + Atiwa West)
            strip = lambda x: " ".join(w for w in base(x).split() if w not in QUAL)
            split = [b for b in best if fuzz.ratio(strip(q), strip(byid[b[2]]["names"]["primary"])) >= 90
                     and quals(q) < quals(byid[b[2]]["names"]["primary"])]
            if split:
                names = [byid[b[2]]["names"]["primary"] for b in split]
                r = byid[split[0][2]]
                new_region, _ = REGIONS.get(r["region"], (r["region"], ""))
                out.append({**c, "match": "split into", "score": "", "open_data_district": "; ".join(names),
                            "current_region": new_region,
                            "region_changed": "yes" if new_region != c["checklist_region"] and not new_region.startswith(c["checklist_region"]) else "",
                            "overture_id": "; ".join(b[2] for b in split), "other_candidates": ""})
                continue
        best = exact
        old_region = c["checklist_region"]
        if best:
            r = byid[best[0][2]]
            new_region, was = REGIONS.get(r["region"], (r["region"], ""))
            out.append({**c, "match": "same" if best[0][1] >= 97 else "similar spelling", "score": round(best[0][1]),
                        "open_data_district": r["names"]["primary"], "current_region": new_region,
                        "region_changed": "yes" if new_region != old_region and not new_region.startswith(old_region) else "",
                        "overture_id": r["id"], "other_candidates": "; ".join(byid[b[2]]["names"]["primary"] for b in best[1:])})
        else:
            out.append({**c, "match": "not found", "score": "", "open_data_district": "", "current_region": "",
                        "region_changed": "", "overture_id": "", "other_candidates": ""})
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(out[0])); w.writeheader(); w.writerows(out)
    import collections
    print(collections.Counter(o["match"] for o in out), "region changed:", sum(1 for o in out if o["region_changed"]))


if __name__ == "__main__":
    main()
