import os, sys, zipfile

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import make_plugin_pack as m  # noqa: E402

RELEASE = os.path.join(ROOT, "releases", "current")


REGIONS = os.path.join(ROOT, "regions")
COUNTRIES = {"GH": 16, "NG": 37, "CI": 14, "TG": 5, "BJ": 12, "BF": 13, "SN": 14, "KE": 47, "ZA": 9}
_text = {}


def text(cc):
    if cc not in _text:
        _text[cc] = m.build(RELEASE, cc, REGIONS)
    return _text[cc]


def rows(cc="GH"):
    return [line.split("\t") for line in text(cc).splitlines()]


def test_every_country_of_the_release_has_a_pack():
    assert m.countries(REGIONS) == list(COUNTRIES)
    assert sorted(os.listdir(os.path.join(RELEASE, "packs"))) == sorted(f"{cc}.zip" for cc in COUNTRIES)


@pytest.mark.parametrize("cc", COUNTRIES)
def test_committed_pack_is_the_one_this_release_makes(cc):
    with zipfile.ZipFile(os.path.join(RELEASE, "packs", f"{cc}.zip")) as z:
        assert z.namelist() == [f"{cc}.txt", "LICENCE.md"]
        assert z.read(f"{cc}.txt").decode("utf-8") == text(cc), "run pipeline/make_plugin_pack.py"
        with open(os.path.join(ROOT, "LICENSE-DATA.md"), encoding="utf-8") as f:
            assert z.read("LICENCE.md").decode("utf-8") == f.read()


@pytest.mark.parametrize("cc", COUNTRIES)
def test_every_line_has_a_known_parent_and_a_unique_id(cc):
    data = rows(cc)
    assert {len(r) for r in data} == {22}
    assert {r[8] for r in data} == {cc}
    ids = [r[0] for r in data]
    assert len(ids) == len(set(ids))
    regions = {r[10] for r in data if r[7] == "ADM1"}
    districts = {(r[10], r[11]) for r in data if r[7] == "ADM2"}
    assert len(regions) == COUNTRIES[cc] and (cc != "GH" or "BA" not in regions)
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


def test_town_above_an_area():
    data = {r[0]: r for r in rows()}
    town = {pid: r[21] for pid, r in data.items() if r[21]}
    assert town["GH-AA-00584"] == town["GH-AA-00322"] == "GH-AA-00576"   # Osu and East Legon are in Accra
    assert town["GH-AA-00766"] == "GH-AA-00576" and "GH-AA-00459" not in town   # Oko yes, Okoman in Ga South no
    assert data["GH-AA-00576"][1] == "Accra" and data["GH-AA-00576"][20] == "confirmed"
    for pid, above in town.items():
        assert above in data and above not in town and data[above][6] == "P"


@pytest.mark.parametrize("pid,above", [("GH-AA-00682", "GH-AA-00576"), ("GH-AA-00584", "GH-AA-00322"), ("GH-AA-00576", "GH-AA-00576")])
def test_a_wrong_town_above_stops_the_build(tmp_path, pid, above):
    (tmp_path / "GH-AA").mkdir()
    (tmp_path / "GH-AA" / "towns.csv").write_text(f"place_id,town_id\n{pid},{above}\n")
    places = {p["place_id"]: p for p in m.read(os.path.join(RELEASE, "GH-AA", "places.csv"))}
    with pytest.raises(SystemExit):
        m.towns_above(str(tmp_path), places)
