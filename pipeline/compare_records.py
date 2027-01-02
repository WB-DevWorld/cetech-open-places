"""Compare the list with official records, and fill gaps from open map data.

Nobody is asked here: a name is 'supported' when an official record of the same district has it too. It is
never 'confirmed', because no person looked. Official lists are evidence only. None of them is copied into
the release; only the name match and a key to the record (regions/references.csv) are kept.

Writes, for each region:
  regions/<R>/research.csv    one row per draft place that an official record names
  regions/<R>/additions.csv   places that were missing, each with a position from open data:
      residential  a named residential area in OpenStreetMap (at least 5 hectares)
      ward         Kenya only: a ward of OpenStreetMap whose name an official record also has
      settlement   a settlement of Wikidata or of the OpenStreetMap export, from --positions; also an official name
                   that stands there with a position, such as a ward of Nigeria
      businesses   a name in an official record, placed at the middle of 3 or more businesses whose
                   address names it (Overture places), close together and in the same district
  <out>/gaps-<CC>.csv         official names that are still missing, for the report (not in the release)

Records file (one per country, made by hand from the official lists): region,district,near,name,ref
`district` may be empty; then `near` is a town that the place belongs to, or the name must be unique in the region.

Usage: python compare_records.py --country NG --data DATA --records records-NG.csv \
           --release releases/current --regions regions --out OUT --date 2027-01-02
"""
import argparse, collections, csv, glob, os, re, statistics

import pyarrow.parquet as pq
from rapidfuzz import fuzz
from shapely.geometry import Point
from shapely.strtree import STRtree

import build_draft as b

BY = "Source comparison (not staff-checked)"
ROAD = {"road", "rd", "street", "str", "st", "avenue", "ave", "av", "way", "close", "cl", "crescent", "cres", "cresent", "drive", "dr",
        "lane", "ln", "highway", "expressway", "express", "bypass", "junction", "roundabout", "bridge", "house", "plaza", "building",
        "mall", "hotel", "towers", "tower", "court", "school", "primary", "secondary", "hospital", "church", "mosque", "filling",
        "complex", "boulevard", "blvd", "place", "pl", "link", "ext", "bldg", "centre", "center", "arcade", "flats", "weg", "straat", "rylaan"}
COMMON = set("""village villages market markets school town towns station central centre center estate estates camp farm farms open space
primary secondary church mosque hospital road street junction area areas ward wards main new old north south east west upper lower
phase block zone unit gate hall square office police quarters layout extension garden gardens park park view hill hills valley beach
industrial township city urban rural settlement location community gari gidan sabon unguwa ungwan unguwan anguwan tudun angwan sarki masallaci
railway sokoni government local council house houses first second third stage shopping mall airport port garage motor the of and and de
mission mwisho store stores ground field playground stadium factory quarry forest river bridge dam lake island water borehole health clinic
dispensary nursery academy polytechnic university college hostel barracks prison customs immigration library court palace mandela""".split())
NOT_AREA = re.compile(r"\b(apartments?|aparments?|court|residences?|residential area|towers?|flats?|villas?|house|houses|housing unit|hostels?|dormitor\w+|"
                      r"quarters?|barracks|lodge|hotel|resort|school|college|university|campus|home|homes|homestead|complex|mansions?|suites?|staff|"
                      r"block|plot|boundary|digitized|density|headquarters?|facility|national park|authority|institute|mission|minusipal|aftree|village (\d+|in \w+)|res|plaza|palace|camp|farm|boma|unknown|unkown|unnamed|hospital|church|mosque|clinic|police|army|navy|retirement|"
                      r"mews|prison|club|council|airport|rounabout|roundabout|wfp|lng|refiner\w+|legacy|girls|boys|street|service|reserve|properties|settlements?|residencial|qtrs|low cost|market|bungalow|lofts?|condos?|guest|bnb|student|parking|construction|demolished|proposed|ward|section \w+|erf|stand|test|neighbou?rhoods|region|stadium|border post|inland port|dynasty|rights|government|compound|rentals?)\b", re.I)


NOT_NAME = re.compile(r"\b(street|road|avenue|walk|drive|university|unisa|post office|centre|hospital|prison|airport|station|river|hills?|shrine|ranch|government|farms?|mountain|halt|agricultural holdings|beach|islands?|boulevard)$", re.I)


def tidy(s):
    """A name as it is written on an address: Kliptown, not KLIPTOWN or kliptown."""
    s = " ".join(re.split(r"[,;]", s)[0].split()).strip("\\ .,-`'\"[]")
    if s.isupper() or s[:1].islower():
        s = re.sub(r"[^\W\d_]+('[^\W\d_]+)?", lambda m: m.group()[:1].upper() + m.group()[1:].lower(), s)
    return s


def words(s):
    return re.sub(r"[^a-z0-9 ]+", " ", b.norm(s)).split()


def tellable(s):
    """False for a name of common words only (Market Square, New Town), which proves nothing."""
    w = [x for x in words(s) if x not in COMMON and not x.isdigit() and not b.ROMAN.fullmatch(x) and len(x) > 1]
    return bool(w) and sum(map(len, w)) >= 4


def rkey(s):
    """Key of a record name: 'Ogbor II' and 'Gwarinpa Ward' are the places Ogbor and Gwarinpa."""
    w = words(re.sub(r"\(.*?\)|\b(ext|extension)\b.*", " ", s, flags=re.I))   # Bryanston Ext 36 is in Bryanston
    w = ["estate" if x == "est" else x for x in w]
    while len(w) > 1 and (w[-1].isdigit() or b.ROMAN.fullmatch(w[-1]) or w[-1] in ("a", "b", "c", "d", "ward", "location", "sublocation")):
        w.pop()
    return b.key(" ".join(w))


def phrases(text, longest=4):
    """Every run of words in an address that can be an area: not the name of a road or a building."""
    out = set()
    for part in re.split(r"[,;/|()\n]|\\n| - | off | opp | opposite | near | beside | by | along ", str(text).lower()):
        w = words(part)
        for i in range(len(w)):
            for j in range(i + 1, min(len(w), i + longest) + 1):
                if j < len(w) and w[j] in ROAD or j + 1 < len(w) and w[j + 1] in ROAD:
                    continue
                out.add(" ".join(w[i:j]))
    return out


def read(path):
    return list(csv.DictReader(open(path, encoding="utf-8")))


def write(path, rows, cols):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols, lineterminator="\n"); w.writeheader(); w.writerows(rows)


def pos(p):
    return float(p["lat"]), float(p["lon"])


def same_district(name, options):
    """The list's spelling of a record's district."""
    k = b.key(name)
    best = max(((100 if b.key(o) == k else fuzz.ratio(b.key(o), k)), o) for o in options) if options and k else (0, "")
    return best[1] if best[0] >= 84 else ""


def support(places, records):
    """({place_id: (reference, official spelling)}, {numbers of the records that were found}).

    A record of the same district counts, or one near the same town. Inside a district a close spelling counts
    too, if only one place has it; the official spelling then becomes an alias."""
    live = [p for p in places if p["status"] not in ("merged", "rejected") and p["lat"]]
    by, towns = collections.defaultdict(list), collections.defaultdict(list)
    for p in live:
        for n in {b.key(x) for x in [p["name"], *p["aliases"].split(" | ")] if x}:
            by[p["region"], n].append(p)
            by["", n].append(p)
            if p["kind"] == "town" or p["population"]:
                towns[n].append(p)
    inside = collections.defaultdict(list)
    for p in live:
        inside[p["region"], p["district"]].append((b.key(p["name"]), p))
    found, hit = {}, set()
    for i, r in enumerate(records):
        k = rkey(r["name"])
        if len(k) < 4 or not tellable(r["name"]):
            continue
        c = by[r["region"], k]
        if r["district"]:
            c = [p for p in c if p["district"] == r["district"]]
            if not c and len(k) >= 6:
                c = [p for n, p in inside[r["region"], r["district"]] if fuzz.ratio(n, k) >= 90 and b.quals(p["name"]) == b.quals(r["name"])]
                if len(c) == 1:
                    found.setdefault(c[0]["place_id"], (r["ref"], tidy(r["name"])))
                    hit.add(i)
                continue
        elif r["near"]:
            t = towns[b.key(r["near"])] or by["", b.key(r["near"])]
            c = [p for p in c if any(b.km(pos(p), pos(q)) <= 40 for q in t)]
            if len(c) > 3:
                c = []
        elif len({p["place_id"] for p in c}) != 1:
            hit.add(i) if c else None
            continue
        if c:
            hit.add(i)
        for p in c:
            found.setdefault(p["place_id"], (r["ref"], ""))
    return found, hit


def in_texts(places, texts):
    """Places whose whole name stands in a polling station's or polling unit's description in the same district.
    texts: {(region, district): {phrase: ref}}"""
    out = {}
    for p in places:
        t = texts.get((p["region"], p["district"]))
        if t and len(b.norm(p["name"])) >= 5 and tellable(p["name"]):
            ref = t.get(" ".join(words(p["name"])))
            if ref:
                out[p["place_id"]] = ref
    return out


class Near:
    """Is there already a place of (nearly) this name close by?"""
    def __init__(self, places):
        self.grid = collections.defaultdict(list)
        for p in places:
            if p["lat"]:
                ks = {b.key(x) for x in [p["name"], *p["aliases"].split(" | ")] if x}
                la, lo = pos(p)
                self.grid[int(la * 10), int(lo * 10)].append((la, lo, ks))

    def add(self, name, la, lo):
        self.grid[int(la * 10), int(lo * 10)].append((la, lo, {b.key(name)}))

    def has(self, name, la, lo, exact=10, fuzzy=3):
        k = b.key(name)
        bare = b.key(" ".join(w for w in words(name) if w not in b.QUALIFIERS)) or k
        for x in range(int(la * 10) - 1, int(la * 10) + 2):
            for y in range(int(lo * 10) - 1, int(lo * 10) + 2):
                for a, o, ks in self.grid[x, y]:
                    d = b.km((la, lo), (a, o))
                    if d <= exact and (k in ks or bare in ks) or d <= fuzzy and any(fuzz.ratio(k, q) >= 85 for q in ks):
                        return True
        return False


def main():
    ap = argparse.ArgumentParser()
    for x in ("--country", "--data", "--records", "--release", "--regions", "--out", "--date"):
        ap.add_argument(x, required=x != "--records")
    ap.add_argument("--texts", help="region,district,text,ref: polling units or stations, where the name stands inside a text")
    ap.add_argument("--positions", help="name,lat,lon,kind,source,licence,always: open data with positions; always=0 is used only for an official name")
    a = ap.parse_args()
    cc = b.CC = a.country
    places = [p for f in sorted(glob.glob(os.path.join(a.release, f"{cc}-*", "places.csv"))) for p in read(f)]
    written = {(r["region"], b.key(x)): r["name"] for r in b.district_names().values() for x in r["also"].split("|") if x}
    renamed = {k: r["name"] for k, r in b.district_names().items()}
    for p in places:   # a release from before the name was corrected
        p["district"] = renamed.get((p["region"], p["district"]), p["district"])
    by_region = collections.defaultdict(set)
    for p in places:
        by_region[p["region"]].add(p["district"])
    memo = {}

    def dist(region, name):
        if (region, name) not in memo:
            memo[region, name] = written.get((region, b.key(name))) or same_district(name, sorted(by_region[region] - {""}))
        return memo[region, name]

    records = read(a.records) if a.records else []
    for r in records:
        if r["district"]:
            r["asked"], r["district"] = r["district"], dist(r["region"], r["district"])
    # a Kenyan constituency that is not a sub-county: the name must then be unique in the county
    records = [r for r in records if r["district"] or not r.get("asked") or cc == "KE"]
    found, hit = support(places, records)
    if a.texts:
        texts = collections.defaultdict(dict)
        for t in read(a.texts):
            d = dist(t["region"], t["district"])
            if d:
                for ph in phrases(t["text"]) | {" ".join(words(t["text"]))}:
                    texts[t["region"], d].setdefault(ph, t["ref"])
        for pid, ref in in_texts(places, texts).items():
            found.setdefault(pid, (ref, ""))
    # ---- support
    rows = collections.defaultdict(list)
    for p in places:
        if p["status"] == "draft" and p["place_id"] in found and not p["left_sources"]:
            rows[p["region"]].append({**dict.fromkeys(FIELDS, ""), "place_id": p["place_id"], "assessment": "Document-supported name",
                                      "proposed_district": p["district"], "pin_action": "No map alert", "evidence": found[p["place_id"]][0], "search_variants": found[p["place_id"]][1],
                                      "question": "Same name in an official record of the same area. The position was not checked."})
    if cc != "GH":   # Ghana's research was made by hand
        for reg in by_region:
            path = os.path.join(a.regions, reg, "research.csv")
            old = {r["place_id"]: r for r in read(path)} if os.path.exists(path) else {}   # an answer that was found stays
            if rows[reg]:
                write(path, sorted({**{r["place_id"]: r for r in rows[reg]}, **old}.values(), key=lambda r: r["place_id"]), FIELDS)
    # ---- gaps
    shapes = b.load_region_shapes(a.data)
    codes, geoms = [], []
    for reg in shapes:
        for d in b.load_districts(a.data, reg)[0]:
            codes.append((reg, d["name"])); geoms.append(d["geom"])
    tree = STRtree(geoms)

    def where(la, lo):
        pt = Point(lo, la)
        for i in tree.query(pt):
            if geoms[i].contains(pt):
                return codes[i]
        return None

    near, new = Near(places), collections.defaultdict(list)
    used = {(b.norm(p["name"]), p["region"], p["district"]) for p in places if p["sources"] == "cetech"}
    official = {(r["region"], rkey(r["name"])): r["ref"] for r in records}

    def add(kind, name, la, lo, w, source, licence, ref, note):
        t = (b.norm(name), *w)
        if t in used:
            return False
        used.add(t); near.add(name, la, lo)
        new[w[0]].append({"name": name, "district": w[1], "lat": round(la, 6), "lon": round(lo, 6), "staff_notes": note, "reviewed_by": BY,
                          "reviewed_at": a.date, "kind": kind, "aliases": "", "coord_source": source, "coord_licence": licence, "parent_id": "",
                          "status": "supported" if ref and not ref.startswith("Matlao") else "draft", "pin_action": "Check pin", "evidence": ref or ""})
        return True

    n = collections.Counter()
    osm = "ODbL-1.0 (OpenStreetMap via Overture)"
    areas = []
    for r in pq.read_table(os.path.join(a.data, "ov_land_use.parquet")).to_pylist():
        name = tidy(r["names"]["primary"] or "")
        if r["class"] != "residential" or re.search(r"[#?_*]", name) or not b.latin(name) or len(name) < 4 or len(name) > 45 or NOT_AREA.search(name) or re.search(r"[^\W\d]\d|\d[^\W\d]", name) or not tellable(name):
            continue
        g = b.geom(r["geometry"])
        if g.area * 111 * 111 >= 0.05:
            areas.append((-g.area, name, g.representative_point()))
    for _, name, pt in sorted(areas, key=lambda x: x[:2]):
        w = where(pt.y, pt.x)
        if w and not near.has(name, pt.y, pt.x):
            n["residential"] += add("neighbourhood", name, pt.y, pt.x, w, "osm", osm, official.get((w[0], rkey(name))),
                                    "Named residential area on OpenStreetMap")
    if cc == "KE":
        for r in pq.read_table(os.path.join(a.data, "ov_ke_division.parquet")).to_pylist():
            name = (r["names"] or {}).get("primary") or ""
            if r["subtype"] != "locality" or r["class"] or "/" in name:
                continue
            name = re.sub(r"\s+(sub[- ]?location|location|ward)$", "", name, flags=re.I).strip()
            pt = b.geom(r["geometry"]).representative_point()
            w = where(pt.y, pt.x)
            if w and tellable(name) and official.get((w[0], rkey(name))) and not near.has(name, pt.y, pt.x):
                n["ward"] += add("suburb", name, pt.y, pt.x, w, "osm", osm, official[w[0], rkey(name)], "Ward of this name on OpenStreetMap; the position is the middle of the ward")
    towns = collections.defaultdict(list)
    for p in places:
        if p["lat"] and (p["kind"] == "town" or p["population"]):
            towns[b.key(p["name"])].append(pos(p))
    known = collections.defaultdict(list)   # a position that is far off gives a known place a second time
    for p in places:
        for x in [p["name"], *p["aliases"].split(" | ")]:
            if x and p["lat"]:
                known[b.key(x)].append((p["region"], pos(p)))
    by_key = collections.defaultdict(list)
    for r in records:
        by_key[rkey(r["name"])].append(r)
    for r in sorted(read(a.positions), key=lambda r: (r["always"] != "1", r["source"] != "osm", r["name"])) if a.positions else []:
        la, lo = float(r["lat"]), float(r["lon"])
        name = re.sub(r"\s+(ward|([a-d]|[ivx]+|\d+))$", "", tidy(r["name"]), flags=re.I)
        w = where(la, lo) if b.latin(name) and 3 < len(name) <= 45 and tellable(name) and not re.search(r"[#?_*/\d]", name) else None
        if not w or NOT_AREA.search(name) or NOT_NAME.search(name) or near.has(name, la, lo):
            continue
        k = b.key(name)
        far = known[k] + known[b.key(re.sub(r"\b(town|village|community|old)\b", "", name, flags=re.I))]
        if any(b.km((la, lo), q) <= 40 for _, q in far):
            continue
        ref = next((q["ref"] for q in by_key[rkey(name)] if q["region"] in ("", w[0]) and q["district"] in ("", w[1])
                    and (not q["near"] or any(b.km((la, lo), t) <= 40 for t in towns[b.key(q["near"])]))), None)
        if ref or r["always"] == "1" and not any(reg == w[0] for reg, _ in far):
            n["settlement, official" if ref else "settlement"] += add(r["kind"], name, la, lo, w, r["source"], r["licence"], ref, "Settlement in open data")
    # businesses whose address names a missing area
    missing = collections.defaultdict(dict)
    for i, r in enumerate(records):
        if i not in hit and tellable(r["name"]) and not NOT_NAME.search(r["name"]) and len(rkey(r["name"])) >= 5:
            missing[" ".join(words(re.sub(r"\(.*?\)|\b(ext|extension)\b.*", " ", r["name"], flags=re.I)))][r["region"], r["district"], r["near"]] = r
    points = collections.defaultdict(list)
    for r in pq.read_table(os.path.join(a.data, "ov_place.parquet"), columns=["names", "addresses", "bbox"]).to_pylist():
        for ad in r["addresses"] or []:
            for ph in phrases(ad.get("freeform") or "") | phrases(ad.get("locality") or ""):
                if ph in missing:
                    points[ph].append((r["bbox"]["ymin"], r["bbox"]["xmin"], (r["names"] or {}).get("primary")))
    filled = set()
    for ph, wants in sorted(missing.items()):
        for (reg, d, nr), r in wants.items():
            pts = {}
            for la, lo, who in points.get(ph, ()):
                if nr and not any(b.km((la, lo), t) <= 40 for t in towns[b.key(nr)]):
                    continue
                w = where(la, lo)
                if w and (not reg or w[0] == reg) and (not d or w[1] == d):
                    pts[who] = (la, lo)
            if len(pts) < 3:
                continue
            mid = tuple(statistics.median(x) for x in zip(*pts.values()))
            dists = sorted(b.km(mid, q) for q in pts.values())
            if dists[len(dists) * 2 // 3] > 1.5:   # two of three must lie within 1.5 km of the middle
                continue
            w = where(*mid)
            if w and not near.has(r["name"], *mid, exact=15):
                name = re.sub(r"\bEst$", "Estate", tidy(re.sub(r"\(.*?\)|\b(ext|extension)\b.*|/", " ", r["name"], flags=re.I)).replace("'S", "'s"))
                if add("neighbourhood", name, *mid, w, "overture places", "CDLA-Permissive-2.0 (Overture places)", r["ref"],
                       f"Position: the middle of {len(pts)} businesses whose address names it"):
                    n["businesses"] += 1; filled.add(id(r))
    for reg, extra in new.items():
        path = os.path.join(a.regions, reg, "additions.csv")
        old = [x for x in (read(path) if os.path.exists(path) else []) if x["name"]]
        write(path, old + sorted(extra, key=lambda x: (x["district"], x["name"])), ADD)
    left = [{**{k: r[k] for k in ("region", "district", "near", "name", "ref")}} for i, r in enumerate(records) if i not in hit and id(r) not in filled]
    write(os.path.join(a.out, f"gaps-{cc}.csv"), left, ["region", "district", "near", "name", "ref"])
    print(cc, "places", len(places), "supported", sum(map(len, rows.values())), "added", dict(n), "records", len(records), "found", len(hit), "still missing", len(left))


FIELDS = ["place_id", "assessment", "proposed_name", "proposed_district", "region_name", "pin_action",
          "relationship", "linked_id", "search_variants", "evidence", "research_decision", "question"]
ADD = ["name", "district", "lat", "lon", "staff_notes", "reviewed_by", "reviewed_at", "kind", "aliases", "coord_source", "coord_licence",
       "parent_id", "status", "pin_action", "evidence"]

if __name__ == "__main__":
    main()
