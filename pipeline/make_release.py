"""Turn a build_draft.py --region all output into a versioned release folder.

releases/<version>/
  id_registry_<CC>.csv       every source ID -> place_id, one file per country
  <region>/places.csv, places.json, districts.csv, possible_duplicates.csv, stats.json
  <region>/changes.csv       what changed since the previous release of that region (if any)
  RELEASE.md                 counts per region and status

Usage: python make_release.py --build /tmp/build --version 2027.02 --dir-name current --previous releases/current --out releases/
"""
import argparse, csv, json, os, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from diff_release import diff, load  # noqa: E402

DROP = {"on_checklist", "staff_decision", "staff_name_fix"}
STATUSES = ["confirmed", "supported", "draft", "needs_check", "merged", "rejected"]
SHOWN = {"confirmed", "supported"}   # what a shop shows at checkout by default


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--previous", help="previous release folder, for changes.csv")
    ap.add_argument("--out", required=True)
    ap.add_argument("--dir-name", help="folder name under --out (default: the version), e.g. current")
    ap.add_argument("--notes-name", help="file name for the summary, e.g. RELEASE-NG.md (default RELEASE.md)")
    a = ap.parse_args()
    dst = os.path.join(a.out, a.dir_name or a.version)
    os.makedirs(dst, exist_ok=True)
    for f in os.listdir(a.build):
        if f.startswith("id_registry_") and f.endswith(".csv"):
            shutil.copy(os.path.join(a.build, f), os.path.join(dst, f))
    open(os.path.join(dst, "VERSION"), "w").write(a.version + "\n")
    lines = [f"# Release {a.version}", "",
             "Statuses: confirmed (checked by CETECH staff), supported (a named public record backs it, no staff check yet),",
             "draft (open sources only), needs_check (a question is open), merged (use merged_into), rejected (not a real place).",
             "Shops show confirmed and supported places by default. Every place_id stays valid for old orders.", "",
             "Places with a date in left_sources were not in the map sources of that release. They are kept and wait for a check.", "",
             "| Region | Places | " + " | ".join(STATUSES) + " | Changes since previous |",
             "|---|---|" + "---|" * len(STATUSES) + "---|"]
    regions = sorted(r for r in os.listdir(a.build) if os.path.isdir(os.path.join(a.build, r)))
    where = {}
    for region in regions:
        for r in csv.DictReader(open(os.path.join(a.build, region, "places.csv"), encoding="utf-8")):
            where[r["place_id"]] = region
    for region in regions:
        src, out = os.path.join(a.build, region), os.path.join(dst, region)
        os.makedirs(out, exist_ok=True)
        rows = list(csv.DictReader(open(os.path.join(src, "places.csv"), encoding="utf-8")))
        for r in rows:
            if r.get("left_sources") == "new":
                r["left_sources"] = a.version
        cols = [c for c in rows[0] if c not in DROP]
        with open(os.path.join(out, "places.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
        js = []
        for r in rows:
            o = {c: r[c] for c in cols}
            o["aliases"] = [x for x in r["aliases"].split(" | ") if x]
            for k in ("lat", "lon"):
                o[k] = float(r[k]) if r[k] else None
            o["source_count"] = int(r["source_count"] or 0)
            o["shown_at_checkout"] = r["status"] in SHOWN
            js.append(o)
        json.dump(js, open(os.path.join(out, "places.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        for n in ("districts.csv", "possible_duplicates.csv", "stats.json"):
            if os.path.exists(os.path.join(src, n)):
                shutil.copy(os.path.join(src, n), os.path.join(out, n))
        counts = {s: sum(1 for r in rows if r["status"] == s) for s in STATUSES}
        change = "first release"
        prev = a.previous and os.path.join(a.previous, region, "places.csv")
        if prev and os.path.exists(prev):
            ch = [(c[0], c[1], "moved to another region", where[c[0]]) if c[2] == "gone from sources" and c[0] in where else c
                  for c in diff(load(prev), {r["place_id"]: r for r in rows})]
            with open(os.path.join(out, "changes.csv"), "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f); w.writerow(["place_id", "name", "change", "detail"]); w.writerows(ch)
            kinds = {}
            for c in ch:
                kinds[c[2]] = kinds.get(c[2], 0) + 1
            change = ", ".join(f"{v} {k}" for k, v in sorted(kinds.items())) or "no changes"
        lines.append(f"| {region} | {len(rows)} | " + " | ".join(str(counts[s]) for s in STATUSES) + f" | {change} |")
    name = "RELEASE.md" if not a.notes_name else a.notes_name
    open(os.path.join(dst, name), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
