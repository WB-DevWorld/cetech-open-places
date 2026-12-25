import os, sys, zipfile

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import make_plugin_pack as m  # noqa: E402

RELEASE = os.path.join(ROOT, "releases", "current")


def rows():
    return [line.split("\t") for line in m.build(RELEASE, "GH").splitlines()]


def test_committed_pack_is_the_one_this_release_makes():
    with zipfile.ZipFile(os.path.join(RELEASE, "packs", "GH.zip")) as z:
        assert z.namelist() == ["GH.txt", "LICENCE.md"]
        assert z.read("GH.txt").decode("utf-8") == m.build(RELEASE, "GH"), "run pipeline/make_plugin_pack.py"
        with open(os.path.join(ROOT, "LICENSE-DATA.md"), encoding="utf-8") as f:
            assert z.read("LICENCE.md").decode("utf-8") == f.read()


def test_every_line_has_a_known_parent_and_a_unique_id():
    data = rows()
    assert {len(r) for r in data} == {21}
    ids = [r[0] for r in data]
    assert len(ids) == len(set(ids))
    regions = {r[10] for r in data if r[7] == "ADM1"}
    districts = {(r[10], r[11]) for r in data if r[7] == "ADM2"}
    assert len(regions) == 16 and "BA" not in regions
    for r in data:
        if r[6] == "P":
            assert r[10] in regions
            assert r[11] == "" or (r[10], r[11]) in districts


def test_big_towns_are_in_and_merged_places_are_names():
    data = {r[0]: r for r in rows()}
    names = {(r[1], r[10]) for r in data.values()}
    for town in (("Accra", "AA"), ("Tema", "AA"), ("Kumasi", "AH"), ("Tamale", "NP"), ("Ho", "TV"), ("Wa", "UW"), ("Sunyani", "BO")):
        assert town in names
    merged = [p for p in m.read(os.path.join(RELEASE, "GH-AA", "places.csv")) if p["status"] == "merged"]
    assert merged
    for p in merged:
        assert p["place_id"] not in data
        target = data[p["merged_into"]]
        assert m.clean(p["name"]) == target[1] or m.clean(p["name"]) in target[3].split(",")
        for gid in filter(None, p["geonames_id"].split(";")):
            assert gid in target[19].split(",")
