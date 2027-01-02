# CETECH open places

An open, cleaned list of places for delivery: countries, regions, districts, towns,
suburbs and neighbourhoods, starting with Ghana (Greater Accra first). Built from open
sources, checked by CETECH staff, and published so other sellers can use it.

Status: **release 2027-01-02.3**, in `releases/current/`. Releases are named by build date from now on; the two builds of 21 December 2026 were labelled 2027.01 and 2027.02. 197,976 places in 9 countries:

| Country | Places | Review |
|---|---|---|
| Ghana (16 regions) | 21,486 | 478 confirmed by CETECH staff, almost all in Greater Accra; 5,013 backed by a public record or the owner's approval |
| Nigeria | 73,567 | 14,492 backed by an official record; 417 doubled records joined, 168 pairs still open |
| South Africa (9 provinces) | 19,496 | 4,830 backed by an official record; new on 2 January 2027 |
| Senegal | 16,609 | open-source draft |
| Benin | 15,871 | open-source draft |
| Burkina Faso | 15,811 | open-source draft |
| Kenya (47 counties) | 15,373 | 4,113 backed by an official record; new on 2 January 2027 |
| Côte d'Ivoire | 14,510 | open-source draft (Abidjan and Yamoussoukro have no district boundaries in open data) |
| Togo | 5,253 | open-source draft |

Only Ghana has places that a person checked. In Nigeria, Kenya and South Africa "supported" means that an official
list has the same name in the same area. It doesn't prove the position, and nobody who knows the country has looked.

| Status | Meaning | Shown at checkout by default |
|---|---|---|
| confirmed | Checked by CETECH staff | yes |
| supported | A named public record (e.g. a polling station or assembly document) backs it, or the CETECH owner approved it; no staff check yet (`confirmed_by` says which) | yes |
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
| Missing areas, 2 January 2027 | Named residential areas of OpenStreetMap; settlements of Wikidata; the middle of businesses whose address names the area (Overture places) | ODbL 1.0, CC0, CDLA-Permissive 2.0 |
| Confirmations, fixes, missing places | CETECH staff and riders | ODbL 1.0 |
| A few points for staff-added places | Open Admin Data | CC BY 4.0 |
| Evidence keys (not data) | Nigeria: INEC wards and polling units. Kenya: the 2019 census (KNBS) and the wards and polling stations of the IEBC. South Africa: the postcode list of the Post Office. Ghana: Electoral Commission polling stations, Ministry of Finance assembly register and budgets, district plans | cited in `regions/*/references.csv` |

Never used as a data source: Google Maps/Places (its terms forbid storing it),
classifieds sites or other closed lists (their names are at most a private checklist
that staff verify independently), MaxMind GeoLite2 (IP lookup, only a runtime hint for a
shopper's country).

## Files

`releases/current/` (see `VERSION` and `RELEASE-<country>.md`). Earlier releases are in the git history
(2027.01: commit a2ae15a).

- `id_registry_<CC>.csv`: every source ID mapped to its `place_id`, one file per country
- `<region>/places.csv`, `places.json`: one row per place (`place_id`, name, aliases, kind, district, coordinates,
  status, `merged_into`, `linked_id`, `pin_check`, evidence keys, source IDs, licences)
- `<region>/districts.csv`, `possible_duplicates.csv` (`listed_apart_by` names a source that has both, so they are two places), `stats.json`
- `<region>/changes.csv`: what changed since the previous release
- `packs/<CC>.zip`: each country's list as one file. The CETECH WooCommerce Delivery Engine installs `GH.zip`. The
  files of the other countries hold no place that a person confirmed
- `regions.csv`: the code and name of every region, also old ones that must stay readable, such as Brong-Ahafo
- `old_ids.csv`: every ID that is no longer offered, with the ID to use now. It is empty where no place takes over

How to keep a place on an order or an address: [docs/ADDRESS-RULES.md](docs/ADDRESS-RULES.md).

The Ghana pack holds confirmed, supported, draft and needs_check places, each with its status. Drafts are in it
because Tema and many other towns are still drafts, and Tamale, Ho, Sunyani and Wa still have an open question; a shop
without them would be of no use. The columns are described in `pipeline/make_plugin_pack.py`. The last one, new on 31 December 2026, is the town above an area, such as
Accra for Osu. It is empty where nobody has checked it. New columns only ever come at the end.

`regions/<region>/` holds what people decided, applied on every build so no answer is lost:
`decisions.csv` (staff answers), `aliases.csv`, `placement.csv` (staff put a place in a region or district the boundaries disagree with), `additions.csv` (places staff added, and missing places found in open data, signed "Source comparison (not staff-checked)"),
`towns.csv` (the town above an area, as people checked it),
`research.csv` (documentary checks: aliases, evidence keys, pin advice; it never overrides staff
and never confirms a place on its own; a place named in a current official document in its own assembly
becomes `supported`, district or boundary questions become `needs_check`), `references.csv` (what the evidence
keys point to; `regions/references.csv` is the national list),
`proposed.csv` (candidates waiting for a staff yes; not in the release), `review_notes.csv`.

`regions/regions.csv` is where region names are kept. A changed spelling is announced before it happens.
Burkina Faso went from 13 to 17 regions, with new names, in July 2025; our list still has the 13 old ones.

## Automatic updates

- **tests** (every push and PR): unit tests, plus a check that every release file parses and all IDs are unique.
- **monthly refresh** (25th of each month, or run by hand): fetches the newest Overture, GeoNames and dr5hn data,
  rebuilds every country, re-applies `regions/`, runs the tests and opens a pull request. It merges on its own
  only when `pipeline/release_gate.py` passes: IDs unique, no checked place gone from the sources, and under 5% renames or
  region moves per region. Anything else waits for a person.
- **A place that leaves the map sources is kept.** `left_sources` in `places.csv` holds the release in which that was
  first seen, and a draft becomes `needs_check`. `linked_id` names the
  place that has its source record now, if there is one; often the two are the same. Staff then decide in `decisions.csv`: keep, merge, or not a real place.

## Pipeline

```
pip install -r requirements.txt
python pipeline/fetch_sources.py --country GH --overture-release 2026-12-16.0 --data data/GH
pipeline/refresh.sh 2027-01-25 2027-01-21.0            # all countries, or list some: ... GH NG
# or step by step for one country:
python pipeline/build_draft.py --country GH --data data/ --region all \
    --registry releases/current/id_registry_GH.csv --decisions regions/ --out out/GH
python pipeline/make_release.py --build out/GH --version 2027.03 --dir-name current \
    --notes-name RELEASE-GH.md --previous releases/current --out releases/
python pipeline/make_tables.py --release releases/current --previous OLD_RELEASE_FOLDER   # regions.csv, old_ids.csv
python pipeline/make_plugin_pack.py --release releases/current   # packs/<CC>.zip, after every release
python pipeline/make_review_sheet.py --draft out/GH-AH --xlsx out/ashanti-review.xlsx

# when a review sheet comes back (one or more copies):
python pipeline/import_review_sheet.py --region GH-AH --out regions/ --private-names \
    --staff Name1,Name2 --sheet sheet-1.xlsx --sheet sheet-2.xlsx
# research workbook with a 'Reviewed places' tab:
python pipeline/import_research.py --workbook research.xlsx --region GH-AH --out regions/
# national research register (all regions at once, one CSV):
python pipeline/import_national_research.py --master National_Location_Master.csv --out regions/ \
    --skip GH-AA --references National_Research_References.csv
pytest -q
# optional: --checklist FILE (one name per line) in build_draft.py,
# and check_districts.py --checklist FILE.csv to compare a district list against open data
```

Doubles that the sources themselves settle are joined by `settle_doubles.py`. It writes its answers into
`regions/<region>/decisions.csv`, signed "Source comparison (not staff-checked)", so a person can overrule them:

```
python pipeline/settle_doubles.py --release releases/current --regions regions --countries NG KE ZA --date 2027-01-02 --keep-apart ID
```

It joins two records when one map has the place once and another map has it once, at a slightly different point in the
same district. It only joins places with the same display name. Two names for one place, such as Bauchi and Yakubu, are left to a person.

Official records are compared by `compare_records.py`:

```
python pipeline/compare_records.py --country NG --data data/NG --records records-NG.csv --texts texts-NG.csv \
    --release releases/current --regions regions --out out/ --date 2027-01-02
```

- It needs two more files per country in `data/`: `ov_land_use.parquet` and `ov_place.parquet` (Overture, named residential
  areas and businesses). The record files are made by hand from the official lists and are not published here.
- A name counts only in its own district, or near its own town. Names of common words, such as New Market, prove nothing.
- A missing official name gets a position from Wikidata, from the OpenStreetMap export of the UN's data site, or when 3 or
  more businesses close together have it in their address. Settlements of Wikidata that are nowhere near are added as drafts.
- `regions/district_names.csv` corrects districts that the map names wrongly (Katsina was "Muhammadu Dikko Stadium").

What the official lists have, and how much of it this list has (2 January 2027):

| Official list | Different names in it | In this list |
|---|---|---|
| Ghana: metropolitan, municipal and district assemblies | 261 | 261 |
| Nigeria: local government areas (INEC) | 774 | 773, without Bakassi, which the map doesn't draw |
| Nigeria: electoral wards (INEC; numbered wards of one name count once) | 7,576 | 3,906 |
| Kenya: counties / wards (IEBC) | 47 / 1,450 | 47 / 1,016 |
| Kenya: locations and sub-locations (2019 census) | 10,116 | 3,729 |
| South Africa: provinces / districts and metros | 9 / 52 | 9 / 52 |
| South Africa: postcode places (Post Office; extensions count once) | 10,889 | 4,978 |

Most names that are missing are villages or parts of a place that no open source gives a position for.

Kenya and South Africa (`BOUNDARY_ONLY`, `COUNT_NUMBERS` in `build_draft.py`):

- Kenya's districts are its sub-counties; South Africa's are its district and metropolitan municipalities.
- Wards (also South Africa's numbered electoral wards), locations and sub-locations are areas on a map, not places people name in an address, so they are left out. A Kenyan ward is in the list when an official record
  has its name as a place too.
- Numbers, single letters and Roman numerals must agree before similar names are joined: Extension 1 is not Extension 2.
  The older countries keep the older rule, because there it would give existing IDs another meaning.
- The names were compared with the Kenya and South Africa list that the Matlao team made. The neighbourhoods that no open
  source has wait in `regions/<region>/proposed.csv`.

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
