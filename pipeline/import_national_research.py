"""Read the national research register (National_Location_Master CSV) into regions/<R>/research.csv.

One row per place ID; each row goes to the folder named by the ID's region prefix, which is where
build_draft.py looks for it. Research is desk evidence: it adds aliases, evidence keys and pin advice,
and can mark a draft place 'supported' or 'needs_check'. It never overrides a staff answer, never
merges IDs and never moves a district (the proposed assembly is kept as a note only).
Only names, codes and advice are copied, never geometry or distances from other layers.

Usage: python import_national_research.py --master National_Location_Master_v0.3.csv --out regions/
       [--skip GH-AA] [--references National_Research_References_v0.3.csv]
"""
import argparse, csv, os
from collections import defaultdict

FIELDS = ["place_id", "assessment", "proposed_name", "proposed_district", "region_name", "pin_action",
          "relationship", "linked_id", "search_variants", "evidence", "research_decision", "question"]


def row(d):
    reason, nxt = d.get("Reason and limitations", "").strip(), d.get("Question / next action", "").strip()
    return {"place_id": d["Place ID"].strip(), "assessment": d.get("Research assessment", "").strip(),
            "proposed_name": d.get("Proposed name", "").strip(),
            "proposed_district": d.get("Proposed assembly", "").strip(),
            "region_name": d.get("Proposed region", "").strip(), "pin_action": d.get("Pin action", "").strip(),
            "relationship": "", "linked_id": d.get("Suggested linked ID", "").strip(),
            "search_variants": "|".join(x.strip() for x in d.get("Aliases as supplied", "").split("|") if x.strip()),
            "evidence": d.get("Evidence keys", "").strip(),
            "research_decision": d.get("Follow-up decision", "").strip(),
            "question": " ".join(x for x in (reason, nxt) if x)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--master", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--skip", nargs="*", default=[], help="region folders to leave as they are")
    ap.add_argument("--references")
    a = ap.parse_args()
    by_region = defaultdict(list)
    for d in csv.DictReader(open(a.master, encoding="utf-8-sig")):
        pid = d.get("Place ID", "").strip()
        reg = pid.rsplit("-", 1)[0]
        if pid and reg not in a.skip:
            by_region[reg].append(row(d))
    for reg, rows in sorted(by_region.items()):
        os.makedirs(os.path.join(a.out, reg), exist_ok=True)
        path = os.path.join(a.out, reg, "research.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, FIELDS); w.writeheader(); w.writerows(sorted(rows, key=lambda r: r["place_id"]))
        print(f"{len(rows):6d} rows -> {path}")
    if a.references:
        refs = list(csv.DictReader(open(a.references, encoding="utf-8-sig")))
        cols = list(refs[0].keys())
        path = os.path.join(a.out, "references.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(["key", "publisher", "supports", "url"])
            for r in refs:
                w.writerow([r[c].strip() for c in cols[:4]])
        print(f"{len(refs):6d} references -> {path}")


if __name__ == "__main__":
    main()
