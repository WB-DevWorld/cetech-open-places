"""Read staff review sheets (one or more .xlsx made by make_review_sheet.py) and write
regions/<region>/decisions.csv, additions.csv and review_notes.csv for build_draft.py.

Several people can each send a copy; rows are combined. If two people answered the same
place differently, the later file on the command line wins and the clash is listed.

Usage:
  python import_review_sheet.py --region GH-AA --out regions/ \
      --sheet "Kofi=greater-accra-Kofi.xlsx" --sheet "Ama=greater-accra-Ama.xlsx" [--date 2027-01-10]
"""
import argparse, csv, datetime, os, re
from openpyxl import load_workbook
from rapidfuzz import fuzz, process

PREFIX = re.compile(r"^\s*([A-Za-z]+)\s*(?:[:\-\u2013]|$)")


def reviewer(notes, staff, default):
    """'Benjamin: ...' or 'Emmanuel - ...' names who answered; small typos are matched to --staff names."""
    m = PREFIX.match(notes or "")
    if m and staff:
        hit = process.extractOne(m.group(1), staff, scorer=fuzz.ratio)
        if hit and hit[1] >= 75:
            return hit[0]
    return default

DEC_COLS = ["place_id", "staff_decision", "staff_name_fix", "staff_notes", "reviewed_by", "reviewed_at"]
ADD_COLS = ["name", "district", "lat", "lon", "staff_notes", "reviewed_by", "reviewed_at"]
NOTE_COLS = ["tab", "item", "answer", "reviewed_by"]


def rows(ws):
    it = ws.iter_rows(values_only=True)
    head = [str(h or "").strip() for h in next(it)]
    for r in it:
        yield {h: ("" if v is None else str(v).strip()) for h, v in zip(head, r)}


def read_existing(path, cols):
    if not os.path.exists(path):
        return []
    return list(csv.DictReader(open(path, encoding="utf-8")))


def write(path, cols, data):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", required=True)
    ap.add_argument("--out", required=True, help="the regions/ folder")
    ap.add_argument("--sheet", action="append", required=True, help="REVIEWER=path.xlsx (or just path.xlsx)")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--private-names", action="store_true",
                    help="keep reviewers' names out of the output (for the public repo): 'CETECH staff', name prefix removed from notes")
    ap.add_argument("--staff", default="", help="comma-separated reviewer names that may start a note, e.g. Benjamin,Emmanuel")
    a = ap.parse_args()
    folder = os.path.join(a.out, a.region)
    os.makedirs(folder, exist_ok=True)

    decisions = {d["place_id"]: d for d in read_existing(os.path.join(folder, "decisions.csv"), DEC_COLS)}
    additions = read_existing(os.path.join(folder, "additions.csv"), ADD_COLS)
    notes = read_existing(os.path.join(folder, "review_notes.csv"), NOTE_COLS)
    clashes = []
    staff = [x.strip() for x in a.staff.split(",") if x.strip()]
    for spec in a.sheet:
        who, path = spec.split("=", 1) if "=" in spec else (os.path.splitext(os.path.basename(spec))[0], spec)
        wb = load_workbook(path, read_only=True, data_only=True)
        for r in rows(wb["Places"]):
            filled = r.get("staff_decision") or r.get("staff_name_fix") or r.get("staff_notes")
            if not filled and not (r.get("name") and not r.get("place_id")):
                continue
            if r.get("place_id"):
                note = r.get("staff_notes", "")
                by = reviewer(note, staff, who)
                if a.private_names:
                    m = PREFIX.match(note)
                    if m and by != who:
                        note = note[m.end():].strip()
                    by = "CETECH staff"
                d = {"place_id": r["place_id"], "staff_decision": r.get("staff_decision", ""),
                     "staff_name_fix": r.get("staff_name_fix", ""), "staff_notes": note,
                     "reviewed_by": by, "reviewed_at": a.date}
                old = decisions.get(r["place_id"])
                if old and old["reviewed_by"] != who and (old["staff_decision"], old["staff_name_fix"]) != (d["staff_decision"], d["staff_name_fix"]):
                    clashes.append((r["place_id"], r.get("name", ""), f"{old['reviewed_by']}: {old['staff_decision']} {old['staff_name_fix']}".strip(),
                                    f"{who}: {d['staff_decision']} {d['staff_name_fix']}".strip()))
                decisions[r["place_id"]] = d
            elif r.get("name"):
                additions.append({"name": r["name"], "district": r.get("district", ""), "lat": r.get("lat", ""),
                                  "lon": r.get("lon", ""), "staff_notes": r.get("staff_notes", ""),
                                  "reviewed_by": who, "reviewed_at": a.date})
        if "Possible duplicates" in wb.sheetnames:
            for r in rows(wb["Possible duplicates"]):
                if r.get("staff_says") == "one place" and r.get("place_id_b") not in decisions:
                    decisions[r["place_id_b"]] = {"place_id": r["place_id_b"], "staff_decision": "merge into another place",
                                                  "staff_name_fix": "", "staff_notes": f"same as {r['place_id_a']} (duplicates tab)",
                                                  "reviewed_by": who, "reviewed_at": a.date}
                elif r.get("staff_says"):
                    notes.append({"tab": "Possible duplicates", "item": f"{r['place_id_a']} / {r['place_id_b']} {r['name_a']}",
                                  "answer": r["staff_says"], "reviewed_by": who})
        for tab, item, ans in (("Spelling merges", "place_id", "staff_says"), ("Checklist", "checklist_name", "staff_answer")):
            if tab in wb.sheetnames:
                for r in rows(wb[tab]):
                    if r.get(ans):
                        answer, by = r[ans], reviewer(r[ans], staff, who)
                        if a.private_names:
                            m = PREFIX.match(answer)
                            if m and by != who:
                                answer = answer[m.end():].strip()
                            by = "CETECH staff"
                        notes.append({"tab": tab, "item": f"{r.get(item)} {r.get('name', '')}".strip(), "answer": answer, "reviewed_by": by})

    write(os.path.join(folder, "decisions.csv"), DEC_COLS, sorted(decisions.values(), key=lambda d: d["place_id"]))
    if additions:
        cols = ADD_COLS + [c for c in additions[0] if c not in ADD_COLS]
        write(os.path.join(folder, "additions.csv"), cols, additions)
    write(os.path.join(folder, "review_notes.csv"), NOTE_COLS, notes)
    if clashes:
        write(os.path.join(folder, "clashes.csv"), ["place_id", "name", "first", "second"],
              [dict(zip(["place_id", "name", "first", "second"], c)) for c in clashes])
    print(f"{len(decisions)} decisions, {len(additions)} additions, {len(notes)} notes, {len(clashes)} clashes -> {folder}")


if __name__ == "__main__":
    main()
