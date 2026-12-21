"""Turn a build_draft.py output folder into one Excel sheet for staff review.

Usage: python make_review_sheet.py --draft out/GH-AA --districts-check out/ghana_districts_check.csv --xlsx FILE
"""
import argparse, csv, json, os
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter

HEAD = PatternFill("solid", fgColor="1F3A5F")
REVIEW = PatternFill("solid", fgColor="FFF4CC")
WARN = PatternFill("solid", fgColor="FDE2E1")
DECISIONS = "keep,rename,merge into another place,wrong district,not a real place,not sure"


def read(p):
    return list(csv.DictReader(open(p, encoding="utf-8"))) if os.path.exists(p) else []


def sheet(wb, title, rows, cols=None, widths=None, review_cols=(), warn=None):
    ws = wb.create_sheet(title)
    cols = cols or (list(rows[0]) if rows else [])
    ws.append(cols)
    for i, c in enumerate(cols, 1):
        cell = ws.cell(1, i)
        cell.font = Font(bold=True, color="FFFFFF"); cell.fill = HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    for r in rows:
        ws.append([r.get(c, "") for c in cols])
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(c, 16)
        if c in review_cols:
            for row in range(2, len(rows) + 2):
                ws.cell(row, i).fill = REVIEW
    if warn:
        for n, r in enumerate(rows, 2):
            if warn(r):
                for i in range(1, len(cols) + 1):
                    if cols[i - 1] not in review_cols:
                        ws.cell(n, i).fill = WARN
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--draft", required=True)
    ap.add_argument("--districts-check")
    ap.add_argument("--xlsx", required=True)
    a = ap.parse_args()
    stats = json.load(open(os.path.join(a.draft, "stats.json")))
    places = read(os.path.join(a.draft, "places.csv"))
    wb = Workbook()
    ws = wb.active; ws.title = "Read me"
    lines = [
        f"CETECH open location list: {stats['region']} draft for staff review",
        "",
        f"{stats['places']} places, merged from {sum(stats['raw_records'].values())} source records: "
        + ", ".join(f"{k} {v}" for k, v in stats["raw_records"].items()) + ".",
        "osm = OpenStreetMap (read through Overture Maps), geonames = GeoNames, dr5hn = countries-states-cities.",
        f"{stats['by_source_count'].get('1', 0)} places come from one source only; "
        f"{sum(v for k, v in stats['by_source_count'].items() if k != '1')} were confirmed by two or three sources.",
        "",
        "How to review (yellow columns are yours):",
        "1. Places tab: filter by district. For each place pick staff_decision. Use staff_name_fix for the spelling",
        "   customers and riders actually use, and staff_notes for anything else (e.g. 'part of Madina', 'new estate').",
        "2. Spelling merges tab: places joined because the spellings were close. Say 'wrong' if they are two places.",
        "3. Possible duplicates tab: same name, a few km apart, kept separate. Say if they are one place.",
        "4. Checklist tab: the names on our own list. 'not found in open sources' needs a staff answer: real place? where?",
        "5. Add missing places at the bottom of the Places tab with name, district and a landmark; leave place_id empty.",
        "",
        "Rows in red need a second look: place outside the district boundaries, or merged by similar spelling.",
        "",
        "Rules: nothing here is copied from Google, classifieds sites or any other closed list. Each place keeps its source IDs and",
        "licence. place_id never changes once given out, even if the name changes. Nothing used by an order is deleted.",
        "Licence of this draft: ODbL 1.0 (because it includes OpenStreetMap data), with GeoNames credited (CC BY 4.0).",
    ]
    for l in lines:
        ws.append([l])
    ws["A1"].font = Font(bold=True, size=14)
    ws.column_dimensions["A"].width = 120

    pcols = ["place_id", "name", "status", "staff_decision", "staff_name_fix", "staff_notes", "research", "pin_check",
             "linked_id", "merged_into", "aliases", "kind", "district",
             "district_check", "on_checklist", "sources", "source_count", "merge_notes", "lat", "lon", "coord_source",
             "evidence", "osm_id", "geonames_id", "dr5hn_id", "overture_id", "wikidata", "population", "licences"]
    for p in places:
        p["lat"], p["lon"] = (float(p["lat"]) if p["lat"] else ""), (float(p["lon"]) if p["lon"] else "")
        p["source_count"] = int(p["source_count"])
    pw = {"name": 24, "aliases": 36, "district": 30, "district_check": 22, "merge_notes": 40, "staff_notes": 30,
          "staff_decision": 20, "staff_name_fix": 18, "overture_id": 20, "licences": 40, "on_checklist": 16}
    ws = sheet(wb, "Places", places, pcols, pw, review_cols=("staff_decision", "staff_name_fix", "staff_notes"),
               warn=lambda r: r["district_check"] or r["merge_notes"] or r.get("status") == "needs_check")
    dv = DataValidation(type="list", formula1=f'"{DECISIONS}"', allow_blank=True)
    ws.add_data_validation(dv); dv.add(f"C2:C{len(places) + 500}")

    fuzzy = [{"place_id": p["place_id"], "name": p["name"], "district": p["district"], "merge_notes": p["merge_notes"],
              "staff_says": ""} for p in places if p["merge_notes"]]
    ws = sheet(wb, "Spelling merges", fuzzy, widths={"name": 24, "district": 30, "merge_notes": 70, "staff_says": 20},
               review_cols=("staff_says",))
    dv2 = DataValidation(type="list", formula1='"right: same place,wrong: two places,not sure"', allow_blank=True)
    ws.add_data_validation(dv2); dv2.add(f"E2:E{len(fuzzy) + 1}")

    dups = read(os.path.join(a.draft, "possible_duplicates.csv"))
    for d in dups:
        d["staff_says"] = ""
    ws = sheet(wb, "Possible duplicates", dups, widths={"name_a": 22, "name_b": 22, "district_a": 30, "district_b": 30},
               review_cols=("staff_says",))
    dv3 = DataValidation(type="list", formula1='"one place,two places,not sure"', allow_blank=True)
    ws.add_data_validation(dv3); dv3.add(f"H2:H{len(dups) + 1}")

    chk = read(os.path.join(a.draft, "checklist_check.csv"))
    for c in chk:
        c["staff_answer"] = ""
    sheet(wb, "Checklist", chk, widths={"checklist_name": 26, "match": 24, "matched_names": 30, "district_match": 40, "staff_answer": 40},
          review_cols=("staff_answer",), warn=lambda r: r["match"] == "not found in open sources")

    sheet(wb, "Districts", read(os.path.join(a.draft, "districts.csv")), widths={"name": 40, "overture_id": 38})
    if a.districts_check:
        dc = read(a.districts_check)
        sheet(wb, "Ghana districts check", dc,
              widths={"checklist_district": 30, "open_data_district": 50, "other_candidates": 40, "overture_id": 38},
              warn=lambda r: r["match"] in ("not found", "split into") or r["region_changed"])
    src = [
        {"source": "OpenStreetMap (via Overture Maps 2026-12-16, divisions theme)", "used_for": "suburbs, neighbourhoods, towns, district boundaries",
         "licence": "ODbL 1.0", "attribution": "© OpenStreetMap contributors"},
        {"source": "GeoNames (GH dump, downloaded 2026-12-20)", "used_for": "towns, villages, suburbs (PPLX), spellings",
         "licence": "CC BY 4.0", "attribution": "GeoNames (geonames.org)"},
        {"source": "dr5hn countries-states-cities (latest release)", "used_for": "regions; a few towns",
         "licence": "ODbL 1.0", "attribution": "dr5hn/countries-states-cities-database"},
        {"source": "CETECH staff", "used_for": "confirmations, corrections, missing places", "licence": "ours (published under ODbL with the rest)",
         "attribution": "CETECH"},
        {"source": "Not used: Google Maps/Places, classifieds sites, MaxMind", "used_for": "Google only live at checkout; MaxMind only to guess a shopper's country",
         "licence": "terms forbid copying into a dataset", "attribution": ""},
    ]
    sheet(wb, "Sources & licences", src, widths={"source": 55, "used_for": 55, "licence": 40, "attribution": 40})
    wb.save(a.xlsx)
    print("saved", a.xlsx)


if __name__ == "__main__":
    main()
