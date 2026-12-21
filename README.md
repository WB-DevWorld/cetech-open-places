# CETECH open places

An open, cleaned list of places for delivery: countries, regions, districts, towns,
suburbs and neighbourhoods, starting with Ghana (Greater Accra first). Built from open
sources, checked by CETECH staff, and published so other sellers can use it.

Status: **draft v0.1**, Greater Accra only, **not yet reviewed by staff**. Do not use it
for prices or checkout yet.

## What is in it

| Layer | Source | Licence |
|---|---|---|
| Countries, regions (ISO 3166-2, 16 regions) | dr5hn countries-states-cities | ODbL 1.0 |
| Districts (29 in Greater Accra) with boundaries | OpenStreetMap via Overture Maps divisions | ODbL 1.0 |
| Towns, suburbs, neighbourhoods | OpenStreetMap via Overture, GeoNames, dr5hn | ODbL 1.0, CC BY 4.0 |
| Confirmations, fixes, missing places | CETECH staff and riders | ODbL 1.0 |

Never used as a data source: Google Maps/Places (its terms forbid storing it),
classifieds sites or other closed lists (their names are at most a private checklist
that staff verify independently), MaxMind GeoLite2 (IP lookup, only a runtime hint for a
shopper's country).

## Files

`releases/draft-v0.1/GH-AA/`

- `places.csv`, `places.json`: one row per place (`place_id`, name, aliases, kind, district, coordinates, source IDs, licences, status)
- `districts.csv`: the 29 districts with Overture and OpenStreetMap IDs
- `id_registry.csv`: every source ID mapped to its `place_id`, so IDs never change between runs
- `possible_duplicates.csv`: same-name places a few km apart, kept separate for review
- `stats.json`: counts

## Pipeline

```
pip install -r requirements.txt
python pipeline/fetch_sources.py --country GH --overture-release 2026-12-16.0 --data data/
python pipeline/build_draft.py --data data/ --region GH-AA \
    --registry releases/draft-v0.1/GH-AA/id_registry.csv --out out/GH-AA
python pipeline/make_review_sheet.py --draft out/GH-AA --xlsx out/greater-accra-review.xlsx
# optional: --checklist FILE (one name per line) in build_draft.py,
# and check_districts.py --checklist FILE.csv to compare a district list against open data
```

Merge rules (`build_draft.py`):

- Same name (ignoring case, accents, spaces and words like "Estate", "Area") within 2.5 km: one place.
- Similar spelling (score 88+) within 1.5 km: one place, flagged for staff (e.g. "Bubiashie" into "Bubuashie").
- North/South/East/West/Old/New must agree, so Kokomlemle East and West stay apart.
- Same name 2.5 to 6 km apart: kept apart, listed as a possible duplicate.
- Display name: OpenStreetMap first (local mappers), then GeoNames, then dr5hn. Every other spelling is kept as an alias.
- District: the district boundary the point falls in; points up to 3 km outside get the nearest district and a warning.
- `place_id` (e.g. `GH-AA-00264`) is stored against every source ID, so a re-run or a rename never changes it.
  A place used by a zone or an order is never deleted, only retired or merged.

## Licence

Data: Open Database License 1.0, see [LICENSE-DATA.md](LICENSE-DATA.md) for attribution.
Code: MIT, see [LICENSE](LICENSE).
