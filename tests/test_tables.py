import csv, os, sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import make_tables as t  # noqa: E402

RELEASE = os.path.join(ROOT, "releases", "current")


def place(status, name="X", into=""):
    return {"status": status, "name": name, "merged_into": into}


def test_committed_tables_fit_this_release():
    now = t.places(RELEASE)
    listed = t.read(os.path.join(RELEASE, "old_ids.csv"))
    with open(os.path.join(RELEASE, "VERSION"), encoding="utf-8") as f:
        assert [list(r.values()) for r in listed] == t.old_ids(now, listed, {}, f.read().strip()), "run pipeline/make_tables.py"
    for r in listed:
        assert r["use_now"] == "" or now[r["use_now"]]["status"] not in ("merged", "rejected")
    with open(os.path.join(RELEASE, "regions.csv"), encoding="utf-8") as a, \
            open(os.path.join(ROOT, "regions", "regions.csv"), encoding="utf-8") as b:
        assert a.read() == b.read()


def test_every_id_ever_given_out_is_in_the_places_or_the_old_ids():
    known = set(t.places(RELEASE)) | {r["old_id"] for r in t.read(os.path.join(RELEASE, "old_ids.csv"))}
    for f in os.listdir(RELEASE):
        if f.startswith("id_registry_"):
            assert {r["place_id"] for r in t.read(os.path.join(RELEASE, f))} <= known


def test_region_table():
    rows = t.read(os.path.join(RELEASE, "regions.csv"))
    codes = [r["code"] for r in rows]
    assert len(codes) == len(set(codes)) and all(r["name"] and r["code"].startswith(r["country"] + "-") for r in rows)
    assert [r["code"] for r in rows if r["status"] == "old"] == ["GH-BA"]
    assert {r["code"] for r in rows if r["status"] == "current"} == {d for d in os.listdir(RELEASE) if os.path.isfile(os.path.join(RELEASE, d, "places.csv"))}


def test_old_ids_follow_merges_and_never_vanish():
    now = {"A": place("merged", "a", "B"), "B": place("merged", "b", "C"), "C": place("draft"),
           "D": place("rejected", "d"), "E": place("merged", "e", "D"), "BACK": place("draft")}
    listed = [{"old_id": "GONE", "use_now": "B", "reason": "same_place", "name": "g", "version": "1"},
              {"old_id": "BACK", "use_now": "", "reason": "left_the_sources", "name": "k", "version": "1"},
              {"old_id": "A", "use_now": "B", "reason": "same_place", "name": "a", "version": "1"}]
    out = {r[0]: r[1:] for r in t.old_ids(now, listed, {"NEW": place("draft", "n")}, "2")}
    assert out == {"A": ["C", "same_place", "a", "1"], "B": ["C", "same_place", "b", "2"],
                   "D": ["", "not_a_place", "d", "2"], "E": ["", "same_place", "e", "2"],
                   "GONE": ["C", "same_place", "g", "1"], "NEW": ["", "left_the_sources", "n", "2"]}
