#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fetch modern & historical Chinese county-level coordinates from Wikidata SPARQL (CC0)
and fill any remaining gaps via zh.wikipedia batch coordinates API.

Outputs:
  data/wikidata_counties_raw.json
"""

import json
import os
import re
import time
from datetime import datetime, timezone

import requests
from opencc import OpenCC

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DS_PATH = os.path.join(ROOT, "data", "readshi_dataset.json")
OUT_PATH = os.path.join(ROOT, "data", "wikidata_counties_raw.json")

USER_AGENT = (
    "DushiFangyuJiyaoGIS/2.0 "
    "(https://github.com/akiasahi2008-hue/Dushi-Fangxing-Jiyao; academic historical GIS)"
)
SPARQL_URL = "https://query.wikidata.org/sparql"
ZHWIKI_API = "https://zh.wikipedia.org/w/api.php"

_S2T = OpenCC("s2t")
_T2S = OpenCC("t2s")


def parse_wkt_point(wkt: str):
    """Parse 'Point(116.4 39.9)' -> (lng, lat)."""
    m = re.match(r"Point\(\s*([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s*\)", wkt or "")
    if not m:
        return None, None
    return float(m.group(1)), float(m.group(2))


def run_sparql(query: str, retries: int = 3):
    for attempt in range(1, retries + 1):
        try:
            r = requests.post(
                SPARQL_URL,
                data={"query": query, "format": "json"},
                headers={"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"},
                timeout=60,
            )
            r.raise_for_status()
            return r.json().get("results", {}).get("bindings", [])
        except Exception as exc:
            print(f"  [SPARQL retry {attempt}/{retries}] {exc}")
            time.sleep(3.0 * attempt)
    raise RuntimeError("SPARQL query failed after retries")


def main():
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    candidates = []
    seen_qids = {}

    # 1. Modern China county-level divisions (county, district, county-level city, autonomous county)
    print("Query 1/3: Modern China county-level divisions (Wikidata SPARQL CC0)...")
    q1 = """
SELECT ?item ?labelZh ?labelHant ?coord WHERE {
  VALUES ?cls { wd:Q1289426 wd:Q1065118 wd:Q1137833 wd:Q4976993 }
  ?item wdt:P31 ?cls ;
        wdt:P17 wd:Q148 ;
        wdt:P625 ?coord .
  OPTIONAL { ?item rdfs:label ?labelZh . FILTER(LANG(?labelZh) = "zh") }
  OPTIONAL { ?item rdfs:label ?labelHant . FILTER(LANG(?labelHant) = "zh-hant") }
}
"""
    rows1 = run_sparql(q1)
    print(f"  got {len(rows1)} rows")
    for row in rows1:
        qid = row["item"]["value"].rsplit("/", 1)[-1]
        lng, lat = parse_wkt_point(row.get("coord", {}).get("value", ""))
        if lng is None or not (96.0 <= lng <= 130.0 and 18.0 <= lat <= 46.0):
            continue
        lzh = row.get("labelZh", {}).get("value", "")
        lhant = row.get("labelHant", {}).get("value", "")
        rec = {
            "source": "wikidata_modern",
            "qid": qid,
            "label": lhant or lzh,
            "labels": sorted({x for x in (lzh, lhant) if x}),
            "lng": round(lng, 5),
            "lat": round(lat, 5),
        }
        if qid not in seen_qids:
            seen_qids[qid] = rec
            candidates.append(rec)

    time.sleep(1.5)

    # 2. Chinese historical counties (Ming/Qing/PRC) & Chinese towns (Q379817 / Q1315840 / Q30682555)
    print("Query 2/3: Historical counties & towns in China (Wikidata SPARQL CC0)...")
    q2 = """
SELECT ?item ?labelZh ?labelHant ?coord WHERE {
  VALUES ?cls { wd:Q1315840 wd:Q30682555 wd:Q379817 wd:Q15284 wd:Q646793 }
  VALUES ?country { wd:Q148 wd:Q9903 wd:Q8733 }
  ?item wdt:P31 ?cls ;
        wdt:P17 ?country ;
        wdt:P625 ?coord .
  OPTIONAL { ?item rdfs:label ?labelZh . FILTER(LANG(?labelZh) = "zh") }
  OPTIONAL { ?item rdfs:label ?labelHant . FILTER(LANG(?labelHant) = "zh-hant") }
}
LIMIT 6000
"""
    try:
        rows2 = run_sparql(q2)
        print(f"  got {len(rows2)} rows")
        for row in rows2:
            qid = row["item"]["value"].rsplit("/", 1)[-1]
            lng, lat = parse_wkt_point(row.get("coord", {}).get("value", ""))
            if lng is None or not (96.0 <= lng <= 130.0 and 18.0 <= lat <= 46.0):
                continue
            lzh = row.get("labelZh", {}).get("value", "")
            lhant = row.get("labelHant", {}).get("value", "")
            if qid not in seen_qids:
                rec = {
                    "source": "wikidata_hist_town",
                    "qid": qid,
                    "label": lhant or lzh,
                    "labels": sorted({x for x in (lzh, lhant) if x}),
                    "lng": round(lng, 5),
                    "lat": round(lat, 5),
                }
                seen_qids[qid] = rec
                candidates.append(rec)
    except Exception as exc:
        print(f"  [WARN] Query 2 skipped: {exc}")

    # Collect stems already covered by Wikidata
    def stem(s: str) -> str:
        t = _S2T.convert(s or "").strip()
        for suf in ("自治縣", "特別區", "市轄區", "縣", "區", "市", "鎮", "鄉", "州"):
            if len(t) > len(suf) and t.endswith(suf):
                return t[:-len(suf)]
        return t

    covered_stems = set()
    for c in candidates:
        for lb in c["labels"]:
            covered_stems.add(stem(lb))

    # Find missing county stems from readshi_dataset.json
    with open(DS_PATH, "r", encoding="utf-8") as f:
        ds = json.load(f)
    missing_names = set()
    for p in ds["provinces"]:
        for u in p["states"]:
            for c in u.get("counties", []):
                if c.get("is_fuguo"):
                    continue
                cn = c["name"]
                if stem(cn) not in covered_stems:
                    missing_names.add(cn)

    print(f"Query 3/3: Complementing {len(missing_names)} missing county names via zh.wikipedia batch API...")
    titles_to_query = []
    for cn in sorted(missing_names):
        base = cn[:-1] if cn.endswith("縣") else cn
        base_s = _T2S.convert(base)
        for suf in ("县", "区", "市", "镇"):
            titles_to_query.append(base_s + suf)
    titles_to_query = sorted(set(titles_to_query))

    wiki_added = 0
    for i in range(0, len(titles_to_query), 50):
        batch = titles_to_query[i:i + 50]
        try:
            r = requests.get(
                ZHWIKI_API,
                params={
                    "action": "query",
                    "prop": "coordinates",
                    "titles": "|".join(batch),
                    "redirects": "1",
                    "format": "json",
                    "formatversion": "2",
                },
                headers={"User-Agent": USER_AGENT},
                timeout=25,
            )
            if r.status_code == 200:
                for pg in r.json().get("query", {}).get("pages", []):
                    if pg.get("missing"):
                        continue
                    coords = pg.get("coordinates")
                    if not coords:
                        continue
                    lat = coords[0].get("lat")
                    lng = coords[0].get("lon")
                    if lng is None or lat is None or not (96.0 <= lng <= 130.0 and 18.0 <= lat <= 46.0):
                        continue
                    title = pg.get("title", "")
                    title_hant = _S2T.convert(title)
                    # Strip disambiguation suffix e.g. (河北省)
                    clean_t = re.sub(r"\s*[（(].*?[）)]$", "", title_hant)
                    candidates.append({
                        "source": "zhwiki_coords",
                        "qid": None,
                        "wiki_title": title,
                        "label": clean_t,
                        "labels": sorted({title, title_hant, clean_t}),
                        "lng": round(float(lng), 5),
                        "lat": round(float(lat), 5),
                    })
                    wiki_added += 1
        except Exception as exc:
            print(f"  [WARN] zhwiki batch {i} error: {exc}")
        time.sleep(0.5)
    print(f"  added {wiki_added} zh.wikipedia coordinate entries")

    # 3. Extra pass: Wikidata altLabel/exact lookup for any still-missing historical names via SPARQL VALUES
    covered_stems = set()
    for c in candidates:
        for lb in c["labels"]:
            covered_stems.add(stem(lb))
    still_missing = sorted(cn for cn in missing_names if stem(cn) not in covered_stems)
    print(f"Query 4/4: Wikidata label/town search for {len(still_missing)} still-missing names...")
    extra_wd = 0
    for i in range(0, len(still_missing), 40):
        chunk = still_missing[i:i + 40]
        lit_list = []
        for cn in chunk:
            b_hant = cn[:-1] if cn.endswith("縣") else cn
            b_simp = _T2S.convert(b_hant)
            for v in {b_hant + "縣", b_simp + "县", b_hant + "鎮", b_simp + "镇", b_hant + "區", b_simp + "区", b_hant + "市", b_simp + "市"}:
                lit_list.append(f'"{v}"@zh')
                lit_list.append(f'"{v}"@zh-hant')
        vals = " ".join(lit_list[:200])
        q_ex = f"""
SELECT DISTINCT ?item ?label ?coord WHERE {{
  VALUES ?label {{ {vals} }}
  ?item rdfs:label ?label ;
        wdt:P17 wd:Q148 ;
        wdt:P625 ?coord .
}}
"""
        try:
            rows = run_sparql(q_ex, retries=2)
            for row in rows:
                qid = row["item"]["value"].rsplit("/", 1)[-1]
                lng, lat = parse_wkt_point(row.get("coord", {}).get("value", ""))
                if lng is None or not (96.0 <= lng <= 130.0 and 18.0 <= lat <= 46.0):
                    continue
                lb = row.get("label", {}).get("value", "")
                lb_h = _S2T.convert(lb)
                key = f"{qid}|{lb}"
                if qid not in seen_qids:
                    rec = {
                        "source": "wikidata_fallback",
                        "qid": qid,
                        "label": lb_h,
                        "labels": sorted({lb, lb_h}),
                        "lng": round(lng, 5),
                        "lat": round(lat, 5),
                    }
                    seen_qids[qid] = rec
                    candidates.append(rec)
                    extra_wd += 1
        except Exception as exc:
            print(f"  [WARN] fallback batch {i}: {exc}")
        time.sleep(1.2)
    print(f"  added {extra_wd} Wikidata fallback entries")

    payload = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "sources": [
            "Wikidata SPARQL (CC0 1.0): modern & historical Chinese administrative divisions",
            "zh.wikipedia.org coordinates API (CC BY-SA 4.0): gap complement",
        ],
        "count": len(candidates),
        "candidates": candidates,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Saved {OUT_PATH} ({len(candidates)} candidate places)")


if __name__ == "__main__":
    main()
