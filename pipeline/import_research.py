"""Read a research workbook ('Reviewed places' tab) into regions/<region>/research.csv.

Research is documentary evidence gathered without a site visit. build_draft.py uses it for
aliases, evidence keys and pin advice, and marks a place 'supported' when a named record backs
it; it never overrides a staff answer. Only names, codes and advice are kept: no distances or
geometry derived from share-alike or other-licence layers.

Usage: python import_research.py --workbook research.xlsx --region GH-AA --out regions/
"""
import argparse, csv, os
from openpyxl import load_workbook

COLS = {"Place ID": "place_id", "Assessment": "assessment", "Proposed name": "proposed_name",
        "Proposed district": "proposed_district", "Region": "region_name", "Pin action": "pin_action",
        "Relationship": "relationship", "Linked ID": "linked_id", "Search variants to consider": "search_variants",
        "Evidence": "evidence", "Recommendation": "research_decision", "Reason or question for staff": "question"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workbook", required=True)
    ap.add_argument("--region", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tab", default="Reviewed places")
    a = ap.parse_args()
    ws = load_workbook(a.workbook, read_only=True, data_only=True)[a.tab]
    rows = [[("" if v is None else str(v).strip()) for v in r] for r in ws.iter_rows(values_only=True)]
    head_i = next(i for i, r in enumerate(rows) if "Place ID" in r)
    head = rows[head_i]
    out = []
    for r in rows[head_i + 1:]:
        d = dict(zip(head, r))
        if d.get("Place ID", "")[:3] == a.region[:3]:
            out.append({v: d.get(k, "") for k, v in COLS.items()})
    os.makedirs(os.path.join(a.out, a.region), exist_ok=True)
    path = os.path.join(a.out, a.region, "research.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(COLS.values())); w.writeheader(); w.writerows(out)
    print(len(out), "rows ->", path)


if __name__ == "__main__":
    main()
