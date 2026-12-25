#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build verified county-level points layer (`js/county_points_data.js`) for all 1,171 Ming counties
(direct under fu + under sub-prefectures/州配下).

Combines:
  - data/readshi_dataset.json (all 1,171 counties)
  - data/wikisource_raw.json (relative direction/li from opening county lines)
  - data/wikidata_counties_raw.json (Wikidata CC0 + zh.wikipedia coords)

Strict anti-guessing policy:
  - Spatial guard: candidates > 260 km from parent fu are REJECTED (prevents same-name misplacement).
  - Unresolved counties emit lng: null, lat: null, coords_verified: false, needs_verification: true.

Outputs:
  - js/county_points_data.js
  - data/county_audit_report.json
"""

import json
import math
import os
import re
from datetime import datetime, timezone

from opencc import OpenCC

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DS_PATH = os.path.join(ROOT, "data", "readshi_dataset.json")
RAW_PATH = os.path.join(ROOT, "data", "wikisource_raw.json")
WD_PATH = os.path.join(ROOT, "data", "wikidata_counties_raw.json")
OUT_JS = os.path.join(ROOT, "js", "county_points_data.js")
OUT_AUDIT = os.path.join(ROOT, "data", "county_audit_report.json")

_S2T = OpenCC("s2t")

VARIANT_MAP = str.maketrans({
    "鎭": "鎮", "衞": "衛", "兖": "兗", "眞": "真", "甯": "寧",
    "臯": "皋", "户": "戶", "戸": "戶", "裡": "里", "裏": "里",
    "臺": "台", "禄": "祿", "爲": "為", "凉": "涼", "黃": "黃",
    "黄": "黃", "吳": "吳", "吴": "吳", "廣": "廣", "广": "廣",
    "歸": "歸", "衛": "衛", "卫": "衛", "縣": "縣", "县": "縣",
    "陝": "陝", "陕": "陝", "敍": "敘", "叙": "敘", "澂": "澂",
    "澄": "澂", "順": "順", "顺": "順", "應": "應", "应": "應",
    "間": "間", "间": "間", "萬": "萬", "万": "萬", "雲": "雲",
    "云": "雲", "貴": "貴", "贵": "貴", "龍": "龍", "龙": "龍",
    "臨": "臨", "临": "臨", "鳳": "鳳", "凤": "鳳", "慶": "慶",
    "庆": "慶", "陽": "陽", "阳": "陽", "懷": "懷", "怀": "懷",
    "澤": "澤", "泽": "澤", "遼": "遼", "辽": "遼", "風": "風",
    "槁": "藁", "甯": "寧", "崞": "崞", "漷": "漷",
})

# Known Ming-to-modern county-name synonyms (ONLY unambiguous exact historical renames / typos in Wikisource)
MING_COUNTY_SYNONYMS = {
    "風陽縣": ["鳳陽縣"],  # typo in OV19
    "槁城縣": ["藁城縣"],  # typo in OV10
    "慶都縣": ["望都縣"],
    "定興縣": ["定興縣"],
    "新安縣": ["安新縣"],
    "新城縣": ["高碑店市"],
    "完縣": ["順平縣"],
    "束鹿縣": ["辛集市"],
    "任縣": ["任澤區"],
    "唐山縣": ["隆堯縣"],
    "隆平縣": ["隆堯縣"],
    "江浦縣": ["浦口區"],
    "永寧縣": ["永寧鎮"],
    "漷縣": ["漷縣鎮"],
    "良鄉縣": ["良鄉地區"],
    "東安縣": ["廊坊市"],
    "大甯縣": ["大寧縣"],
    "嵫陽縣": ["滋陽縣", "兗州區"],
    "嶧縣": ["嶧城區"],
    "丘縣": ["邱縣"],
    "如臯縣": ["如皋縣"],
    "靈臺縣": ["靈台縣"],
    "蒲台縣": ["蒲臺縣"],
    "真定縣": ["正定縣"],
    "真寧縣": ["正寧縣"],
    "懷寧縣": ["安慶市"],
    "會稽縣": ["紹興市", "越城區"],
    "山陰縣": ["山陰縣", "紹興市"],
    "錢塘縣": ["杭州市"],
    "仁和縣": ["杭州市"],
    "長洲縣": ["蘇州市"],
    "吳縣": ["蘇州市"],
    "上海縣": ["上海市"],
    "大興縣": ["大興區"],
    "宛平縣": ["北京市"],
    "巴縣": ["巴南區", "重慶市"],
    "江夏縣": ["武昌區"],
    "漢陽縣": ["漢陽區"],
    "善化縣": ["長沙市"],
    "長沙縣": ["長沙市"],
    "閩縣": ["福州市"],
    "侯官縣": ["福州市"],
    "番禺縣": ["番禺區", "廣州市"],
    "南海縣": ["南海區", "佛山市"],
    "東莞縣": ["東莞市"],
    "香山縣": ["中山市"],
    "昆明縣": ["昆明市"],
    "新貴縣": ["貴陽市"],
    "貴定縣": ["貴定縣"],
    "上元縣": ["南京市"],
    "江寧縣": ["江寧區", "南京市"],
    "歷城縣": ["歷城區", "濟南市"],
    "開封縣": ["開封市"],
    "祥符縣": ["開封市"],
    "洛陽縣": ["洛陽市"],
    "長安縣": ["長安區", "西安市"],
    "咸寧縣": ["西安市"],
    "成都縣": ["成都市"],
    "華陽縣": ["成都市"],
    "陽曲縣": ["陽曲縣", "太原市"],
    "臨汾縣": ["臨汾市"],
    "南昌縣": ["南昌縣", "南昌市"],
    "新建縣": ["新建區", "南昌市"],
}

DIR_ANGLE = {"北": 0, "東北": 45, "東": 90, "東南": 135, "南": 180, "西南": 225, "西": 270, "西北": 315}
LI_TO_KM = 0.576
MAX_RADIUS_KM = 260.0

ZH_D = {"零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
ZH_U = {"十": 10, "百": 100, "千": 1000}


def norm_str(s: str) -> str:
    if not s:
        return ""
    t = _S2T.convert(s).translate(VARIANT_MAP)
    return re.sub(r"[\s　・‧•·,，。；;、()（）\[\]「」『』《》\-—]", "", t)


def stem(s: str) -> str:
    t = norm_str(s)
    # Strip trailing modern/historical administrative suffixes
    for suf in ("各族自治縣", "自治縣", "特別區", "市轄區", "新區", "縣", "區", "市", "鎮", "鄉", "州"):
        if len(t) > len(suf) and t.endswith(suf):
            return t[:-len(suf)]
    return t


def parse_zh_num_small(s: str):
    if not s:
        return None
    s = s.replace("有", "零").replace("又", "零").replace("廿", "二十").replace("卅", "三十").replace("两", "兩")
    if s.isdigit():
        return int(s)
    if not re.fullmatch(r"[零〇一二兩三四五六七八九十百千]+", s):
        return None
    total = 0
    num = None
    last_unit = 10000
    saw_zero = False
    for ch in s:
        if ch in ZH_D:
            if ZH_D[ch] == 0:
                num = 0
                saw_zero = True
            else:
                num = ZH_D[ch]
        elif ch in ZH_U:
            u = ZH_U[ch]
            val = 1 if (num is None or num == 0) else num
            total += val * u
            last_unit = u
            num = None
            saw_zero = False
    if num is not None and num != 0:
        if (not saw_zero) and last_unit >= 100 and len(s) >= 2 and s[-2] in ZH_U and s[-2] != "十":
            total += num * (last_unit // 10)
        else:
            total += num
    return total if total > 0 else None


def haversine_km(lng1, lat1, lng2, lat2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def bearing_deg(lng1, lat1, lng2, lat2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def angle_diff(a, b):
    d = abs(a - b) % 360
    return 360 - d if d > 180 else d


def extract_county_rel(county_name: str, vols: list, raw_data: dict):
    """
    Search parent unit's detail volume(s) for the county's opening line:
      e.g. `沙河縣，{{annotate|府南三十五里，...}}` or `三河縣，{{annotate|州東七十里...}}`
    Returns dict { rel_raw, rel_anchor, rel_dir, rel_li } or empty dict.
    """
    target_n = norm_str(county_name)
    for v in vols:
        vobj = raw_data["volumes"].get(str(v))
        if not vobj:
            continue
        for ln in vobj["wikitext"].splitlines():
            ls = re.sub(r"^[:◇○●◆=　\s]+", "", ln.strip())
            if not ls:
                continue
            plain = re.sub(r"\{\{(?:annotate|YL|注|註)\|([^}]*)\}\}", r"\1", ls)
            plain = re.sub(r"\{\{[^|{}]+\|([^{}]*)\}\}", r"\1", plain)
            plain = plain.replace("{{", "").replace("}}", "").strip()
            head = norm_str(plain[:len(target_n) + 4])
            if not head.startswith(target_n):
                continue
            # Grab first clause after county name
            rest = plain[len(county_name):].lstrip("，,。 ：:　")
            first = re.split(r"[。；]", rest)[0].strip()
            if first.startswith("附郭") or "附郭" in first[:8]:
                return {"rel_raw": "附郭", "rel_anchor": "府", "rel_dir": None, "rel_li": 0}
            m = re.match(
                r"^(府|州)(東南|西南|東北|西北|東|南|西|北)([零〇一二兩三四五六七八九十百千有又廿卅]+)(?:餘)?[里裡裏]",
                _S2T.convert(first).replace("裡", "里").replace("裏", "里"),
            )
            if m:
                anchor, direc, li_raw = m.group(1), m.group(2), m.group(3)
                li_val = parse_zh_num_small(li_raw)
                return {
                    "rel_raw": first[:24],
                    "rel_anchor": anchor,
                    "rel_dir": direc,
                    "rel_li": li_val,
                }
            # Could be "在府東三十里"
            m2 = re.match(
                r"^在(府|州)(?:城)?(東南|西南|東北|西北|東|南|西|北)([零〇一二兩三四五六七八九十百千有又廿卅]+)(?:餘)?[里裡裏]",
                _S2T.convert(first).replace("裡", "里").replace("裏", "里"),
            )
            if m2:
                anchor, direc, li_raw = m2.group(1), m2.group(2), m2.group(3)
                li_val = parse_zh_num_small(li_raw)
                return {
                    "rel_raw": first[:24],
                    "rel_anchor": anchor,
                    "rel_dir": direc,
                    "rel_li": li_val,
                }
    return {"rel_raw": None, "rel_anchor": None, "rel_dir": None, "rel_li": None}


def main():
    with open(DS_PATH, "r", encoding="utf-8") as f:
        ds = json.load(f)
    with open(RAW_PATH, "r", encoding="utf-8") as f:
        raw_data = json.load(f)
    with open(WD_PATH, "r", encoding="utf-8") as f:
        wd_data = json.load(f)

    # Index Wikidata / zhwiki candidates by normalized stem
    cand_by_stem = {}
    cand_by_full = {}
    SOURCE_RANK = {"wikidata_modern": 0, "wikidata_hist_town": 1, "wikidata_fallback": 2, "zhwiki_coords": 3}

    for c in wd_data["candidates"]:
        for lb in c["labels"]:
            fk = norm_str(lb)
            sk = stem(lb)
            cand_by_full.setdefault(fk, []).append(c)
            if sk:
                cand_by_stem.setdefault(sk, []).append(c)

    def deduplicate_cands(cands):
        seen = set()
        out = []
        for c in cands:
            key = (c.get("qid") or c.get("wiki_title") or c.get("label"), round(c["lng"], 2), round(c["lat"], 2))
            if key not in seen:
                seen.add(key)
                out.append(c)
        return out

    out_counties = []
    stats = {
        "total": 0,
        "under_zhou_count": 0,
        "direct_fu_count": 0,
        "fuguo_count": 0,
        "coords_verified": 0,
        "needs_verification": 0,
        "placed_count": 0,
        "unverified_null": 0,
        "rejected_spatial": 0,
    }
    unverified_samples = []
    verif_samples = []

    for p in ds["provinces"]:
        pn = p["name"]
        for u in p["states"]:
            fu_name = u["name"]
            fu_lng, fu_lat = u.get("lng"), u.get("lat")
            fu_needs_verif = bool((u.get("coord_meta") or {}).get("needs_verification", False))
            vols = u.get("vols") or []

            for c in u.get("counties", []):
                cname = c["name"]
                pzhou = c.get("parent_zhou")
                is_fuguo = bool(c.get("is_fuguo", False))
                stats["total"] += 1
                if pzhou:
                    stats["under_zhou_count"] += 1
                else:
                    stats["direct_fu_count"] += 1

                rel = extract_county_rel(cname, vols, raw_data)

                rec = {
                    "province": pn,
                    "fu": fu_name,
                    "parent_zhou": pzhou,
                    "name": cname,
                    "is_fuguo": is_fuguo,
                    "lng": None,
                    "lat": None,
                    "coords_verified": False,
                    "needs_verification": True,
                    "coord_basis": "未確認（推測配置なし）",
                    "source": None,
                    "wikidata_qid": None,
                    "modern_label": None,
                    "rel_raw": rel["rel_raw"],
                    "verification_note": None,
                }

                # Case 1: 附郭 county (same city as parent prefecture seat)
                if is_fuguo or rel["rel_raw"] == "附郭":
                    stats["fuguo_count"] += 1
                    if fu_lng is not None and fu_lat is not None:
                        rec["lng"] = fu_lng
                        rec["lat"] = fu_lat
                        rec["source"] = "parent_fu_seat"
                        rec["coord_basis"] = "附郭（府治同城）"
                        rec["modern_label"] = (u.get("coord_meta") or {}).get("modern_place")
                        rec["coords_verified"] = not fu_needs_verif
                        rec["needs_verification"] = fu_needs_verif
                        rec["verification_note"] = (
                            (u.get("coord_meta") or {}).get("shift_note")
                            if fu_needs_verif else None
                        )
                    else:
                        rec["verification_note"] = "親府の治所座標が未確認"
                # Case 2: Non-附郭 county -> match Wikidata / zhwiki with STRICT spatial guard
                elif fu_lng is not None and fu_lat is not None:
                    query_names = [cname] + MING_COUNTY_SYNONYMS.get(cname, [])
                    pool = []
                    for qn in query_names:
                        pool.extend(cand_by_full.get(norm_str(qn), []))
                        pool.extend(cand_by_stem.get(stem(qn), []))
                    pool = deduplicate_cands(pool)

                    # Strict spatial guard: reject candidates > 260 km from parent fu
                    in_range = []
                    for cd in pool:
                        dist_km = haversine_km(fu_lng, fu_lat, cd["lng"], cd["lat"])
                        if dist_km <= MAX_RADIUS_KM:
                            in_range.append((cd, dist_km))

                    if not in_range and pool:
                        stats["rejected_spatial"] += 1
                        rec["verification_note"] = f"同名候補{len(pool)}件が親府から{int(MAX_RADIUS_KM)}km超のため棄却（推測配置なし）"
                    elif not in_range:
                        rec["verification_note"] = "Wikidata/Wikipediaに該当座標なし（未確認）"
                    else:
                        # Prefer modern county divisions, then bearing consistency if rel_anchor == '府', then closest
                        def score_cand(item):
                            cd, dist_km = item
                            src_r = SOURCE_RANK.get(cd["source"], 9)
                            # Exact traditional/simplified full-name match bonus
                            exact = 0 if norm_str(cd["label"]) in {norm_str(q) for q in query_names} else 1
                            # If Wikisource has 府+direction+li, score angular + distance agreement
                            ang_pen = 0
                            if rel["rel_anchor"] == "府" and rel["rel_dir"] in DIR_ANGLE and dist_km > 8:
                                brg = bearing_deg(fu_lng, fu_lat, cd["lng"], cd["lat"])
                                ad = angle_diff(brg, DIR_ANGLE[rel["rel_dir"]])
                                ang_pen = 0 if ad <= 65 else (1 if ad <= 95 else 3)
                            return (ang_pen, src_r, exact, dist_km)

                        in_range.sort(key=score_cand)
                        best_cd, best_km = in_range[0]

                        rec["lng"] = round(best_cd["lng"], 4)
                        rec["lat"] = round(best_cd["lat"], 4)
                        rec["source"] = best_cd["source"]
                        rec["wikidata_qid"] = best_cd.get("qid")
                        rec["modern_label"] = best_cd.get("label")

                        # Determine coords_verified / needs_verification honestly
                        src_ok = best_cd["source"] in ("wikidata_modern", "wikidata_hist_town")
                        note_parts = []
                        is_verified = False

                        if len(in_range) > 1:
                            # If two distinct locations (>20km apart) are both inside range, flag if close in rank
                            second_cd, second_km = in_range[1]
                            sep = haversine_km(best_cd["lng"], best_cd["lat"], second_cd["lng"], second_cd["lat"])
                            if sep > 25 and SOURCE_RANK.get(second_cd["source"], 9) == SOURCE_RANK.get(best_cd["source"], 9):
                                note_parts.append(f"圏内に複数候補（{best_cd['label']}／{second_cd['label']}）")

                        if best_km > 190:
                            note_parts.append(f"親府から約{best_km:.0f}kmと遠距離（要確認）")

                        if not src_ok:
                            note_parts.append("補完ソース由来（鎮・Wikipedia等）")

                        if rel["rel_anchor"] == "府" and rel["rel_dir"] in DIR_ANGLE and best_km > 12:
                            brg = bearing_deg(fu_lng, fu_lat, best_cd["lng"], best_cd["lat"])
                            ad = angle_diff(brg, DIR_ANGLE[rel["rel_dir"]])
                            ratio = (rel["rel_li"] * LI_TO_KM / best_km) if (rel["rel_li"] and best_km > 5) else None
                            if ad > 95:
                                note_parts.append(f"原文方位（{rel['rel_dir']}）と実方位差{ad:.0f}°")
                            elif ratio is not None and (ratio < 0.35 or ratio > 4.2):
                                note_parts.append(f"原文里程（{rel['rel_li']}里）と直線比{ratio:.2f}")
                            elif not note_parts:
                                is_verified = True
                                rec["coord_basis"] = "Wikidata(CC0)＋Wikisource方位距離照合済"
                        elif pzhou and not note_parts:
                            # Under sub-prefecture (州配下)
                            is_verified = True
                            rec["coord_basis"] = "Wikidata(CC0)＋親府圏内照合（屬州配下）"
                        elif not note_parts:
                            is_verified = True
                            rec["coord_basis"] = "Wikidata(CC0)＋親府圏内照合"

                        if not is_verified:
                            rec["coord_basis"] = f"{best_cd['source']}（要考証）"
                            rec["coords_verified"] = False
                            rec["needs_verification"] = True
                            rec["verification_note"] = "；".join(note_parts) if note_parts else "要照合"
                        else:
                            rec["coords_verified"] = True
                            rec["needs_verification"] = False
                else:
                    rec["verification_note"] = "親府の治所座標が未確認"

                # Update counters
                if rec["lng"] is not None and rec["lat"] is not None:
                    stats["placed_count"] += 1
                else:
                    stats["unverified_null"] += 1
                    if len(unverified_samples) < 40:
                        unverified_samples.append({
                            "province": pn, "fu": fu_name, "parent_zhou": pzhou,
                            "name": cname, "note": rec["verification_note"],
                        })
                if rec["coords_verified"]:
                    stats["coords_verified"] += 1
                if rec["needs_verification"]:
                    stats["needs_verification"] += 1
                    if rec["lng"] is not None and len(verif_samples) < 25:
                        verif_samples.append({
                            "province": pn, "fu": fu_name, "name": cname,
                            "modern_label": rec["modern_label"], "note": rec["verification_note"],
                        })

                out_counties.append(rec)

    meta = {
        "total": stats["total"],
        "under_zhou_count": stats["under_zhou_count"],
        "direct_fu_count": stats["direct_fu_count"],
        "fuguo_count": stats["fuguo_count"],
        "placed_count": stats["placed_count"],
        "coords_verified": stats["coords_verified"],
        "needs_verification": stats["needs_verification"],
        "unverified_null": stats["unverified_null"],
        "rejected_spatial_count": stats["rejected_spatial"],
        "min_zoom_default": 2.5,
        "label_zoom_default": 4.0,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "source": "Wikidata (CC0 1.0) / zh.wikipedia (CC BY-SA 4.0) ＋ Wikisource『讀史方輿紀要』方位距離照合",
        "note": "全属県は現代比定地（概略）。親府から260km超の同名異県は棄却し、未比定県はnullとして非表示。",
    }

    payload = {"meta": meta, "counties": out_counties}
    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write("window.CountyPointsData = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n")

    audit = {
        "meta": meta,
        "unverified_null_samples": unverified_samples,
        "needs_verification_placed_samples": verif_samples,
    }
    with open(OUT_AUDIT, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)

    print("=== COUNTY LAYER BUILD SUMMARY ===")
    for k, v in meta.items():
        if k != "built_at":
            print(f"  {k}: {v}")
    print(f"Saved {OUT_JS} ({os.path.getsize(OUT_JS)/1024:.1f} KB)")
    print(f"Saved {OUT_AUDIT}")


if __name__ == "__main__":
    main()
