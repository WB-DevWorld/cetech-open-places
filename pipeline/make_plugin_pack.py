"""Write the one-file place list of a country. Shops install it, such as the CETECH WooCommerce Delivery Engine.

releases/<version>/packs/<CC>.zip holds
  <CC>.txt      the places, tab separated, in the 19 columns of a GeoNames country file, plus
                20: every GeoNames ID of the place (first = most likely the same record)
                21: status (confirmed, supported, draft, needs_check)
                22: place_id of the town above an area, from regions/<region>/towns.csv.
                    Empty where nobody has checked it yet, and for a town itself.
New columns are only ever added at the end.
  LICENCE.md    the licence and attribution, which must stay with the data

Column 1 is our own place_id. Regions use their ISO 3166-2 code (GH-AA), districts
GH-AA-D<OpenStreetMap relation number>, or in Togo, where the source has no such number,
TG-M-O<first 8 characters of the Overture ID>. A place without a known district has column 12 empty.
Merged and rejected places are left out (old_ids.csv lists them); the name and GeoNames IDs of a merged
place go to the place it was merged into. Region names come from regions/regions.csv.

Drafts are in the file on purpose: towns such as Accra and Tema are still drafts, and a shop
needs them. The shop's own delivery areas decide where it delivers.

The ZIP has fixed dates, so the same release always gives the same bytes.

Usage: python make_plugin_pack.py --release releases/current [--country GH] [--licence LICENSE-DATA.md]
Without --country it writes every country.
"""
import argparse, csv, glob, os, sys, zipfile

# Checked places first: when two places share a name in one district, a shop keeps the first.
ORDER = ["confirmed", "supported", "draft", "needs_check"]
FEATURE = {"town": "PPL", "village": "PPL", "hamlet": "PPL"}   # everything else is part of a town: PPLX


def clean(text):
    return " ".join(str(text or "").split())


def names(text):
    """The aliases of one row, one name each (a few rows hold a comma list in one alias)."""
    out = []
    for part in (text or "").replace(",", " | ").split(" | "):
        part = clean(part)
        if part and part not in out:
            out.append(part)
    return out


def line(pid, name, aliases, lat, lon, cls, code, cc, admin1, admin2, date, geonames=(), status="", town=""):
    cols = [pid, clean(name), clean(name), ",".join(aliases), str(lat), str(lon), cls, code, cc, "", admin1, admin2,
            "", "", "0", "", "", "", date, ",".join(geonames), status, town]
    return "\t".join(cols)


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def region_names(regions_dir, cc):
    return {r["code"][3:]: r["name"] for r in read(os.path.join(regions_dir, "regions.csv"))
            if r["country"] == cc and r["status"] == "current"}


def countries(regions_dir):
    return list(dict.fromkeys(r["country"] for r in read(os.path.join(regions_dir, "regions.csv"))))


def district_id(d):
    """A district's own part of its ID. Stops on a district that has no lasting number."""
    number = d["osm_id"].split("@")[0].lstrip("r")
    if number.isdigit():
        return "D" + number, number
    short = d["overture_id"][:8]
    if len(short) == 8:
        return "O" + short, "O" + short
    raise SystemExit(f"{d['region']}: district {d['name']} has neither an OpenStreetMap nor an Overture ID")


def towns_above(regions_dir, by_id):
    """place_id -> place_id of its town, as people checked it."""
    out = {}
    for path in sorted(glob.glob(os.path.join(regions_dir, "*", "towns.csv"))):
        for r in read(path):
            pid, town = r["place_id"], r["town_id"]
            if pid[:2] != next(iter(by_id))[:2]:
                continue
            for i in (pid, town):
                if i not in by_id or by_id[i]["status"] not in ORDER:
                    raise SystemExit(f"{path}: {i} is not a place in the list")
            if by_id[town]["kind"] != "town" or pid == town:
                raise SystemExit(f"{path}: {town} cannot be the town above {pid}")
            out[pid] = town
    for pid, town in out.items():
        if town in out:
            raise SystemExit(f"{town} is the town above {pid} and has a town above itself")
    return out


def build(release, cc, regions_dir="regions"):
    version = open(os.path.join(release, "VERSION"), encoding="utf-8").read().strip()
    regions = region_names(regions_dir, cc)
    found = {os.path.basename(os.path.dirname(p))[3:] for p in glob.glob(os.path.join(release, f"{cc}-*", "places.csv"))}
    if found != set(regions):
        raise SystemExit(f"{cc}: region folders {sorted(found)} do not match the region list {sorted(regions)}")

    places, districts, out = [], {}, []
    for code in sorted(regions):
        folder = os.path.join(release, f"{cc}-{code}")
        places += read(os.path.join(folder, "places.csv"))
        out.append(line(f"{cc}-{code}", regions[code], [], "", "", "A", "ADM1", cc, code, "", version))
        for d in read(os.path.join(folder, "districts.csv")):
            districts[(f"{cc}-{code}", d["name"])] = district_id(d)
    for (region, name), (part, number) in sorted(districts.items()):
        out.append(line(f"{region}-{part}", name, [], "", "", "A", "ADM2", cc, region[3:], number, version))

    geonames = {}
    for r in read(os.path.join(release, f"id_registry_{cc}.csv")):
        if r["source"] == "geonames":
            geonames.setdefault(r["place_id"], []).append(r["source_id"])
    by_id = {p["place_id"]: p for p in places}
    towns = towns_above(regions_dir, by_id)
    extra_names, extra_ids = {}, {}
    for p in places:
        if p["status"] != "merged":
            continue
        target, seen = p["merged_into"], set()
        while target in by_id and by_id[target]["status"] == "merged" and target not in seen:
            seen.add(target)
            target = by_id[target]["merged_into"]
        extra_names.setdefault(target, []).extend([p["name"]] + names(p["aliases"]))
        extra_ids.setdefault(target, []).extend(geonames.get(p["place_id"], []))

    for p in sorted((p for p in places if p["status"] in ORDER), key=lambda p: (ORDER.index(p["status"]), p["place_id"])):
        pid = p["place_id"]
        first = [i for i in p["geonames_id"].split(";") if i]
        ids = list(dict.fromkeys(first + geonames.get(pid, []) + extra_ids.get(pid, [])))
        aliases = [n for n in dict.fromkeys(names(p["aliases"]) + [clean(n) for n in extra_names.get(pid, [])]) if n != clean(p["name"])]
        out.append(line(pid, p["name"], aliases, p["lat"], p["lon"], "P", FEATURE.get(p["kind"], "PPLX"), cc, p["region"][3:],
                        districts.get((p["region"], p["district"]), ("", ""))[1], version, ids, p["status"], towns.get(pid, "")))
    return "\n".join(out) + "\n"


def write(release, cc, licence, regions_dir="regions"):
    os.makedirs(os.path.join(release, "packs"), exist_ok=True)
    path = os.path.join(release, "packs", f"{cc}.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, text in ((f"{cc}.txt", build(release, cc, regions_dir)), ("LICENCE.md", open(licence, encoding="utf-8").read())):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, text)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--release", default="releases/current")
    ap.add_argument("--country", help="two letters; without it, every country")
    ap.add_argument("--regions", default="regions")
    ap.add_argument("--licence", default="LICENSE-DATA.md")
    a = ap.parse_args()
    for cc in [a.country] if a.country else countries(a.regions):
        path = write(a.release, cc, a.licence, a.regions)
        print(path, os.path.getsize(path), "bytes")


if __name__ == "__main__":
    sys.exit(main())
