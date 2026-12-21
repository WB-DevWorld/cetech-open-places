"""Decide whether a refreshed release may merge on its own.

Passes (exit 0) when, in every region: place_ids are unique across the release, no
confirmed or supported place disappeared, and fewer than 5% of places changed name or
moved to another region. Otherwise exits 1 and prints why, so the pull request waits for a person.

Usage: python release_gate.py releases/current
"""
import csv, glob, os, sys


def main(folder):
    problems, ids = [], []
    for f in sorted(glob.glob(os.path.join(folder, "*", "places.csv"))):
        rows = list(csv.DictReader(open(f, encoding="utf-8")))
        ids += [r["place_id"] for r in rows]
        ch_path = os.path.join(os.path.dirname(f), "changes.csv")
        if not os.path.exists(ch_path) or not rows:
            continue
        ch = list(csv.DictReader(open(ch_path, encoding="utf-8")))
        region = os.path.basename(os.path.dirname(f))
        gone = [c for c in ch if c["change"] == "gone from sources"]
        risky = [c for c in ch if c["change"] in ("renamed", "moved to another region")]
        if len(risky) > 0.05 * len(rows):
            problems.append(f"{region}: {len(risky)} renames or region moves out of {len(rows)} places")
        if gone:
            problems.append(f"{region}: {len(gone)} places no longer in the sources (keep or retire them by hand)")
    if len(ids) != len(set(ids)):
        problems.append("duplicate place_id across the release")
    if problems:
        print("Needs a person:\n- " + "\n- ".join(problems))
        return 1
    print(f"Gate passed: {len(ids)} places, IDs unique, no risky changes.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
