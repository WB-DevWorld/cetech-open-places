import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pipeline"))
import compare_records as c  # noqa: E402


def place(pid, name, district="D", lat="5.0", **kw):
    return {"place_id": pid, "name": name, "aliases": "", "district": district, "region": "XX-1", "lat": lat, "lon": "3.0",
            "status": "draft", "kind": "town", "population": "", **kw}


def rec(name, district="D", near="", region="XX-1"):
    return {"region": region, "district": district, "near": near, "name": name, "ref": "R 1"}


def test_a_record_supports_only_its_own_district():
    places = [place("A", "Eziama"), place("B", "Eziama", "E")]
    assert c.support(places, [rec("Eziama II")])[0] == {"A": ("R 1", "")}
    assert c.support(places, [rec("Eziama", district="")]) == ({}, {0})           # two fit: none is chosen
    assert c.support(places, [rec("New Market")]) == ({}, set())                  # says nothing


def test_a_close_spelling_becomes_an_alias():
    assert c.support([place("A", "Ndiabor")], [rec("Ndiaboh")])[0] == {}
    assert c.support([place("A", "Enugwu Agidi")], [rec("Enugwu-Agiddi")])[0] == {"A": ("R 1", "Enugwu-Agiddi")}


def test_near_a_town():
    places = [place("A", "Phiri"), place("T", "Soweto", lat="5.1"), place("F", "Farm", lat="9")]
    r = rec("Phiri Ext 2", district="", near="Soweto", region="")
    assert c.support(places, [r])[0] == {"A": ("R 1", "")}
    assert c.support(places, [{**r, "near": "Farm"}])[0] == {}


def test_a_road_or_a_school_is_not_an_area():
    p = c.phrases("12 Kliptown Road, Pimville, opp Phiri Primary School")
    assert "pimville" in p and "kliptown" not in p and "phiri" not in p


def test_names():
    assert c.tidy("KLIPTOWN") == "Kliptown" and c.tidy("Fagba, Lagos") == "Fagba" and c.tidy("Bishop's Bay") == "Bishop's Bay"
    assert not c.tellable("New Market Square") and c.tellable("Onikan")
    assert c.rkey("Bryanston Ext 36") == c.rkey("Bryanston")
    near = c.Near([place("A", "Onikan")])
    assert near.has("Onikan", 5.05, 3.0) and near.has("Onikan South", 5.0, 3.0) and not near.has("Okota", 5.0, 3.0)


def test_wrong_district_names_of_the_map_are_corrected():
    names = c.b.district_names()
    assert names["NG-KT", "Muhammadu Dikko Stadium"]["name"] == "Katsina"
    assert names["NG-YO", "Ngelzarma"]["name"] == "Damaturu"
