#!/usr/bin/env bash
# Rebuild every country from the newest open sources into releases/current.
# Usage: pipeline/refresh.sh VERSION OVERTURE_RELEASE [COUNTRIES...]
# Staff decisions in regions/ are re-applied; IDs come from releases/current/id_registry_<CC>.csv.
set -euo pipefail
VERSION="$1"; OVERTURE="$2"; shift 2
COUNTRIES="${*:-GH NG CI TG BJ BF SN KE ZA}"
WORK="${WORK:-$(mktemp -d)}"; mkdir -p "$WORK"
cp -r releases/current "$WORK/previous"
for CC in $COUNTRIES; do
  rm -rf releases/current/"$CC"-* releases/current/id_registry_"$CC".csv releases/current/RELEASE-"$CC".md
  python pipeline/fetch_sources.py --country "$CC" --overture-release "$OVERTURE" --data "$WORK/data/$CC"
  REG=""
  [ -f "$WORK/previous/id_registry_$CC.csv" ] && REG="--registry $WORK/previous/id_registry_$CC.csv"
  python pipeline/build_draft.py --country "$CC" --data "$WORK/data/$CC" --region all $REG --previous "$WORK/previous" --decisions regions --out "$WORK/build/$CC" > /dev/null
  python pipeline/make_release.py --build "$WORK/build/$CC" --version "$VERSION" --dir-name current \
      --notes-name "RELEASE-$CC.md" --previous "$WORK/previous" --out releases > /dev/null
done
# The region table, the old IDs, and one file per country. VERSION is shared, so all are always rebuilt.
python pipeline/make_tables.py --release releases/current --previous "$WORK/previous"
python pipeline/make_plugin_pack.py --release releases/current
python pipeline/release_gate.py releases/current
