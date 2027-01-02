import os, sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pipeline"))
import build_draft as b  # noqa: E402
import settle_doubles as s  # noqa: E402


@pytest.fixture(autouse=True)
def country():
    yield
    b.CC = "GH"


def place(pid, name, lat=5.0, **kw):
    return {**dict.fromkeys(("aliases", "overture_id", "geonames_id", "dr5hn_id", "wikidata", "left_sources", "linked_id"), ""),
            "place_id": pid, "name": name, "status": "draft", "region": "XX-1", "district": "D", "lat": lat, "lon": 3.0,
            "sources": "osm", "source_count": 1, **kw}


def pairs(*places, **kw):
    return [(p["place_id"], q["place_id"]) for p, q, _ in s.find(list(places), **kw)]


def test_a_place_whose_record_moved_to_its_namesake():
    gone = place("A", "Gboko", left_sources="1", linked_id="B")
    assert pairs(gone, place("B", "Gboko", 5.4)) == [("A", "B")]
    assert pairs(gone, place("B", "Yamma", 5.4)) == []                       # another name
    assert pairs(gone, place("B", "Gboko", 5.4), apart=["A"]) == []
    assert pairs({**gone, "status": "confirmed"}, place("B", "Gboko")) == []  # staff decided
    assert pairs(gone, place("B", "Gboko"), decided={"A"}) == []


def test_same_wikidata_item_and_same_name():
    a, c = place("A", "Soweto", wikidata="Q1"), place("B", "Soweto", 5.05, wikidata="Q1", source_count=2)
    assert pairs(a, c) == [("A", "B")]
    assert pairs(a, {**c, "lat": 6.0}) == []
    assert pairs({**a, "name": "Bauchi"}, {**c, "name": "Yakubu", "aliases": "Bauchi"}) == []


def test_rough_position_only_with_one_neighbour():
    a, c = place("A", "Egor", sources="dr5hn"), place("B", "Egor", 5.03)
    assert pairs(a, c) == [("A", "B")]
    assert pairs(a, c, place("C", "Egor", 4.97)) == []
    assert pairs(a, {**c, "district": "E"}) == []
    far = {**c, "lat": 5.05}                                                    # 5.6 km
    assert pairs(a, far) == [("A", "B")] and pairs({**a, "sources": "geonames"}, far) == []


def test_each_map_has_the_name_once():
    a, c = place("A", "Gwarta", sources="geonames"), place("B", "Gwarta", 5.03, sources="osm,dr5hn")
    assert pairs(a, c) == [("A", "B")]
    assert pairs(a, {**c, "sources": "osm,geonames"}) == []                            # one source knows both
    assert pairs(a, c, place("C", "Gwarta", 5.08, sources="dr5hn", district="E")) == []  # a third one is near
    assert pairs(a, {**c, "lat": 5.06}) == [] and pairs(a, {**c, "district": "E"}) == []


def test_numbers_keep_places_apart_in_the_newer_countries():
    b.CC = "ZA"
    assert b.quals("Extension 1") != b.quals("Extension 2") and b.quals("Unit III") != b.quals("Unit II")
    b.CC = "GH"
    assert b.quals("Sabare No. 1") == b.quals("Sabare No. 2")


def test_electoral_wards_are_not_places():
    assert b.WARD.search("Johannesburg Ward 115") and b.WARD.search("Rware Ward")
    assert not b.WARD.search("Wardville") and not b.WARD.search("Ward Street Estate")
