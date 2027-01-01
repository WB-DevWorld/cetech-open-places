"""A place that leaves the map sources stays in the list, marked for checking."""
import csv, json, os, sys

import pytest
from shapely.geometry import box

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pipeline"))
import build_draft as b  # noqa: E402
import make_release  # noqa: E402
import release_gate  # noqa: E402


@pytest.fixture(autouse=True)
def clean():
    yield
    b.PREVIOUS.clear(); b.FORCED.clear(); b.CC = "GH"


def city(i, name, lat, lon):
    return {"id": i, "name": name, "state_code": "1", "latitude": lat, "longitude": lon, "country_code": "XX"}


def build(tmp, cities, previous, version, monkeypatch, decisions=""):
    """One whole build and release of the invented country XX, from dr5hn only."""
    data, out, rel = tmp / f"data{version}", tmp / f"build{version}", tmp / f"rel{version}"
    (data / "dr5hn").mkdir(parents=True)
    (data / "dr5hn" / "xx_cities.json").write_text(json.dumps(cities))
    monkeypatch.setattr(b, "load_region_shapes", lambda d: {"XX-1": box(0, 0, 9, 9)})
    monkeypatch.setattr(b, "load_districts", lambda d, r: ([], None))
    monkeypatch.setattr(b, "load_overture", lambda d, r: [])
    monkeypatch.setattr(b, "load_geonames", lambda d, r, s: [])
    regions = tmp / f"regions{version}"
    (regions / "XX-1").mkdir(parents=True)
    (regions / "XX-1" / "decisions.csv").write_text("place_id,staff_decision,staff_name_fix,staff_notes,reviewed_by,reviewed_at\n" + decisions)
    b.PREVIOUS.clear()
    args = ["x", "--data", str(data), "--country", "XX", "--region", "all", "--decisions", str(regions), "--out", str(out)]
    if previous:
        args += ["--previous", str(previous), "--registry", str(previous / "id_registry_XX.csv")]
    monkeypatch.setattr(sys, "argv", args)
    b.main()
    monkeypatch.setattr(sys, "argv", ["x", "--build", str(out), "--version", version, "--dir-name", rel.name, "--out", str(tmp)]
                        + (["--previous", str(previous)] if previous else []))
    make_release.main()
    with open(rel / "XX-1" / "places.csv", encoding="utf-8") as f:
        return rel, {r["place_id"]: r for r in csv.DictReader(f)}


A, B, C = city(1, "Alpha", 1, 1), city(2, "Bravo", 2, 2), city(3, "Charlie", 3, 3)


def test_kept_marked_and_its_number_never_reused(tmp_path, monkeypatch):
    r1, p1 = build(tmp_path, [A, B], None, "1", monkeypatch)
    assert p1["XX-1-00002"]["name"] == "Bravo" and p1["XX-1-00002"]["left_sources"] == ""
    r2, p2 = build(tmp_path, [A, C], r1, "2", monkeypatch)
    assert p2["XX-1-00002"]["name"] == "Bravo" and p2["XX-1-00002"]["status"] == "needs_check"
    assert p2["XX-1-00002"]["left_sources"] == "2" and p2["XX-1-00003"]["name"] == "Charlie"
    assert release_gate.main(str(r2)) == 0
    # still missing a month later: kept with the first date, and not reported again
    r3, p3 = build(tmp_path, [A, C], r2, "3", monkeypatch)
    assert p3["XX-1-00002"]["left_sources"] == "2" and "XX-1-00002" not in (r3 / "XX-1" / "changes.csv").read_text()
    # back in the sources: an ordinary place again, with its old ID
    _, p4 = build(tmp_path, [A, B, C], r3, "4", monkeypatch)
    assert p4["XX-1-00002"]["left_sources"] == "" and p4["XX-1-00002"]["status"] == "draft" and len(p4) == 3


def test_a_source_record_that_moved_to_another_place_goes_with_it(tmp_path, monkeypatch):
    twin = city(4, "Bravo", 5, 5)
    r1, _ = build(tmp_path, [A, B, twin], None, "1", monkeypatch)
    r2, p = build(tmp_path, [A, city(2, "Bravo", 5, 5), twin], r1, "2", monkeypatch)
    kept = [r for r in p.values() if r["left_sources"]]
    assert len(p) == 3 and len(kept) == 1 and kept[0]["dr5hn_id"] == ""
    assert sorted(r["dr5hn_id"] for r in p.values()) == ["", "1", "2;4"]
    other = next(r["place_id"] for r in p.values() if r["dr5hn_id"] == "2;4")
    assert kept[0]["linked_id"] == other
    _, p = build(tmp_path, [A, city(2, "Bravo", 5, 5), twin], r2, "3", monkeypatch)
    assert p[kept[0]["place_id"]]["linked_id"] == other   # the hint stays


def test_staff_decide_about_a_kept_place(tmp_path, monkeypatch):
    r1, _ = build(tmp_path, [A, B], None, "1", monkeypatch)
    _, p = build(tmp_path, [A], r1, "2", monkeypatch, "XX-1-00002,not a real place,,,CETECH staff,2027-01-01\n")
    assert p["XX-1-00002"]["status"] == "rejected"


def test_a_checked_place_or_many_at_once_wait_for_a_person(tmp_path, monkeypatch):
    keep = "XX-1-00002,keep,,,CETECH staff,2027-01-01\n"
    r1, _ = build(tmp_path, [A, B], None, "1", monkeypatch, keep)
    r2, p = build(tmp_path, [A], r1, "2", monkeypatch, keep)
    assert p["XX-1-00002"]["status"] == "confirmed" and release_gate.main(str(r2)) == 1
    many = [city(i, f"Town{chr(65 + i)}{chr(75 - i)}x{i * 7}", i % 9, i // 9) for i in range(1, 9)]
    (tmp_path / "m").mkdir()
    r1, _ = build(tmp_path / "m", many, None, "1", monkeypatch)
    r2, p = build(tmp_path / "m", many[:1], r1, "2", monkeypatch)
    assert len(p) == 8 and release_gate.main(str(r2)) == 1
