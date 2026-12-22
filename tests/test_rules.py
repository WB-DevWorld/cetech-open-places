import csv, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pipeline"))
import build_draft as b  # noqa: E402
import diff_release as d  # noqa: E402


def rec(name, lat, lon, src="osm", sid="1", alts=(), kind="suburb"):
    return {"src": src, "src_id": sid, "name": name, "alts": set(alts), "kind": kind, "lat": lat, "lon": lon}


def test_keys_ignore_spacing_and_generic_words():
    assert b.key("Ashaley Botwe") == b.key("Ashaleybotwe")
    assert b.key("Avenor Area") == b.key("Avenor")
    assert b.key("Accra New Town") != b.key("Accra")


def test_same_name_nearby_merges_and_far_does_not():
    cl, _ = b.merge([rec("Madina", 5.68, -0.17, "osm", "a"), rec("Madina", 5.685, -0.168, "geonames", "b")])
    assert len(cl) == 1
    cl, flags = b.merge([rec("Sege", 5.87, 0.36, "osm", "a"), rec("Sege", 5.84, 0.36, "geonames", "b")])
    assert len(cl) == 2 and len(flags) == 1


def test_similar_spelling_merges_but_qualifiers_must_agree():
    cl, _ = b.merge([rec("Bubuashie", 5.57, -0.24, "osm", "a"), rec("Bubiashie", 5.572, -0.241, "geonames", "b")])
    assert len(cl) == 1 and cl[0]["notes"]
    cl, _ = b.merge([rec("Kokomlemle East", 5.57, -0.21, "osm", "a"), rec("Kokomlemle West", 5.573, -0.215, "osm", "b")])
    assert len(cl) == 2


def test_old_split_district_is_recognised():
    ds = [{"name": "Ledzokuku Municipal District"}, {"name": "Krowor Municipal District"}, {"name": "Ga East Municipal District"}]
    assert b.district_match("Ledzokuku-Krowor", ds).startswith("old district, now split")
    assert b.district_match("Ga East Municipal", ds) == "Ga East Municipal District"


def place(pid, name, **kw):
    p = {"place_id": pid, "name": name, "aliases": "", "status": "draft", "district": "Ga East Municipal District",
         "district_check": "", "merged_into": "", "linked_id": "", "confirmed_by": "", "confirmed_at": "",
         "staff_decision": "", "staff_name_fix": "", "staff_notes": "", "research": "", "evidence": "", "pin_check": ""}
    p.update(kw)
    return p


def write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)


def test_staff_decisions(tmp_path):
    root = tmp_path / "regions"
    write(str(root / "GH-AA" / "decisions.csv"), [
        {"place_id": "GH-AA-00001", "staff_decision": "keep", "staff_name_fix": "", "staff_notes": "", "reviewed_by": "s", "reviewed_at": "2026-12-21"},
        {"place_id": "GH-AA-00002", "staff_decision": "rename", "staff_name_fix": "Kwame Anum", "staff_notes": "", "reviewed_by": "s", "reviewed_at": ""},
        {"place_id": "GH-AA-00003", "staff_decision": "merge into another place", "staff_name_fix": "", "staff_notes": "Part of Madina, GH-AA-00001", "reviewed_by": "s", "reviewed_at": ""},
        {"place_id": "GH-AA-00004", "staff_decision": "merge into another place", "staff_name_fix": "", "staff_notes": "inside Kwamianum area", "reviewed_by": "s", "reviewed_at": ""},
        {"place_id": "GH-AA-00005", "staff_decision": "not a real place", "staff_name_fix": "", "staff_notes": "", "reviewed_by": "s", "reviewed_at": ""},
        {"place_id": "GH-AA-00006", "staff_decision": "merge into another place", "staff_name_fix": "", "staff_notes": "same as GH-AA-00003", "reviewed_by": "s", "reviewed_at": ""},
    ])
    ps = [place("GH-AA-00001", "Madina"), place("GH-AA-00002", "Kwamianum"), place("GH-AA-00003", "Medina Estates"),
          place("GH-AA-00004", "Anum Junction"), place("GH-AA-00005", "Nowhere"), place("GH-AA-00006", "Madina Zongo")]
    b.apply_staff(ps, "GH-AA", str(root), [{"name": "Ga East Municipal District"}], {}, set())
    by = {p["place_id"]: p for p in ps}
    assert by["GH-AA-00001"]["status"] == "confirmed"
    assert by["GH-AA-00002"]["name"] == "Kwame Anum" and "Kwamianum" in by["GH-AA-00002"]["aliases"]
    assert by["GH-AA-00003"]["merged_into"] == "GH-AA-00001" and "Medina Estates" in by["GH-AA-00001"]["aliases"]
    assert by["GH-AA-00004"]["status"] == "needs_check"   # the renamed target no longer matches the note: ask, don't guess
    assert by["GH-AA-00005"]["status"] == "rejected"
    assert by["GH-AA-00006"]["merged_into"] == "GH-AA-00001"   # chain resolved


def test_staff_kept_place_that_moved_region_needs_check(tmp_path):
    root = tmp_path / "regions"
    write(str(root / "GH-AA" / "decisions.csv"), [
        {"place_id": "GH-AA-00009", "staff_decision": "keep", "staff_name_fix": "", "staff_notes": "", "reviewed_by": "s", "reviewed_at": ""}])
    ps = [place("GH-AA-00009", "Tokpo")]
    b.apply_staff(ps, "GH-TV", str(root), [{"name": "North Tongu District"}], {}, set())
    assert ps[0]["status"] == "needs_check"


def test_diff():
    old = {"A": {"place_id": "A", "name": "Osu", "district": "x", "status": "draft", "lat": "5.55", "lon": "-0.18", "kind": "suburb"}}
    new = {"A": {"place_id": "A", "name": "Osu", "district": "y", "status": "confirmed", "lat": "5.56", "lon": "-0.18", "kind": "suburb"},
           "B": {"place_id": "B", "name": "Ridge", "district": "x", "status": "draft", "lat": "", "lon": "", "kind": "suburb"}}
    kinds = sorted(c[2] for c in d.diff(old, new))
    assert kinds == ["added", "district changed", "moved", "status changed"]


def test_placement_sets_district(tmp_path):
    root = tmp_path / "regions"
    write(str(root / "GH-AA" / "placement.csv"), [
        {"place_id": "GH-AA-00071", "region": "GH-AA", "district": "Ablekuma Central", "notes": "", "reviewed_by": "s", "reviewed_at": ""}])
    ps = [place("GH-AA-00071", "South Industrial Area", district="Accra Metropolitan District")]
    b.apply_staff(ps, "GH-AA", str(root), [{"name": "Accra Metropolitan District"}, {"name": "Ablekuma Central Municipal District"}], {}, set())
    assert ps[0]["district"] == "Ablekuma Central Municipal District"


def test_research_status():
    from build_draft import research_status
    assert research_status({"assessment": "Document-supported name", "pin_action": "No map alert"}) == "supported"
    assert research_status({"assessment": "Document-supported name", "pin_action": "Hold pin"}) == "needs_check"
    assert research_status({"assessment": "District review", "pin_action": "Hold pin"}) == "needs_check"
    assert research_status({"assessment": "Provisional", "pin_action": "No map alert"}) == "draft"
    assert research_status({"assessment": "Supported", "pin_action": "Hold pin"}) == "supported"
