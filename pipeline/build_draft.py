"""Build a merged draft list of places for one Ghana region from open sources.

Sources (raw files are downloaded separately, see README):
  - Overture Maps divisions (OpenStreetMap-derived, ODbL-1.0): places + district polygons
  - GeoNames GH dump (CC-BY 4.0): populated places and sections (PPL*, PPLX)
  - dr5hn countries-states-cities (ODbL-1.0): cities

Google, classifieds sites and other proprietary lists are never read here. The reference
checklist is a plain list of names that staff verify; it is never a data source.

Usage:
  python build_draft.py --data DIR --region GH-AA --out DIR
"""
import argparse, csv, gzip, json, math, re, unicodedata, collections, os
import pyarrow.parquet as pq
from shapely import wkb
from shapely.geometry import Point
from shapely.strtree import STRtree
from rapidfuzz import fuzz

GEONAMES_ADMIN1 = {"GH-AA": "01"}
DR5HN_STATE = {"GH-AA": "AA"}

# Same-place rules
EXACT_KM = 2.5      # same normalised name within this distance -> same place
FUZZY_KM = 1.5      # similar name (>= FUZZY_SCORE) within this distance -> same place, flagged
FUZZY_SCORE = 88
DUP_WARN_KM = 6.0   # same name further apart than EXACT_KM but within this -> "possible duplicate"

SRC_LICENCE = {"osm": "ODbL-1.0 (OpenStreetMap via Overture)", "esri": "CC-BY-4.0 (Esri Community Maps via Overture)",
               "geonames": "CC-BY-4.0 (GeoNames)", "dr5hn": "ODbL-1.0 (dr5hn)"}
SRC_RANK = {"osm": 0, "esri": 1, "geonames": 2, "dr5hn": 3}

KIND_MAP = {
    # Overture subtype/class or OSM place -> our kind
    "city": "town", "town": "town", "locality": "town",
    "suburb": "suburb", "macrohood": "suburb", "quarter": "suburb", "PPLX": "suburb",
    "neighbourhood": "neighbourhood", "neighborhood": "neighbourhood", "microhood": "neighbourhood",
    "village": "village", "hamlet": "hamlet", "isolated_dwelling": "hamlet",
    "PPL": "town", "PPLA": "town", "PPLA2": "town", "PPLA3": "town", "PPLC": "town", "PPLL": "village", "PPLF": "village",
}
KIND_RANK = {"town": 0, "suburb": 1, "neighbourhood": 2, "village": 3, "hamlet": 4}


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ")
    s = re.sub(r"['’`]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


GENERIC = re.compile(r"\b(residential area|area|estates?|township|community)\b")
QUALIFIERS = {"north", "south", "east", "west", "new", "old", "central", "upper", "lower", "little", "big"}


def quals(s):
    return frozenset(set(norm(s).split()) & QUALIFIERS)


def key(s):
    """Loose key: drops spaces and generic words so 'Ashaley Botwe'/'Ashalebotwe' and
    'Avenor Area'/'Avenor' meet. Qualifiers (North, East, Old, New...) are kept."""
    n = norm(s)
    k = GENERIC.sub("", n).strip()
    return (k or n).replace(" ", "")


def km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def latin(s):
    return s and all(ord(c) < 0x250 for c in s)


# ---------------------------------------------------------------- loaders

def load_districts(data, region):
    rows = pq.read_table(os.path.join(data, "ov_gh_division_area.parquet")).to_pylist()
    divs = {r["id"]: r for r in pq.read_table(os.path.join(data, "ov_gh_division.parquet")).to_pylist()}
    out = []
    for r in rows:
        if r["subtype"] == "county" and r["region"] == region and r["class"] == "land":
            g = wkb.loads(r["geometry"]) if isinstance(r["geometry"], (bytes, bytearray)) else r["geometry"]
            d = divs.get(r["division_id"], {})
            out.append({"overture_id": r["division_id"], "name": r["names"]["primary"], "geom": g,
                        "wikidata": d.get("wikidata"),
                        "osm_id": ";".join(s["record_id"] for s in (d.get("sources") or []) if s["dataset"] == "OpenStreetMap")})
        if r["subtype"] == "region" and r["region"] == region and r["class"] == "land":
            region_geom = wkb.loads(r["geometry"]) if isinstance(r["geometry"], (bytes, bytearray)) else r["geometry"]
    return out, region_geom


def load_overture(data, region):
    out = []
    for r in pq.read_table(os.path.join(data, "ov_gh_division.parquet")).to_pylist():
        if r["region"] != region or r["subtype"] not in ("locality", "macrohood", "neighborhood", "microhood"):
            continue
        g = wkb.loads(r["geometry"]) if isinstance(r["geometry"], (bytes, bytearray)) else r["geometry"]
        p = g.representative_point()
        srcs = r["sources"] or []
        provider = "esri" if any(s["dataset"].startswith("Esri") for s in srcs) and not any(s["dataset"] == "OpenStreetMap" for s in srcs) else "osm"
        osm_ids = [s["record_id"] for s in srcs if s["dataset"] == "OpenStreetMap"]
        names = r["names"] or {}
        alts = set()
        for lang, v in (names.get("common") or []):
            if lang in ("en", "ak", "tw", "ee", "gaa", "ha") and latin(v):
                alts.add(v)
        for rule in (names.get("rules") or []):
            if latin(rule.get("value")) and rule.get("language") in (None, "en", "ak", "tw", "ee", "gaa"):
                alts.add(rule["value"])
        local = dict(r["local_type"] or []).get("en")
        kind = KIND_MAP.get(r["class"] or "") or KIND_MAP.get(local or "") or KIND_MAP.get(r["subtype"], "suburb")
        out.append({"src": provider, "src_id": r["id"], "osm_id": ";".join(osm_ids), "name": names.get("primary"),
                    "alts": alts, "kind": kind, "lat": p.y, "lon": p.x, "wikidata": r.get("wikidata"),
                    "population": r.get("population")})
    return out


def load_geonames(data, region, region_geom):
    out = []
    buf = region_geom.buffer(0.01)
    with open(os.path.join(data, "geonames", "GH.txt"), encoding="utf-8") as f:
        for line in f:
            c = line.rstrip("\n").split("\t")
            if c[6] != "P":
                continue
            lat, lon = float(c[4]), float(c[5])
            # the region polygon decides, not GeoNames' admin code, which is dated for some places
            if not buf.contains(Point(lon, lat)):
                continue
            alts = {a for a in c[3].split(",") if a and latin(a) and not a.startswith("http")}
            out.append({"src": "geonames", "src_id": c[0], "name": c[1], "alts": alts | {c[2]},
                        "kind": KIND_MAP.get(c[7], "town"), "lat": lat, "lon": lon,
                        "population": int(c[14]) if c[14] and c[14] != "0" else None})
    return out


def load_dr5hn(data, region):
    out = []
    for c in json.load(open(os.path.join(data, "dr5hn", "gh_cities.json"), encoding="utf-8")):
        if c["state_code"] != DR5HN_STATE[region]:
            continue
        out.append({"src": "dr5hn", "src_id": str(c["id"]), "name": c["name"], "alts": {c.get("native") or c["name"]},
                    "kind": "town", "lat": float(c["latitude"]), "lon": float(c["longitude"]), "wikidata": c.get("wikiDataId")})
    return out


# ---------------------------------------------------------------- merge

def all_names(rec):
    return {rec["name"]} | {a for a in rec["alts"] if a}


def merge(records):
    clusters = []
    flags = []
    records.sort(key=lambda r: (SRC_RANK[r["src"]], KIND_RANK.get(r["kind"], 9), r["name"] or ""))
    for r in records:
        if not r["name"]:
            continue
        rkeys = {key(n) for n in all_names(r)}
        best, how = None, None
        for c in clusters:
            d = km((r["lat"], r["lon"]), (c["lat"], c["lon"]))
            if d <= EXACT_KM and rkeys & c["keys"]:
                if best is None or d < best[1]:
                    best, how = (c, d), "exact"
        if best is None:
            for c in clusters:
                d = km((r["lat"], r["lon"]), (c["lat"], c["lon"]))
                if d <= FUZZY_KM:
                    rq = {quals(n) for n in all_names(r)}
                    cq = {quals(x["name"]) for x in c["members"]}
                    if not (rq & cq):
                        continue
                    s = max(fuzz.ratio(a, b) for a in rkeys for b in c["keys"])
                    if s >= FUZZY_SCORE and (best is None or s > best[2]):
                        best, how = (c, d, s), "fuzzy"
        if best:
            c = best[0]
            c["members"].append(r)
            c["keys"] |= rkeys
            if how == "fuzzy":
                c["notes"].append(f"merged by similar spelling: '{r['name']}' ({r['src']}) {best[1]:.1f} km away")
        else:
            clusters.append({"members": [r], "keys": set(rkeys), "lat": r["lat"], "lon": r["lon"], "notes": []})
    # possible duplicates: same key, not merged, within DUP_WARN_KM
    for i, a in enumerate(clusters):
        for b in clusters[i + 1:]:
            if a["keys"] & b["keys"]:
                d = km((a["lat"], a["lon"]), (b["lat"], b["lon"]))
                if d <= DUP_WARN_KM:
                    flags.append((a, b, d))
    return clusters, flags


def finish(c, districts, tree):
    m = c["members"]
    names = collections.Counter(x["name"] for x in m)
    srcs_by_name = collections.defaultdict(set)
    for x in m:
        srcs_by_name[x["name"]].add(x["src"])
    # display name: the best-ranked source's spelling (OpenStreetMap first: local mappers).
    # Source counts are not used, because dr5hn copies many GeoNames spellings.
    name = sorted(names, key=lambda n: (min(SRC_RANK[x["src"]] for x in m if x["name"] == n), -names[n], n))[0]
    aliases = sorted({n for x in m for n in all_names(x)} - {name}, key=str.lower)
    aliases = [a for a in aliases if norm(a) != norm(name)]
    coord = sorted(m, key=lambda x: SRC_RANK[x["src"]])[0]
    kind = sorted((x["kind"] for x in m), key=lambda k: KIND_RANK.get(k, 9))[0]
    pt = Point(coord["lon"], coord["lat"])
    district = ""
    district_how = "inside"
    for idx in tree.query(pt):
        if districts[idx]["geom"].contains(pt):
            district = districts[idx]["name"]
            break
    if not district:
        idx = tree.nearest(pt)
        d_km = districts[idx]["geom"].distance(pt) * 111
        if d_km <= 3:
            district, district_how = districts[idx]["name"], f"nearest ({d_km:.1f} km outside boundary)"
        else:
            district_how = "outside all district boundaries"
    ids = {s: ";".join(sorted(x["src_id"] for x in m if x["src"] == s)) for s in SRC_RANK}
    osm = ";".join(sorted({x.get("osm_id") for x in m if x.get("osm_id")}))
    wd = ";".join(sorted({x.get("wikidata") for x in m if x.get("wikidata")}))
    pop = max((x.get("population") or 0 for x in m), default=0) or ""
    return {"name": name, "aliases": " | ".join(aliases), "kind": kind, "district": district, "district_check": "" if district_how == "inside" else district_how,
            "lat": round(coord["lat"], 6), "lon": round(coord["lon"], 6), "coord_source": coord["src"],
            "sources": ",".join(sorted({x["src"] for x in m}, key=SRC_RANK.get)), "source_count": len({x["src"] for x in m}),
            "overture_id": ";".join(sorted(x["src_id"] for x in m if x["src"] in ("osm", "esri"))),
            "osm_id": osm, "geonames_id": ids["geonames"], "dr5hn_id": ids["dr5hn"], "wikidata": wd,
            "population": pop, "licences": "; ".join(SRC_LICENCE[s] for s in sorted({x["src"] for x in m}, key=SRC_RANK.get)),
            "merge_notes": " / ".join(c["notes"]), "_keys": c["keys"]}


DISTRICT_WORDS = re.compile(r"\b(municipal|metropolitan|district|assembly)\b")


def district_match(n, districts):
    """Match a district name, including old districts that were later split
    (e.g. Ledzokuku-Krowor -> Ledzokuku + Krowor)."""
    base = lambda x: norm(DISTRICT_WORDS.sub("", x.lower()))
    b = base(n)
    hits = [d["name"] for d in districts if fuzz.ratio(b, base(d["name"])) >= 90]
    if hits:
        return "; ".join(hits)
    parts = [base(x) for x in re.split(r"[-/]", n) if base(x)]
    if len(parts) > 1:
        found = [d["name"] for prt in parts for d in districts if fuzz.ratio(prt, base(d["name"])) >= 90]
        if len(found) == len(parts):
            return "old district, now split: " + "; ".join(found)
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--region", default="GH-AA")
    ap.add_argument("--checklist")
    ap.add_argument("--registry", help="existing id registry CSV (keeps IDs stable between runs)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    districts, region_geom = load_districts(a.data, a.region)
    tree = STRtree([d["geom"] for d in districts])
    recs = load_overture(a.data, a.region) + load_geonames(a.data, a.region, region_geom) + load_dr5hn(a.data, a.region)
    raw_counts = collections.Counter(r["src"] for r in recs)
    clusters, flags = merge(recs)
    places = [finish(c, districts, tree) for c in clusters]
    for p, c in zip(places, clusters):
        c["place"] = p

    # stable IDs: reuse an ID when any source ID was seen before; new places get the next number
    reg = {}
    if a.registry and os.path.exists(a.registry):
        for row in csv.DictReader(open(a.registry, encoding="utf-8")):
            reg[(row["source"], row["source_id"])] = row["place_id"]
    used = set(reg.values())
    nxt = max([int(v.rsplit("-", 1)[1]) for v in used] + [0]) + 1
    places.sort(key=lambda p: (p["district"] or "~", norm(p["name"])))
    prefix = a.region + "-"
    for p in places:
        pid = None
        for col, src in (("overture_id", "overture"), ("geonames_id", "geonames"), ("dr5hn_id", "dr5hn")):
            for sid in filter(None, p[col].split(";")):
                pid = pid or reg.get((src, sid))
        if not pid:
            pid = f"{prefix}{nxt:05d}"; nxt += 1
        p["place_id"] = pid
        for col, src in (("overture_id", "overture"), ("geonames_id", "geonames"), ("dr5hn_id", "dr5hn")):
            for sid in filter(None, p[col].split(";")):
                reg[(src, sid)] = pid

    # checklist: names staff want confirmed; matched only by name inside the region
    checklist = []
    if a.checklist:
        dnames = {key(d["name"]): d["name"] for d in districts}
        for line in open(a.checklist, encoding="utf-8"):
            n = line.strip()
            if not n:
                continue
            k = key(n)
            k2 = key(re.sub(r"\b(municipal|metropolitan|district)\b", "", n, flags=re.I))
            hits = [p for p in places if k in p["_keys"]]
            how = "same name"
            if not hits:
                scored = [(max(fuzz.ratio(k, x) for x in p["_keys"]), p) for p in places
                          if quals(n) in {quals(m) for m in [p["name"]] + p["aliases"].split(" | ")}]
                scored = [sp for sp in scored if sp[0] >= 85]
                scored.sort(key=lambda sp: -sp[0])
                hits = [sp[1] for sp in scored[:3]]
                how = "similar spelling" if hits else ""
            dist_hit = district_match(n, districts)
            for p in hits:
                p.setdefault("_on_checklist", []).append(n)
            checklist.append({"checklist_name": n, "match": how or ("district name" if dist_hit else "not found in open sources"),
                              "place_ids": "; ".join(p["place_id"] for p in hits),
                              "matched_names": "; ".join(p["name"] for p in hits),
                              "district_match": dist_hit})

    os.makedirs(a.out, exist_ok=True)
    cols = ["place_id", "name", "aliases", "kind", "district", "district_check", "region", "lat", "lon", "coord_source", "sources",
            "source_count", "on_checklist", "merge_notes", "overture_id", "osm_id", "geonames_id", "dr5hn_id",
            "wikidata", "population", "licences", "status", "staff_decision", "staff_name_fix", "staff_notes"]
    for p in places:
        p["region"] = a.region
        p["on_checklist"] = "; ".join(p.pop("_on_checklist", []))
        p["status"] = "draft"
        p["staff_decision"] = p["staff_name_fix"] = p["staff_notes"] = ""
    with open(os.path.join(a.out, "places.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(places)
    with open(os.path.join(a.out, "id_registry.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["source", "source_id", "place_id"])
        for (s, sid), pid in sorted(reg.items(), key=lambda kv: (kv[1], kv[0])):
            w.writerow([s, sid, pid])
    with open(os.path.join(a.out, "districts.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["name", "region", "overture_id", "osm_id", "wikidata", "place_count"])
        cnt = collections.Counter(p["district"] for p in places)
        for d in sorted(districts, key=lambda d: d["name"]):
            w.writerow([d["name"], a.region, d["overture_id"], d["osm_id"], d["wikidata"] or "", cnt[d["name"]]])
    with open(os.path.join(a.out, "possible_duplicates.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["place_id_a", "name_a", "district_a", "place_id_b", "name_b", "district_b", "km_apart"])
        for x, y, d in flags:
            w.writerow([x["place"]["place_id"], x["place"]["name"], x["place"]["district"], y["place"]["place_id"], y["place"]["name"], y["place"]["district"], round(d, 2)])
    if checklist:
        with open(os.path.join(a.out, "checklist_check.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, list(checklist[0])); w.writeheader(); w.writerows(checklist)
    stats = {"region": a.region, "raw_records": dict(raw_counts), "places": len(places),
             "by_kind": dict(collections.Counter(p["kind"] for p in places)),
             "by_source_count": dict(collections.Counter(p["source_count"] for p in places)),
             "possible_duplicates": len(flags), "fuzzy_merges": sum(1 for p in places if p["merge_notes"]),
             "no_district": sum(1 for p in places if not p["district"]),
             "checklist": dict(collections.Counter(c["match"] for c in checklist))}
    json.dump(stats, open(os.path.join(a.out, "stats.json"), "w"), indent=2)
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
