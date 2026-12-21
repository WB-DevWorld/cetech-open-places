"""Download the open sources for one country into a data folder.

  GeoNames country dump        https://download.geonames.org/export/dump/{CC}.zip            CC BY 4.0
  Overture divisions (OSM)     s3://overturemaps-us-west-2/release/{release}/theme=divisions  ODbL 1.0 / CC BY 4.0
  dr5hn cities                 github.com/dr5hn/countries-states-cities-database releases     ODbL 1.0

Usage: python fetch_sources.py --country GH --overture-release 2026-12-16.0 --data DIR
"""
import argparse, gzip, io, json, os, urllib.request, zipfile
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as fs
import pyarrow.parquet as pq


def get(url):
    with urllib.request.urlopen(url, timeout=300) as r:
        return r.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--country", default="GH")
    ap.add_argument("--overture-release", required=True)
    ap.add_argument("--data", required=True)
    a = ap.parse_args()
    cc = a.country.upper()
    os.makedirs(os.path.join(a.data, "geonames"), exist_ok=True)
    os.makedirs(os.path.join(a.data, "dr5hn"), exist_ok=True)

    z = zipfile.ZipFile(io.BytesIO(get(f"https://download.geonames.org/export/dump/{cc}.zip")))
    z.extract(f"{cc}.txt", os.path.join(a.data, "geonames"))
    for f in ("admin1CodesASCII.txt", "admin2Codes.txt"):
        open(os.path.join(a.data, "geonames", f), "wb").write(get(f"https://download.geonames.org/export/dump/{f}"))

    cities = json.loads(gzip.decompress(get(
        "https://github.com/dr5hn/countries-states-cities-database/releases/latest/download/json-cities.json.gz")))
    json.dump([c for c in cities if c.get("country_code") == cc],
              open(os.path.join(a.data, "dr5hn", f"{cc.lower()}_cities.json"), "w", encoding="utf-8"))

    s3 = fs.S3FileSystem(anonymous=True, region="us-west-2")
    for t in ("division", "division_area"):
        d = ds.dataset(f"overturemaps-us-west-2/release/{a.overture_release}/theme=divisions/type={t}/",
                       filesystem=s3, format="parquet")
        pq.write_table(d.to_table(filter=pc.field("country") == cc),
                       os.path.join(a.data, f"ov_{cc.lower()}_{t}.parquet"))
    print("done", a.data)


if __name__ == "__main__":
    main()
