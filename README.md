# CETECH open places

An open, cleaned list of places for delivery: countries, regions, districts, towns,
suburbs and neighbourhoods, starting with Ghana (Greater Accra first). Built from open
sources, checked by CETECH staff, and published so other sellers can use it.

Status: **release 2027.01**. All 16 regions of Ghana, 21,254 places. Greater Accra has been
reviewed by CETECH staff (443 confirmed) and checked against public records (142 supported).
The other 15 regions are open-source drafts awaiting staff review.

| Status | Meaning | Shown at checkout by default |
|---|---|---|
| confirmed | Checked by CETECH staff | yes |
| supported | A named public record (e.g. a polling station or assembly document) backs it; no staff check yet | yes |
| draft | From open map sources only | no |
| needs_check | A question is open (district, pin, which of two places) | no |
| merged | Same as another place: use `merged_into` | no (its name is an alias of that place) |
| rejected | Not a real place | no |

Every `place_id` ever issued stays valid, so old orders never break. The ID prefix only says
where an ID was first given: 67 places first listed in Greater Accra now sit in Volta, Eastern
or Central and keep their `GH-AA-` IDs.

## What is in it

| Layer | Source | Licence |
|---|---|---|
| Countries, regions (ISO 3166-2, 16 regions) | dr5hn countries-states-cities | ODbL 1.0 |
| Districts (29 in Greater Accra) with boundaries | OpenStreetMap via Overture Maps divisions | ODbL 1.0 |
| Towns, suburbs, neighbourhoods | OpenStreetMap via Overture, GeoNames, dr5hn | ODbL 1.0, CC BY 4.0 |
| Confirmations, fixes, missing places | CETECH staff and riders | ODbL 1.0 |
| A few points for staff-added places | Open Admin Data | CC BY 4.0 |
| Evidence keys (not data) | Electoral Commission polling stations, Ministry of Finance assembly register and budgets, district plans | cited in `regions/*/references.csv` |

Never used as a data source: Google Maps/Places (its terms forbid storing it),
classifieds sites or other closed lists (their names are at most a private checklist
that staff verify independently), MaxMind GeoLite2 (IP lookup, only a runtime hint for a
shopper's country).

## Files

`releases/2027.01/` (see its `RELEASE.md`)

- `id_registry.csv`: every source ID mapped to its `place_id`, for the whole country
- `<region>/places.csv`, `places.json`: one row per place (`place_id`, name, aliases, kind, district, coordinates,
  status, `merged_into`, `linked_id`, `pin_check`, evidence keys, source IDs, licences)
- `<region>/districts.csv`, `possible_duplicates.csv`, `stats.json`
- `<region>/changes.csv`: what changed since the previous release

`regions/<region>/` holds what people decided, applied on every build so no answer is lost:
`decisions.csv` (staff answers), `aliases.csv`, `additions.csv` (places staff added),
`research.csv` (documentary checks: aliases, evidence keys, pin advice; it never overrides staff
and never confirms a place on its own), `references.csv` (what the evidence keys point to),
`proposed.csv` (candidates waiting for a staff yes; not in the release), `review_notes.csv`.

`releases/draft-v0.1/` is the first Greater Accra draft, kept for history.

## Pipeline

```
pip install -r requirements.txt
python pipeline/fetch_sources.py --country GH --overture-release 2026-12-16.0 --data data/
python pipeline/build_draft.py --data data/ --region all \
    --registry releases/2027.01/id_registry.csv --decisions regions/ --out out/
python pipeline/make_release.py --build out/ --version 2027.02 --previous releases/2027.01 --out releases/
python pipeline/make_review_sheet.py --draft out/GH-AH --xlsx out/ashanti-review.xlsx

# when a review sheet comes back (one or more copies):
python pipeline/import_review_sheet.py --region GH-AH --out regions/ --private-names \
    --staff Name1,Name2 --sheet sheet-1.xlsx --sheet sheet-2.xlsx
# research workbook with a 'Reviewed places' tab:
python pipeline/import_research.py --workbook research.xlsx --region GH-AH --out regions/
pytest -q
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
