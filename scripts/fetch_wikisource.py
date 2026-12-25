#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fetch 『讀史方輿紀要』 TOC and volumes 10–123 from Chinese Wikisource
using MediaWiki batch revisions API (up to 50 pages per request) to avoid HTTP 429.
Saves output to data/wikisource_raw.json.
"""

import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(ROOT, "data", "wikisource_raw.json")
API_URL = "https://zh.wikisource.org/w/api.php"
USER_AGENT = (
    "DushiFangyuJiyaoGIS/2.0 "
    "(https://github.com/akiasahi2008-hue/Dushi-Fangxing-Jiyao; academic historical GIS)"
)

ZH_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def zh_to_int(s: str):
    """Parse Chinese numeral like 十, 十一, 二十九, 一百, 一百一, 一百十, 一百二十三."""
    s = s.strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    total = 0
    num = 0
    for ch in s:
        if ch in ZH_DIGITS:
            num = ZH_DIGITS[ch]
        elif ch == "十":
            total += (num if num != 0 else 1) * 10
            num = 0
        elif ch == "百":
            total += (num if num != 0 else 1) * 100
            num = 0
        else:
            return None
    total += num
    return total


def api_get_revisions(titles, retries=4):
    """Batch-fetch wikitext + revid + timestamp for up to 50 titles."""
    params = urllib.parse.urlencode({
        "action": "query",
        "prop": "revisions",
        "rvprop": "content|ids|timestamp",
        "rvslots": "main",
        "titles": "|".join(titles),
        "redirects": "1",
        "format": "json",
        "formatversion": "2",
    })
    url = f"{API_URL}?{params}"
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_err = exc
            wait = 2.5 * attempt
            print(f"  [retry {attempt}/{retries}] {exc}; sleeping {wait}s...", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError(f"Failed to fetch batch after {retries} attempts: {last_err}")


def extract_toc_volumes(toc_wikitext: str):
    """Extract volume number -> {vol, vol_zh, page_title, toc_line} for vols 10..123."""
    vols = {}
    pat = re.compile(r"^\*\*\s*\[\[/([^|\]]+)\|([^\]]+)\]\]\s*(.*)$")
    for line in toc_wikitext.splitlines():
        m = pat.match(line.strip())
        if not m:
            continue
        raw_sub = m.group(1).strip()
        disp = m.group(2).strip()
        rest = m.group(3).strip()
        if not raw_sub.startswith("卷"):
            continue
        vol_zh = raw_sub[1:].strip()
        vol_num = zh_to_int(vol_zh)
        if vol_num is None:
            continue
        if 10 <= vol_num <= 123:
            page_title = f"讀史方輿紀要/{raw_sub}"
            vols[vol_num] = {
                "vol": vol_num,
                "vol_zh": vol_zh,
                "page_title": page_title,
                "toc_label": disp,
                "toc_rest": rest,
            }
    return vols


def main():
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    print("Fetching TOC page: 讀史方輿紀要 ...")
    toc_res = api_get_revisions(["讀史方輿紀要"])
    toc_page = toc_res["query"]["pages"][0]
    if toc_page.get("missing"):
        raise RuntimeError("TOC page 讀史方輿紀要 is missing!")
    toc_rev = toc_page["revisions"][0]
    toc_wikitext = toc_rev["slots"]["main"]["content"]
    toc_revid = toc_rev["revid"]
    toc_ts = toc_rev["timestamp"]
    print(f"  TOC fetched: revid={toc_revid}, timestamp={toc_ts}, len={len(toc_wikitext)}")

    toc_vols = extract_toc_volumes(toc_wikitext)
    expected = set(range(10, 124))
    missing_from_toc = sorted(expected - set(toc_vols.keys()))
    if missing_from_toc:
        raise RuntimeError(f"Missing volumes in TOC: {missing_from_toc}")
    print(f"  Found all {len(toc_vols)} volume entries in TOC (10..123).")

    # Batch fetch in chunks of 40 (well under 50 limit)
    vol_nums = sorted(toc_vols.keys())
    chunks = [vol_nums[i:i + 40] for i in range(0, len(vol_nums), 40)]

    volumes_out = {}
    for ci, chunk in enumerate(chunks, 1):
        time.sleep(1.5)
        req_titles = [toc_vols[v]["page_title"] for v in chunk]
        print(f"Fetching batch {ci}/{len(chunks)}: vols {chunk[0]}..{chunk[-1]} ({len(chunk)} pages)...")
        res = api_get_revisions(req_titles)
        q = res["query"]

        # Map redirect targets back to requested titles
        norm_map = {item["from"]: item["to"] for item in q.get("normalized", [])}
        redir_map = {item["from"]: item["to"] for item in q.get("redirects", [])}
        pages_by_title = {p["title"]: p for p in q["pages"]}

        for v in chunk:
            meta = toc_vols[v]
            t = meta["page_title"]
            t_resolved = norm_map.get(t, t)
            t_resolved = redir_map.get(t_resolved, t_resolved)
            pg = pages_by_title.get(t_resolved)
            if not pg or pg.get("missing"):
                raise RuntimeError(f"Missing Wikisource page for vol {v}: {t} (resolved: {t_resolved})")
            revs = pg.get("revisions")
            if not revs:
                raise RuntimeError(f"No revisions returned for vol {v}: {t_resolved}")
            rev = revs[0]
            wt = rev["slots"]["main"]["content"]
            volumes_out[str(v)] = {
                "vol": v,
                "vol_zh": meta["vol_zh"],
                "page_title": pg["title"],
                "requested_title": t,
                "toc_label": meta["toc_label"],
                "toc_rest": meta["toc_rest"],
                "revid": rev["revid"],
                "timestamp": rev["timestamp"],
                "wikitext": wt,
            }
            if len(wt) < 100:
                print(f"  [WARN] vol {v} ({pg['title']}) has very short wikitext: {len(wt)} chars")

    missing_final = [v for v in range(10, 124) if str(v) not in volumes_out]
    if missing_final:
        raise RuntimeError(f"Missing fetched volumes: {missing_final}")

    payload = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source_url": "https://zh.wikisource.org/wiki/讀史方輿紀要",
        "toc_revid": toc_revid,
        "toc_timestamp": toc_ts,
        "toc_wikitext": toc_wikitext,
        "volume_count": len(volumes_out),
        "volumes": volumes_out,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    size_mb = os.path.getsize(OUT_PATH) / (1024 * 1024)
    print(f"Saved {OUT_PATH} ({len(volumes_out)} volumes, {size_mb:.2f} MB).")


if __name__ == "__main__":
    main()
