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
import argparse, csv, glob, gzip, json, math, re, unicodedata, collections, os
import pyarrow.parquet as pq
from shapely import wkb
from shapely.geometry import Point
from shapely.strtree import STRtree
from rapidfuzz import fuzz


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
LANGS = ("en", "ak", "tw", "ee", "gaa", "ha")
LOCAL_LANGS = {"KE": ("sw",), "ZA": ("af", "zu", "xh", "st", "nso", "tn", "ts", "ve", "ss", "nr")}
# Here a "locality" without a class is a ward, location or sublocation: a boundary, not a place people name.
BOUNDARY_ONLY = {"KE", "ZA"}
WARD = re.compile(r"\bward( \d+)?$", re.I)   # electoral wards, such as "Johannesburg Ward 115"
COUNT_NUMBERS = {"KE", "ZA"}
KIND_RANK = {"town": 0, "suburb": 1, "neighbourhood": 2, "village": 3, "hamlet": 4}


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ")
    s = re.sub(r"['’`]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


GENERIC = re.compile(r"\b(residential area|area|estates?|township|community)\b")
QUALIFIERS = {"north", "south", "east", "west", "new", "old", "central", "upper", "lower", "little", "big"}


ROMAN = re.compile(r"[ivx]+")


def quals(s):
    """What must agree before two similar names are one place: North, Old... In countries added since 2027 also
    numbers and single letters, because Extension 1 and Extension 2 are not the same. The older countries keep
    their first rule: a new one would give an ID that is in use to the neighbour."""
    w = norm(s).split()
    return frozenset(x for x in w if x in QUALIFIERS or CC in COUNT_NUMBERS
                     and (len(x) == 1 or ROMAN.fullmatch(x) or any(ch.isdigit() for ch in x)))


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

def geom(g):
    return wkb.loads(g) if isinstance(g, (bytes, bytearray)) else g


def load_region_shapes(data):
    """Land polygons of every region, keyed by ISO 3166-2 code."""
    rows = pq.read_table(os.path.join(data, f"ov_{CC.lower()}_division_area.parquet")).to_pylist()
    return {r["region"]: geom(r["geometry"]) for r in rows if r["subtype"] == "region" and r["class"] == "land" and r["region"]}


def region_of(lon, lat, shapes, max_km=1.0):
    """The region a point lies in; a point just off the coast or a border goes to the nearest region."""
    pt = Point(lon, lat)
    for code, g in shapes.items():
        if g.contains(pt):
            return code
    code, d = min(((c, g.distance(pt)) for c, g in shapes.items()), key=lambda x: x[1])
    return code if d * 111 <= max_km else None


def district_names(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "regions", "district_names.csv")):
    """{(region, name on the map): row} for districts whose name on the map is wrong, or is written otherwise in official lists."""
    return {(r["region"], r["source_name"]): r for r in csv.DictReader(open(path, encoding="utf-8"))}


def load_districts(data, region):
    fix = district_names()
    rows = pq.read_table(os.path.join(data, f"ov_{CC.lower()}_division_area.parquet")).to_pylist()
    divs = {r["id"]: r for r in pq.read_table(os.path.join(data, f"ov_{CC.lower()}_division.parquet")).to_pylist()}
    out = []
    for r in rows:
        if r["subtype"] == "county" and r["region"] == region and r["class"] == "land":
            g = wkb.loads(r["geometry"]) if isinstance(r["geometry"], (bytes, bytearray)) else r["geometry"]
            d = divs.get(r["division_id"], {})
            out.append({"overture_id": r["division_id"], "name": fix.get((region, r["names"]["primary"]), {}).get("name") or r["names"]["primary"], "geom": g,
                        "wikidata": d.get("wikidata"),
                        "osm_id": ";".join(s["record_id"] for s in (d.get("sources") or []) if s["dataset"] == "OpenStreetMap")})
        if r["subtype"] == "region" and r["region"] == region and r["class"] == "land":
            region_geom = wkb.loads(r["geometry"]) if isinstance(r["geometry"], (bytes, bytearray)) else r["geometry"]
    return out, region_geom


def load_overture(data, region):
    out = []
    for r in pq.read_table(os.path.join(data, f"ov_{CC.lower()}_division.parquet")).to_pylist():
        if FORCED.get(("overture", r["id"]), r["region"]) != region or r["subtype"] not in ("locality", "macrohood", "neighborhood", "microhood"):
            continue
        if CC in BOUNDARY_ONLY and ((r["subtype"] == "locality" and not r["class"])
                                    or WARD.search((r["names"] or {}).get("primary") or "")):
            continue
        g = wkb.loads(r["geometry"]) if isinstance(r["geometry"], (bytes, bytearray)) else r["geometry"]
        p = g.representative_point()
        srcs = r["sources"] or []
        provider = "esri" if any(s["dataset"].startswith("Esri") for s in srcs) and not any(s["dataset"] == "OpenStreetMap" for s in srcs) else "osm"
        osm_ids = sorted({s["record_id"] for s in srcs if s["dataset"] == "OpenStreetMap"})
        names = r["names"] or {}
        alts = set()
        langs = LANGS + LOCAL_LANGS.get(CC, ())
        for lang, v in (names.get("common") or []):
            if lang in langs and latin(v):
                alts.add(v)
        for rule in (names.get("rules") or []):
            if latin(rule.get("value")) and rule.get("language") in (None, *langs):
                alts.add(rule["value"])
        local = dict(r["local_type"] or []).get("en")
        kind = KIND_MAP.get(r["class"] or "") or KIND_MAP.get(local or "") or KIND_MAP.get(r["subtype"], "suburb")
        out.append({"src": provider, "src_id": r["id"], "osm_id": ";".join(osm_ids), "name": names.get("primary"),
                    "alts": alts, "kind": kind, "lat": p.y, "lon": p.x, "wikidata": r.get("wikidata"),
                    "population": r.get("population")})
    return out


def load_geonames(data, region, shapes):
    out = []
    with open(os.path.join(data, "geonames", f"{CC}.txt"), encoding="utf-8") as f:
        for line in f:
            c = line.rstrip("\n").split("\t")
            if c[6] != "P":
                continue
            lat, lon = float(c[4]), float(c[5])
            # the region polygon decides, not GeoNames' admin code, which still uses the old 10 regions for some places
            if (FORCED.get(("geonames", c[0])) or region_of(lon, lat, shapes)) != region:
                continue
            alts = {a for a in c[3].split(",") if a and latin(a) and not a.startswith("http")}
            out.append({"src": "geonames", "src_id": c[0], "name": c[1], "alts": alts | {c[2]},
                        "kind": KIND_MAP.get(c[7], "town"), "lat": lat, "lon": lon,
                        "population": int(c[14]) if c[14] and c[14] != "0" else None})
    return out


def load_dr5hn(data, region):
    out = []
    for c in json.load(open(os.path.join(data, "dr5hn", f"{CC.lower()}_cities.json"), encoding="utf-8")):
        if FORCED.get(("dr5hn", str(c["id"])), f"{CC}-" + (c["state_code"] or "")) != region:
            continue
        out.append({"src": "dr5hn", "src_id": str(c["id"]), "name": c["name"].split(",")[0].strip(),   # "Ojo, Lagos" is Ojo
                    "alts": {c.get("native") or c["name"]},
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
    aliases = sorted({n for x in m for n in all_names(x)} - {name}, key=lambda x: (x.lower(), x))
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
    if not district and not districts:
        district_how = "no district boundaries in open data for this region"
    elif not district:
        idx = tree.nearest(pt)
        d_km = districts[idx]["geom"].distance(pt) * 111
        if d_km <= 3:
            district, district_how = districts[idx]["name"], f"nearest ({d_km:.1f} km outside boundary)"
        else:
            district_how = "outside all district boundaries"
    ids = {s: ";".join(sorted(x["src_id"] for x in m if x["src"] == s)) for s in SRC_RANK}
    osm = ";".join(sorted({i for x in m for i in (x.get("osm_id") or "").split(";") if i}))
    wd = ";".join(sorted({x.get("wikidata") for x in m if x.get("wikidata")}))
    pop = max((x.get("population") or 0 for x in m), default=0) or ""
    return {"name": name, "aliases": " | ".join(aliases), "kind": kind, "district": district, "district_check": "" if district_how == "inside" else district_how,
            "lat": round(coord["lat"], 6), "lon": round(coord["lon"], 6), "coord_source": coord["src"],
            "sources": ",".join(sorted({x["src"] for x in m}, key=SRC_RANK.get)), "source_count": len({x["src"] for x in m}),
            "overture_id": ";".join(sorted(x["src_id"] for x in m if x["src"] in ("osm", "esri"))),
            "osm_id": osm, "geonames_id": ids["geonames"], "dr5hn_id": ids["dr5hn"], "wikidata": wd,
            "population": pop, "licences": "; ".join(SRC_LICENCE[s] for s in sorted({x["src"] for x in m}, key=SRC_RANK.get)),
            "merge_notes": " / ".join(c["notes"]), "_keys": c["keys"]}


PLACE_ID = re.compile(r"\b[A-Z]{2}-[A-Z0-9]{1,3}-\d{5}\b")


def find_district(text, districts):
    """A district named in free text ('should be Ga East'), or ''."""
    for d in districts:
        if norm(d["name"]) == norm(text):   # Ojo is not Ojodu
            return d["name"]
    best = max(((fuzz.partial_ratio(norm(DISTRICT_WORDS.sub("", d["name"].lower())), norm(text)), d["name"]) for d in districts),
               default=(0, ""))
    return best[1] if best[0] >= 90 else ""


def add_aliases(p, names):
    have = {norm(p["name"])} | {norm(x) for x in p["aliases"].split(" | ") if x}
    extra = [n.strip() for n in names if n and n.strip() and norm(n) not in have]
    if extra:
        p["aliases"] = " | ".join(sorted({*filter(None, p["aliases"].split(" | ")), *extra}, key=lambda x: (x.lower(), x)))


MERGE_WORDS = ("merge with", "merge into", "same as", "part of", "inside", "within", "into", "with")


def name_in_text(text, places, exclude):
    """The place named right after 'merge with', 'part of', 'inside'... in free text; longest name wins."""
    t = " " + norm(text) + " "
    for w in MERGE_WORDS:
        i = t.find(f" {w} ")
        if i < 0:
            continue
        after = t[i + len(w) + 2:]
        hits = [p for p in places if p["place_id"] != exclude and len(norm(p["name"])) > 3
                and (" " + after).startswith(f" {norm(p['name'])} ")]
        if hits:
            return max(hits, key=lambda p: len(p["name"]))
    return None


def read_rows(folder_root, name):
    """Rows of <root>/<any region>/<name>, so a decision follows a place that moved region."""
    out = []
    if folder_root and os.path.isdir(folder_root):
        for r in sorted(os.listdir(folder_root)):
            path = os.path.join(folder_root, r, name)
            if os.path.exists(path):
                out += list(csv.DictReader(open(path, encoding="utf-8")))
    return out


RESEARCH_STATUS = {"Supported": "supported", "Document-supported name": "supported"}
RESEARCH_CHECK = ("Check locally", "Outside region", "Redirect", "District review", "Boundary review")


def research_status(d):
    """Status a research row gives a draft place. A current official document naming the place in
    its own assembly makes it 'supported', unless the researcher held or excluded the pin."""
    a = d.get("assessment")
    if a == "Document-supported name" and d.get("pin_action") in ("Hold pin", "Exclude", "Use linked ID"):
        return "needs_check"
    return RESEARCH_STATUS.get(a, "needs_check" if a in RESEARCH_CHECK else "draft")
CC = "GH"   # country being built; set from --country
PREVIOUS = {}  # place_id -> row of the previous release, from --previous
FORCED = {}  # (source, source_id) -> region, from regions/*/placement.csv (staff overrule a boundary)


def apply_staff(places, region, root, districts, reg, issued):
    """Apply what people decided, on every run, so an answer is never lost when sources change.

    <root>/<region>/decisions.csv  staff answers from the review sheet (import_review_sheet.py)
    <root>/<region>/research.csv   documentary research: aliases, evidence and pin advice; it never
                                   overrides a staff answer and never confirms a place by itself
    <root>/<region>/additions.csv  places staff added
    Returns a log of (place_id, name, result)."""
    log = []
    byid = {p["place_id"]: p for p in places}
    for d in read_rows(root, "research.csv"):
        p = byid.get(d["place_id"])
        if not p:
            continue
        add_aliases(p, [d.get("proposed_name")] + (d.get("search_variants") or "").split("|"))
        p["research"] = d.get("assessment", "")
        p["evidence"] = d.get("evidence", "")
        p["pin_check"] = d.get("pin_action", "")
        if d.get("linked_id") and d["linked_id"] != p["place_id"]:
            p["linked_id"] = d["linked_id"]
        if p["status"] == "draft":
            p["status"] = research_status(d)
    for d in read_rows(root, "placement.csv"):
        p = byid.get(d["place_id"])
        if p and d.get("district"):
            nd = find_district(d["district"], districts)
            if nd:
                p["district"], p["district_check"] = nd, "set by staff (placement.csv)"
                log.append((p["place_id"], p["name"], f"placed in {nd} by staff"))
    for d in read_rows(root, "aliases.csv"):
        if d["place_id"] in byid:
            add_aliases(byid[d["place_id"]], [d["alias"]])
            log.append((d["place_id"], byid[d["place_id"]]["name"], f"alias added: {d['alias']}"))
    for d in read_rows(root, "decisions.csv"):
        p = byid.get(d["place_id"])
        if not p:
            continue
        choice = (d.get("staff_decision") or "").strip().lower()
        notes = (d.get("staff_notes") or "").strip()
        fix = (d.get("staff_name_fix") or "").strip()
        p["staff_decision"], p["staff_name_fix"], p["staff_notes"] = choice, fix, notes
        stamp = lambda: p.update(status="confirmed", confirmed_by=d.get("reviewed_by") or "CETECH staff",
                                 confirmed_at=d.get("reviewed_at") or "")
        if choice == "keep":
            stamp(); log.append((p["place_id"], p["name"], "confirmed"))
        elif choice == "rename" and fix:
            if norm(fix) != norm(p["name"]):
                old = p["name"]; p["name"] = fix; add_aliases(p, [old])
                p["aliases"] = " | ".join(x for x in p["aliases"].split(" | ") if norm(x) != norm(fix))
            stamp(); log.append((p["place_id"], p["name"], "renamed and confirmed"))
        elif choice == "merge into another place":
            ids = [i for i in PLACE_ID.findall(notes) if i != p["place_id"] and i in byid]
            t = (byid[ids[0]] if ids else byid.get(p["linked_id"]) if p["linked_id"] in byid
                 else name_in_text(notes, places, p["place_id"]))
            if t:
                add_aliases(t, [p["name"]] + p["aliases"].split(" | "))
                p.update(status="merged", merged_into=t["place_id"], confirmed_by=d.get("reviewed_by") or "CETECH staff",
                         confirmed_at=d.get("reviewed_at") or "")
                log.append((p["place_id"], p["name"], f"merged into {t['place_id']} {t['name']}"))
            else:
                p["status"] = "needs_check"
                log.append((p["place_id"], p["name"], "merge asked but the target is unclear: check by hand"))
        elif choice == "wrong district":
            nd = find_district(notes, districts)
            if nd:
                p["district"], p["district_check"] = nd, "set by staff"
                stamp(); log.append((p["place_id"], p["name"], f"district set to {nd}"))
            else:
                p["status"] = "needs_check"
                log.append((p["place_id"], p["name"], "wrong district, but no district of this region named: check by hand"))
        elif choice == "not a real place":
            p["status"] = "rejected"; log.append((p["place_id"], p["name"], "rejected (kept for history, hidden from checkout)"))
        elif choice:
            log.append((p["place_id"], p["name"], f"kept as {p['status']} (staff: {choice})"))
        if choice in ("keep", "rename") and not p["place_id"].startswith(region + "-"):
            # staff confirmed it under its first region, but the boundaries put it here
            p["status"] = "needs_check"; p["district_check"] = "moved from " + p["place_id"][:5] + " by boundary"
            log.append((p["place_id"], p["name"], "staff kept it, but it lies in " + region + ": check"))
    # a merge into a place that was itself merged points to the final place
    for p in places:
        seen = set()
        while p["status"] == "merged" and p["merged_into"] in byid and byid[p["merged_into"]]["status"] == "merged" \
                and p["merged_into"] not in seen:
            seen.add(p["merged_into"]); p["merged_into"] = byid[p["merged_into"]]["merged_into"]
    add_path = os.path.join(root, region, "additions.csv")
    if os.path.exists(add_path):
        nxt = next_number(reg, region)
        for d in csv.DictReader(open(add_path, encoding="utf-8")):
            name = (d.get("name") or "").strip()
            if not name:
                continue
            district = find_district(d.get("district") or "", districts) or ""
            sid = norm(name) + "|" + norm(district)
            pid = reg.get(("cetech", sid))
            if not pid:
                pid = f"{region}-{nxt:05d}"; nxt += 1; reg[("cetech", sid)] = pid
            issued.add(pid)
            lat, lon = d.get("lat") or "", d.get("lon") or ""
            p = {k: "" for k in ("on_checklist", "merge_notes", "overture_id", "osm_id", "geonames_id", "dr5hn_id",
                                 "wikidata", "population", "merged_into", "staff_name_fix", "research")}
            p.update({"place_id": pid, "name": name, "aliases": "", "kind": d.get("kind") or "suburb",
                      "district": district, "district_check": "" if district else "no district given", "region": region,
                      "lat": lat, "lon": lon, "coord_source": d.get("coord_source") or ("cetech" if lat else ""),
                      "sources": "cetech", "source_count": 1,
                      "licences": "; ".join(filter(None, ["ODbL-1.0 (CETECH)", d.get("coord_licence")])),
                      "status": d.get("status") or "confirmed", "linked_id": d.get("parent_id") or "",
                      "confirmed_by": d.get("reviewed_by") or "CETECH staff", "confirmed_at": d.get("reviewed_at") or "",
                      "pin_check": d.get("pin_action") or ("Pin needed" if not lat else "Check pin"),
                      "evidence": d.get("evidence") or "", "staff_decision": "added", "staff_notes": d.get("staff_notes") or ""})
            add_aliases(p, (d.get("aliases") or "").split("|"))
            places.append(p)
            log.append((pid, name, f"added ({p['status']}, by {p['confirmed_by']})"))
    return log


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
    ap.add_argument("--country", default="GH", help="ISO 3166-1 alpha-2 code, e.g. GH, NG, CI")
    ap.add_argument("--region", default="GH-AA", help="ISO 3166-2 code, or 'all' for every region")
    ap.add_argument("--checklist")
    ap.add_argument("--registry", nargs="*", default=[],
                    help="existing id_registry.csv file(s) (keeps IDs stable between runs, across all regions)")
    ap.add_argument("--decisions", help="folder with <region>/decisions.csv and <region>/additions.csv from staff review")
    ap.add_argument("--previous", help="folder of the previous release: a place that is no longer in the sources is kept "
                                       "from it and marked for checking (only with --region all)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    global CC
    CC = a.country.upper()
    PREVIOUS.update(load_previous(a.previous, CC))

    shapes = load_region_shapes(a.data)
    regions = sorted(shapes) if a.region == "all" else [a.region]
    # One registry for the whole country: a place keeps its ID even if a later run puts it in
    # another region (the prefix only says where the ID was first given).
    reg = {}
    for path in a.registry:
        for row in csv.DictReader(open(path, encoding="utf-8")):
            reg[(row["source"], row["source_id"])] = row["place_id"]
    issued = set()
    # placement.csv: staff put a place in a region/district the boundaries disagree with
    by_pid = collections.defaultdict(list)
    for (src, sid), pid in reg.items():
        by_pid[pid].append((src, sid))
    for d in read_rows(a.decisions, "placement.csv"):
        for key in by_pid.get(d["place_id"], []):
            FORCED[key] = d["region"]
    # First every region gets its places and IDs, then what is missing is kept: a place may have moved region.
    built = {region: collect_region(a, region, shapes, reg, issued) for region in regions}
    left = left_the_sources(PREVIOUS, issued, reg) if a.region == "all" else {}
    for region in regions:
        write_region(a, region, os.path.join(a.out, region) if a.region == "all" else a.out, reg, issued,
                     built[region], left.get(region, []))
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, f"id_registry_{CC}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["source", "source_id", "place_id"])
        for (src, sid), pid in sorted(reg.items(), key=lambda kv: (kv[1], kv[0])):
            w.writerow([src, sid, pid])


def load_previous(folder, cc):
    """Rows of the previous release, and the IDs of its old_ids.csv (without a row), by place_id."""
    out = {}
    if folder:
        old = os.path.join(folder, "old_ids.csv")
        if os.path.exists(old):
            out.update({r["old_id"]: None for r in csv.DictReader(open(old, encoding="utf-8")) if r["old_id"].startswith(cc + "-")})
        for path in glob.glob(os.path.join(folder, f"{cc}-*", "places.csv")):
            out.update({r["place_id"]: r for r in csv.DictReader(open(path, encoding="utf-8"))})
    return out


SOURCE_COLUMNS = (("overture_id", "overture"), ("geonames_id", "geonames"), ("dr5hn_id", "dr5hn"))


def left_the_sources(previous, issued, reg):
    """region -> places of the previous release that this build did not find. They are kept, never dropped:
    an order may use them. A source ID that now belongs to another place is taken off, and that place
    becomes the linked_id: often it is the same place twice, which a person decides."""
    added = {pid for (src, _), pid in reg.items() if src == "cetech"}   # staff additions come from additions.csv
    out = collections.defaultdict(list)
    for pid, row in sorted(previous.items()):
        if not row or pid in issued or pid in added:
            continue
        p = dict(row, source_count=int(row.get("source_count") or 0), left_sources=row.get("left_sources") or "new")
        holders = {reg.get((src, i), pid) for col, src in SOURCE_COLUMNS for i in (row.get(col) or "").split(";") if i} - {pid}
        p["holder"] = min(holders) if holders else row.get("linked_id") or ""
        for col, src in SOURCE_COLUMNS:
            p[col] = ";".join(i for i in (row.get(col) or "").split(";") if i and reg.get((src, i), pid) == pid)
        out[row["region"]].append(p)
    return out


def next_number(reg, region):
    """The next free number. Numbers of earlier places count too, so that no ID is ever given out twice."""
    nums = [int(v.rsplit("-", 1)[1]) for v in {*reg.values(), *PREVIOUS} if v.startswith(region + "-")]
    return max(nums + [0]) + 1


def collect_region(a, region, shapes, reg, issued):
    """The places of one region, found in the sources, each with its ID."""
    districts, _ = load_districts(a.data, region)
    tree = STRtree([d["geom"] for d in districts])
    recs = load_overture(a.data, region) + load_geonames(a.data, region, shapes) + load_dr5hn(a.data, region)
    raw_counts = collections.Counter(r["src"] for r in recs)
    clusters, flags = merge(recs)
    places = [finish(c, districts, tree) for c in clusters]
    for p, c in zip(places, clusters):
        c["place"] = p

    # stable IDs: reuse an ID when any source ID was seen before; new places get the next number
    nxt = next_number(reg, region)
    places.sort(key=lambda p: (p["district"] or "~", norm(p["name"])))
    for p in places:
        pid = None
        for col, src in SOURCE_COLUMNS:
            for sid in filter(None, p[col].split(";")):
                cand = reg.get((src, sid))
                if cand and cand not in issued:
                    pid = pid or cand
        if not pid:
            pid = f"{region}-{nxt:05d}"; nxt += 1
        issued.add(pid)
        p["place_id"] = pid
        for col, src in SOURCE_COLUMNS:
            for sid in filter(None, p[col].split(";")):
                reg[(src, sid)] = pid
    return districts, raw_counts, flags, places


def write_region(a, region, outdir, reg, issued, built, left):
    """Add the kept places, apply what people decided, and write the files of one region."""
    districts, raw_counts, flags, places = built
    # checklist: names staff want confirmed; matched only by name inside the region
    checklist = []
    if a.checklist and a.region != "all":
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

    os.makedirs(outdir, exist_ok=True)
    cols = ["place_id", "name", "aliases", "kind", "district", "district_check", "region", "lat", "lon", "coord_source", "sources",
            "source_count", "on_checklist", "merge_notes", "overture_id", "osm_id", "geonames_id", "dr5hn_id",
            "wikidata", "population", "licences", "status", "merged_into", "linked_id", "confirmed_by", "confirmed_at",
            "pin_check", "research", "evidence",
            "staff_decision", "staff_name_fix", "staff_notes", "left_sources"]
    places += left
    for p in places:
        p.setdefault("left_sources", "")
        p["region"] = region
        p["on_checklist"] = "; ".join(p.pop("_on_checklist", []))
        p["status"] = "draft"
        p["staff_decision"] = p["staff_name_fix"] = p["staff_notes"] = ""
        p["merged_into"] = p["confirmed_at"] = p["confirmed_by"] = ""
        p["evidence"] = p["pin_check"] = p["linked_id"] = p["research"] = ""
    if a.decisions:
        log = apply_staff(places, region, a.decisions, districts, reg, issued)
        if log:
            with open(os.path.join(outdir, "staff_decisions_log.csv"), "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f); w.writerow(["place_id", "name", "result"]); w.writerows(log)
    for p in left:
        p["linked_id"] = p["linked_id"] or p["holder"]
        if p["status"] == "draft":
            p["status"] = "needs_check"
    with open(os.path.join(outdir, "places.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(places)
    with open(os.path.join(outdir, "districts.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["name", "region", "overture_id", "osm_id", "wikidata", "place_count"])
        cnt = collections.Counter(p["district"] for p in places)
        for d in sorted(districts, key=lambda d: d["name"]):
            w.writerow([d["name"], region, d["overture_id"], d["osm_id"], d["wikidata"] or "", cnt[d["name"]]])
    with open(os.path.join(outdir, "possible_duplicates.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["place_id_a", "name_a", "district_a", "place_id_b", "name_b", "district_b", "km_apart", "listed_apart_by"])
        for x, y, d in flags:
            w.writerow([x["place"]["place_id"], x["place"]["name"], x["place"]["district"], y["place"]["place_id"], y["place"]["name"], y["place"]["district"], round(d, 2),
                        ",".join(sorted({m["src"] for m in x["members"]} & {m["src"] for m in y["members"]}))])   # a source with both says: two places
    if checklist:
        with open(os.path.join(outdir, "checklist_check.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, list(checklist[0])); w.writeheader(); w.writerows(checklist)
    stats = {"region": region, "raw_records": dict(raw_counts), "places": len(places),
             "by_kind": dict(collections.Counter(p["kind"] for p in places)),
             "by_source_count": dict(collections.Counter(p["source_count"] for p in places)),
             "possible_duplicates": len(flags), "fuzzy_merges": sum(1 for p in places if p["merge_notes"]),
             "no_district": sum(1 for p in places if not p["district"]),
             "checklist": dict(collections.Counter(c["match"] for c in checklist))}
    json.dump(stats, open(os.path.join(outdir, "stats.json"), "w"), indent=2)
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
