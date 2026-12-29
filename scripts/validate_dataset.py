#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Automated validation suite for 『讀史方輿紀要』 GIS dataset.
Exits non-zero if any critical assertion fails.
Also runs a coordinate x sizhi geographic cross-check (prints warnings if anomalies found).
"""

import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DS_PATH = os.path.join(ROOT, "data", "readshi_dataset.json")
RAW_PATH = os.path.join(ROOT, "data", "wikisource_raw.json")
GEO_PATH = os.path.join(ROOT, "js", "china_geo_data.js")

LI_TO_KM = 0.576
DIR_ANGLE = {"北": 0, "東北": 45, "東": 90, "東南": 135, "南": 180, "西南": 225, "西": 270, "西北": 315}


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


def main():
    errors = []
    warnings = []

    with open(DS_PATH, "r", encoding="utf-8") as f:
        ds = json.load(f)
    with open(RAW_PATH, "r", encoding="utf-8") as f:
        raw = json.load(f)

    def fail(msg):
        errors.append(msg)

    # Map unit name -> list of (prov_name, unit_obj) to avoid collisions (e.g. 南直/太平府 vs 廣西/太平府)
    by_name_list = {}
    all_units = []
    prov_map = {}
    for p in ds["provinces"]:
        prov_map[p["name"]] = p
        for u in p["states"]:
            all_units.append((p["name"], u))
            by_name_list.setdefault(u["name"], []).append((p["name"], u))
            by_name_list.setdefault(p["name"] + u["name"], []).append((p["name"], u))

    def lookup_target(dest: str, from_prov: str, from_lng: float, from_lat: float):
        cands = by_name_list.get(dest)
        if not cands:
            return None
        if len(cands) == 1:
            return cands[0][1]
        # Prefer same province
        same = [u for pn, u in cands if pn == from_prov]
        if len(same) == 1:
            return same[0]
        # Otherwise pick closest with valid coords
        with_c = [u for _, u in cands if u["lng"] is not None and u["lat"] is not None]
        if not with_c:
            return None
        return min(with_c, key=lambda u: haversine_km(from_lng, from_lat, u["lng"], u["lat"]))

    # 1. Verify exact TOC volume mapping for 北直 & key units
    expected_vols = {
        ("北直", "順天府"): 11,
        ("北直", "保定府"): 12,
        ("北直", "河間府"): 13,
        ("北直", "真定府"): 14,
        ("北直", "順德府"): 15,
        ("北直", "廣平府"): 15,
        ("北直", "大名府"): 16,
        ("北直", "永平府"): 17,
        ("北直", "保安州"): 17,
        ("北直", "延慶州"): 17,
        ("北直", "萬全都指揮使司"): 18,
        ("南直", "應天府"): 20,
        ("南直", "蘇州府"): 24,
        ("南直", "松江府"): 24,
        ("南直", "太平府"): 27,
        ("南直", "徐州"): 29,
        ("山東", "兗州府"): 32,
        ("山東", "遼東都指揮使司"): 37,
        ("山西", "太原府"): 40,
        ("山西", "平陽府"): 41,
        ("山西", "大同府"): 44,
        ("河南", "開封府"): 47,
        ("陝西", "西安府"): 53,
        ("四川", "成都府"): 67,
        ("湖廣", "武昌府"): 76,
        ("江西", "南昌府"): 84,
        ("浙江", "杭州府"): 90,
        ("福建", "福州府"): 96,
        ("廣東", "廣州府"): 101,
        ("廣西", "桂林府"): 107,
        ("雲南", "雲南府"): 114,
        ("貴州", "貴陽軍民府"): 121,
    }
    for (pn, un), exp_v in expected_vols.items():
        u = next((x for x in prov_map[pn]["states"] if x["name"] == un), None)
        if not u:
            fail(f"Missing expected unit: {pn}/{un}")
        elif u["vol"] != exp_v:
            fail(f"Volume mismatch for {pn}/{un}: got {u['vol']}, expected {exp_v}")
        else:
            # Verify wikisource_page exists in raw cache
            if str(exp_v) not in raw["volumes"]:
                fail(f"Volume {exp_v} missing from raw cache")
            elif u["wikisource_page"] != raw["volumes"][str(exp_v)]["page_title"]:
                fail(f"Wikisource page mismatch for {pn}/{un}: {u['wikisource_page']}")

    # 2. Verify NO pollution in counties[] (no 州/衛/所/長官司/安撫司/長文/句読点)
    bad_counties = []
    for pn, u in all_units:
        for c in u["counties"]:
            cn = c["name"]
            if (
                len(cn) > 8
                or any(k in cn for k in ["州", "衛", "所", "長官司", "安撫司", "宣撫司", "宣慰司", "《", "》", "。", "，", "；", "：", ":"])
                or not cn.endswith("縣")
            ):
                bad_counties.append((pn, u["name"], cn))
    if bad_counties:
        fail(f"Polluted counties ({len(bad_counties)}): {bad_counties[:10]}")

    # 3. Verify exact county counts for core 北直 & 南直 prefectures
    expected_xian = {
        ("北直", "順天府"): 22,
        ("北直", "保定府"): 17,
        ("北直", "河間府"): 16,
        ("北直", "真定府"): 27,
        ("北直", "順德府"): 9,
        ("北直", "廣平府"): 9,
        ("北直", "大名府"): 10,
        ("北直", "永平府"): 5,
        ("南直", "應天府"): 8,
        ("南直", "安慶府"): 6,
        ("南直", "太平府"): 3,
        ("山西", "潞安府"): 8,
        ("山西", "澤州"): 4,
        ("山西", "沁州"): 2,
        ("山西", "遼州"): 2,
    }
    for (pn, un), exp_n in expected_xian.items():
        u = next((x for x in prov_map[pn]["states"] if x["name"] == un), None)
        if not u:
            fail(f"Missing unit for county check: {pn}/{un}")
        elif len(u["counties"]) != exp_n:
            fail(f"County count mismatch for {pn}/{un}: got {len(u['counties'])}, expected {exp_n}")

    # 4. Verify sizhi parsing integrity
    # 4a) No duplicate "里約" anywhere in JSON
    ds_text = json.dumps(ds, ensure_ascii=False)
    if "里約" in ds_text:
        fail("Found duplicate notation '里約' in dataset!")
    # 4b) No stray }} anywhere in sizhi_raw or ja_summary
    for pn, u in all_units:
        sr = u.get("sizhi_raw") or ""
        if "}}" in sr or "{{" in sr:
            fail(f"Unstripped wiki braces in sizhi_raw for {pn}/{u['name']}: {sr[:80]}")
        # 4c) Check no cardinal overwritten by corner clause
        for sz in u["sizhi"]:
            rc = sz["raw_clause"]
            d = sz["direction"]
            if len(d) == 1:
                for c2 in ("東南", "西南", "東北", "西北"):
                    if rc.startswith(c2) or rc.startswith("又" + c2):
                        fail(f"Corner direction misclassified as cardinal '{d}' for {pn}/{u['name']}: {rc}")

    # 4d) Specific numeral sanity checks
    hejian = next(x for x in prov_map["北直"]["states"] if x["name"] == "河間府")
    hj_west = [s for s in hejian["sizhi"] if s["direction"] == "西"]
    if not hj_west or hj_west[0]["distance_value"] != 208:
        fail(f"河間府 West distance wrong: {hj_west} (expected 208)")

    chengdu = next(x for x in prov_map["四川"]["states"] if x["name"] == "成都府")
    if chengdu["capital_distances"]["to_jingshi"]["distance_value"] != 10450:
        fail(f"成都府 京師 distance wrong: {chengdu['capital_distances']['to_jingshi']} (expected 10450)")

    # 5. Coordinate x sizhi geographic cross-check
    xcheck_checked = 0
    xcheck_anomalies = []
    for pn, u in all_units:
        if u["lng"] is None or u["lat"] is None:
            continue
        for sz in u["sizhi"]:
            dest = (sz.get("destination") or "").strip()
            dval = sz.get("distance_value")
            if not dest or not dval or sz["direction"] not in DIR_ANGLE:
                continue
            target = lookup_target(dest, pn, u["lng"], u["lat"])
            if not target or target["lng"] is None or target["lat"] is None or target["name"] == u["name"]:
                continue
            km = haversine_km(u["lng"], u["lat"], target["lng"], target["lat"])
            if km < 20:
                continue
            brg = bearing_deg(u["lng"], u["lat"], target["lng"], target["lat"])
            ad = angle_diff(brg, DIR_ANGLE[sz["direction"]])
            rec_km = dval * LI_TO_KM
            ratio = rec_km / km
            xcheck_checked += 1
            if ad > 100 or ratio < 0.45 or ratio > 3.8:
                xcheck_anomalies.append({
                    "from": f"{pn}/{u['name']}",
                    "dir": sz["direction"],
                    "to": target["name"],
                    "actual_brg": round(brg, 1),
                    "angle_diff": round(ad, 1),
                    "straight_km": round(km, 1),
                    "recorded_li": dval,
                    "ratio": round(ratio, 2),
                })

    # 6. Check china_geo_data.js labels if GEO_LAYER_META exists
    if os.path.exists(GEO_PATH):
        with open(GEO_PATH, "r", encoding="utf-8") as f:
            gtxt = f.read()
        if "GEO_LAYER_META" in gtxt:
            # Verify no simplified chars inside Ming-scope labels (skip outside_ming)
            m = re.search(r"const HT = (\[.*?\]);", gtxt, flags=re.S)
            if m:
                ht = json.loads(m.group(1))
                simp_chars = set("长黄汉辽广澜东云贝热斋喀鲁塔腾腾波兴昆仑岭泽巨运")
                # Check common strictly-simplified characters only
                strict_simp = set("长黄汉辽广东云贝热斋兴昆仑岭泽运松") - {"松"}
                for lb in ht:
                    if lb.get("scope") == "outside_ming":
                        continue
                    zh = lb.get("zh", "")
                    if lb.get("vanish") and lb["vanish"] <= 1600:
                        continue
                    if lb.get("appear") and lb["appear"] > 1644:
                        continue
                    bad = [c for c in zh if c in strict_simp]
                    if bad:
                        fail(f"Simplified char in Ming-era map label '{zh}': {bad}")
        else:
            warnings.append("GEO_LAYER_META not yet added to js/china_geo_data.js (Step 5 pending).")

    # 7. Verify missing_directions_breakdown integrity & legacy_5 non-promotion
    audit_path = os.path.join(ROOT, "data", "audit_report.json")
    if not os.path.exists(audit_path):
        fail("Missing data/audit_report.json")
    else:
        with open(audit_path, "r", encoding="utf-8") as f:
            audit = json.load(f)
        mdb = audit.get("missing_directions_breakdown")
        if not mdb:
            fail("Missing missing_directions_breakdown in audit_report.json")
        else:
            if mdb.get("total") != 12:
                fail(f"Expected missing_directions_breakdown.total == 12, got {mdb.get('total')}")
            if mdb.get("legacy_5_count") != 5:
                fail(f"Expected legacy_5_count == 5, got {mdb.get('legacy_5_count')}")
            if mdb.get("restored_7_count") != 7:
                fail(f"Expected restored_7_count == 7, got {mdb.get('restored_7_count')}")
            if mdb["reason_parser_review"]["count"] != 0:
                fail(f"Expected reason_parser_review == 0, got {mdb['reason_parser_review']}")
            if mdb["core_vol_vs_sizhi_diff"]["diff_count"] != 5:
                fail(f"Expected core_vol_vs_sizhi_diff.diff_count == 5, got {mdb['core_vol_vs_sizhi_diff']['diff_count']}")
            if mdb["overlap_with_unverified_coords"]["intersection_count"] != 7:
                fail(f"Expected overlap intersection_count == 7, got {mdb['overlap_with_unverified_coords']['intersection_count']}")
            if ds.get("meta", {}).get("missing_directions_breakdown") != mdb:
                fail("meta.missing_directions_breakdown in readshi_dataset.json is out of sync with audit_report.json")

        # Verify legacy_5 were NOT accidentally promoted to verified
        legacy_5_expected = [
            ("雲南", "瀾滄衛軍民指揮使司"),
            ("雲南", "孟定府"),
            ("雲南", "孟艮府"),
            ("貴州", "普安衛"),
            ("貴州", "五開衛"),
        ]
        for pn, un in legacy_5_expected:
            u = next((x for x in prov_map[pn]["states"] if x["name"] == un), None)
            if not u:
                fail(f"Missing legacy_5 unit: {pn}/{un}")
            elif u["sizhi_status"] == "verified":
                fail(f"Legacy missing unit {pn}/{un} was wrongly promoted to verified!")
            elif not u.get("is_legacy_171"):
                fail(f"Legacy unit {pn}/{un} missing is_legacy_171=True")

        # Verify 普安衛 & 五開衛 are now strictly mapped to Vol 121
        for wname in ("普安衛", "五開衛"):
            u = next((x for x in prov_map["貴州"]["states"] if x["name"] == wname), None)
            if not u or u["vol"] != 121:
                fail(f"貴州/{wname} expected vol=121, got {u['vol'] if u else None}")

        # Verify unified audit keys exist on all 212 units
        for pn, u in all_units:
            for req_k in ("source_status", "missing_fields", "missing_sizhi_reason", "is_legacy_171", "is_appendix_vol"):
                if req_k not in u:
                    fail(f"Unit {pn}/{u['name']} missing unified audit field '{req_k}'")

        # 8. 第3回検証対応：封域注記の在郭内・別見・附見の展開と集計
        totals = ds.get("meta", {}).get("totals", {})
        expected_totals = {
            "units": 212, "core_vol_units": 205, "appendix_vol_units": 7,
            "sub_prefectures": 218, "counties": 1171, "garrisons": 101,
            "jimi_tusi": 120, "jimi_wei": 5, "count_mismatches": 5,
            "needs_verification_coords": 55, "unverified_coords": 7,
            "sizhi_verified": 200, "sizhi_missing": 12,
        }
        for k, v in expected_totals.items():
            if totals.get(k) != v:
                fail(f"totals.{k} expected {v}, got {totals.get(k)}")

        def unit_of(pn, un):
            return next((x for x in prov_map[pn]["states"] if x["name"] == un), None)

        def check_garrison_counts(pn, un, wei, suo, former=0, note=""):
            u = unit_of(pn, un)
            if not u:
                fail(f"Missing unit for garrison check: {pn}/{un}")
                return None
            gs = u.get("garrisons", [])
            w = sum(1 for g in gs if g.get("kind") == "衛")
            s = sum(1 for g in gs if g.get("kind") == "千戶所")
            if (w, s) != (wei, suo):
                fail(f"{pn}/{un} garrisons (衛,所)=({w},{s}) expected ({wei},{suo}) {note}")
            if len(u.get("former_garrisons", [])) != former:
                fail(f"{pn}/{un} former_garrisons len={len(u.get('former_garrisons', []))} expected {former}")
            return u

        # 萬全都司：現役15衛3所＋舊・廢3
        u = check_garrison_counts("北直", "萬全都指揮使司", 15, 3, former=3)
        if u:
            fnames = [g["name"] for g in u["former_garrisons"]]
            if fnames != ["興和所", "舊開平衛", "舊大寧衛"]:
                fail(f"萬全都司 former_garrisons unexpected: {fnames}")
            if u["count_verification"]["status"] != "matched":
                fail(f"萬全都司 count_verification expected matched, got {u['count_verification']}")
            if "在郭內" not in (u.get("garrison_source_note") or ""):
                fail("萬全都司 garrison_source_note missing 在郭內 explanation")

        # 遼東都司：25衛2州
        u = check_garrison_counts("山東", "遼東都指揮使司", 25, 0)
        if u:
            zs = [z["name"] for z in u.get("sub_prefectures", [])]
            if zs != ["自在州", "安樂州"]:
                fail(f"遼東都司 sub_prefectures unexpected: {zs}")
            if u["count_verification"]["status"] != "matched":
                fail(f"遼東都司 count_verification expected matched, got {u['count_verification']}")

        # 陝西行都司：12衛4所＋羈縻衛5、注記7衛との差は mismatch として保持
        u = check_garrison_counts("陝西", "陝西行都指揮使司", 12, 4)
        if u:
            jw = [g["name"] for g in u.get("jimi_wei", [])]
            if jw != ["沙州衛", "赤斤蒙古衛", "罕東衛", "安定衛", "曲先衛"]:
                fail(f"陝西行都司 jimi_wei unexpected: {jw}")
            if u["count_verification"]["status"] != "mismatch" or "屬衛七" not in u["count_verification"]["note"]:
                fail(f"陝西行都司 expected mismatch note for 屬衛七, got {u['count_verification']}")

        # 四川行都司：6衛8所・長官司5、昌州は土司・鎮西/迷易は所
        u = check_garrison_counts("四川", "四川行都指揮使司", 6, 8)
        if u:
            jt = [t["name"] for t in u.get("jimi_tusi", [])]
            if jt != ["昌州", "威龍", "普濟", "邛部", "馬剌"]:
                fail(f"四川行都司 jimi_tusi unexpected: {jt}")
            gnames = {g["name"] for g in u["garrisons"]}
            if not {"建昌前衛", "鎮西所", "迷易所"} <= gnames:
                fail(f"四川行都司 missing 建昌前衛/鎮西所/迷易所: {sorted(gnames)}")
            if u["count_verification"]["status"] != "matched":
                fail(f"四川行都司 count_verification expected matched, got {u['count_verification']}")

        # 貴州5衛：屬所15を羈縻土司から衛所へ是正
        gz_expected = {"普安衛": 4, "五開衛": 5, "安莊衛": 1, "畢節衛": 1, "赤水衛": 4}
        for wname, n_exp in gz_expected.items():
            u = check_garrison_counts("貴州", wname, 0, n_exp)
            if u:
                if u.get("jimi_tusi"):
                    fail(f"貴州/{wname} still has jimi_tusi: {[t['name'] for t in u['jimi_tusi']]}")
                if not all(g["name"].endswith("所") and g.get("note") for g in u["garrisons"]):
                    fail(f"貴州/{wname} garrisons should have 所 names and source notes")
                if u["count_verification"]["status"] != "matched":
                    fail(f"貴州/{wname} count_verification expected matched, got {u['count_verification']}")

        # 臨安府の連結土司2分割（左能寨・落恐甸）と大理府十二關
        u = unit_of("雲南", "臨安府")
        if not u or len(u.get("jimi_tusi", [])) != 9:
            fail(f"臨安府 expected 9 jimi_tusi, got {u and len(u.get('jimi_tusi', []))}")
        elif not {"左能寨", "落恐甸"} <= {t["name"] for t in u["jimi_tusi"]}:
            fail("臨安府 missing split tusi 左能寨/落恐甸")
        elif u["count_verification"]["status"] != "matched":
            fail(f"臨安府 count_verification expected matched, got {u['count_verification']}")
        u = unit_of("雲南", "大理府")
        if not u or [t["name"] for t in u.get("jimi_tusi", [])] != ["十二關"]:
            fail(f"大理府 expected jimi_tusi [十二關], got {u and [t['name'] for t in u.get('jimi_tusi', [])]}")

        # 抽出漏れのない現役衛所 kind と、count mismatch の内訳
        for pn, u in all_units:
            for g in u.get("garrisons", []):
                if g.get("kind") not in ("衛", "千戶所"):
                    fail(f"Unexpected garrison kind in {pn}/{u['name']}: {g}")
        mm_pairs = sorted((m["province"], m["unit"]) for m in audit.get("count_mismatches", []))
        expected_mm = sorted([
            ("山東", "東昌府"), ("陝西", "陝西行都指揮使司"), ("湖廣", "衡州府"),
            ("廣西", "柳州府"), ("貴州", "貴陽軍民府"),
        ])
        if mm_pairs != expected_mm:
            fail(f"count_mismatches unexpected: {mm_pairs}")
        for pn, un in expected_mm:
            u = unit_of(pn, un)
            if not u or u["count_verification"]["status"] != "mismatch":
                fail(f"{pn}/{un} should have count_verification.status == mismatch")

        # 要考証55件の分類と meta/audit 同期
        nvb = ds.get("meta", {}).get("needs_verification_breakdown")
        if not nvb or audit.get("needs_verification_breakdown") != nvb:
            fail("needs_verification_breakdown missing or out of sync between dataset and audit_report")
        else:
            if nvb.get("total") != 55 or nvb.get("unverified_coords_count") != 7 or nvb.get("coord_review_count") != 48:
                fail(f"needs_verification_breakdown counts unexpected: {nvb}")
            if sum(x["count"] for x in nvb.get("by_province", [])) != nvb.get("total"):
                fail("needs_verification_breakdown.by_province does not sum to total")
            nv_actual = sum(1 for _, u in all_units if (u.get("coord_meta") or {}).get("needs_verification"))
            if nv_actual != nvb.get("total"):
                fail(f"needs_verification actual count {nv_actual} != breakdown total {nvb.get('total')}")

    # 9. Verify background terrain_relief.webp rectangle matches Mercator projection
    terrain_summary = "skipped"
    index_path = os.path.join(ROOT, "index.html")
    app_path = os.path.join(ROOT, "js", "app.js")
    terrain_path = os.path.join(ROOT, "assets", "terrain_relief.webp")
    if os.path.exists(index_path) and os.path.exists(app_path) and os.path.exists(terrain_path):
        with open(index_path, "r", encoding="utf-8") as f:
            html_txt = f.read()
        with open(app_path, "r", encoding="utf-8") as f:
            app_txt = f.read()
        with open(terrain_path, "rb") as f:
            webp_data = f.read()

        # Parse WebP dimensions
        chunk_id = webp_data[12:16]
        if chunk_id == b"VP8X":
            img_w = int.from_bytes(webp_data[24:27], "little") + 1
            img_h = int.from_bytes(webp_data[27:30], "little") + 1
        elif chunk_id == b"VP8 ":
            import struct
            raw_w, raw_h = struct.unpack("<HH", webp_data[26:30])
            img_w, img_h = raw_w & 0x3FFF, raw_h & 0x3FFF
        elif chunk_id == b"VP8L":
            import struct
            bits = struct.unpack("<I", webp_data[21:25])[0]
            img_w = (bits & 0x3FFF) + 1
            img_h = ((bits >> 14) & 0x3FFF) + 1
        else:
            img_w = img_h = 0
            fail(f"Unrecognized WebP chunk in terrain_relief.webp: {chunk_id!r}")

        # Parse SVG viewBox from index.html
        m_vb = re.search(r'<svg[^>]*\bid="atlas-svg"[^>]*\bviewBox="([^"]+)"', html_txt)
        m_b = re.search(
            r"const\s+BOUNDS\s*=\s*\{\s*west:\s*([0-9.-]+)\s*,\s*east:\s*([0-9.-]+)\s*,\s*south:\s*([0-9.-]+)\s*,\s*north:\s*([0-9.-]+)\s*\}",
            app_txt,
        )
        m_wh = re.search(r"const\s+W\s*=\s*([0-9.]+)\s*,\s*H\s*=\s*([0-9.]+)\s*;", app_txt)

        if not m_vb or not m_b or not m_wh:
            fail("Could not parse viewBox/BOUNDS/W,H for terrain relief check")
        else:
            vb_vals = [float(v) for v in m_vb.group(1).split()]
            w_js, h_js = float(m_wh.group(1)), float(m_wh.group(2))
            if len(vb_vals) != 4 or vb_vals[0] != 0 or vb_vals[1] != 0 or abs(vb_vals[2] - w_js) > 1e-6 or abs(vb_vals[3] - h_js) > 1e-6:
                fail(f"SVG viewBox {vb_vals} does not match app.js W={w_js}, H={h_js}")

            west, east, south, north = [float(m_b.group(i)) for i in range(1, 5)]
            rad = math.pi / 180.0
            def _lat_m(la):
                return math.log(math.tan(math.pi * 0.25 + max(-80.0, min(80.0, la)) * rad * 0.5))
            span_lng = east - west
            north_m, south_m = _lat_m(north), _lat_m(south)
            span_lat = (north_m - south_m) * (180.0 / math.pi)
            scale = min(w_js / span_lng, h_js / span_lat)
            pad_x = (w_js - span_lng * scale) * 0.5
            pad_y = (h_js - span_lat * scale) * 0.5

            def _to_xy(lng, lat):
                return (lng - west) * scale + pad_x, (north_m - _lat_m(lat)) * (180.0 / math.pi) * scale + pad_y

            # Shared terrain_relief.webp geographic bounds (Taiping Huanyuji reprojected extent)
            t_west, t_east, t_south, t_north = 59.92, 148.08, 10.438863, 57.036346
            ex0, ey0 = _to_xy(t_west, t_north)
            ex1, ey1 = _to_xy(t_east, t_south)
            ew, eh = ex1 - ex0, ey1 - ey0

            def _parse_rect(pattern, label):
                m = re.search(pattern, html_txt)
                if not m:
                    fail(f"Could not find terrain element: {label}")
                    return None
                tag = m.group(0)
                vals = {}
                for attr in ("x", "y", "width", "height"):
                    ma = re.search(rf'\b{attr}="([0-9.-]+)"', tag)
                    if not ma:
                        fail(f"Missing {attr} on {label}")
                        return None
                    vals[attr] = float(ma.group(1))
                return vals

            r_img = _parse_rect(r'<image[^>]*\bid="terrain-relief-img"[^>]*>', "#terrain-relief-img")
            r_fh = _parse_rect(r'<rect[^>]*fill="url\(#terrain-fade-h\)"[^>]*>', "terrain-fade-h rect")
            r_fv = _parse_rect(r'<rect[^>]*fill="url\(#terrain-fade-v\)"[^>]*>', "terrain-fade-v rect")

            if r_img:
                exp = {"x": ex0, "y": ey0, "width": ew, "height": eh}
                for k, ev in exp.items():
                    if abs(r_img[k] - ev) > 0.1:
                        fail(f"terrain-relief-img {k}={r_img[k]} differs from expected {ev:.4f} (tol 0.1)")
                if img_w and img_h:
                    rect_ar = r_img["width"] / r_img["height"]
                    img_ar = img_w / img_h
                    if abs(rect_ar - img_ar) > 0.001:
                        fail(f"terrain-relief-img aspect ratio {rect_ar:.6f} != image {img_ar:.6f}")
                for lbl, r_other in (("terrain-fade-h rect", r_fh), ("terrain-fade-v rect", r_fv)):
                    if r_other and r_other != r_img:
                        fail(f"{lbl} {r_other} does not match #terrain-relief-img {r_img}")
                terrain_summary = (
                    f"OK (x={r_img['x']}, y={r_img['y']}, w={r_img['width']}, h={r_img['height']}; "
                    f"expected {ex0:.2f}, {ey0:.2f}, {ew:.2f}, {eh:.2f}; "
                    f"webp {img_w}x{img_h} ar={img_w/img_h:.6f} vs rect ar={r_img['width']/r_img['height']:.6f})"
                )

    # 10. Issue #3 checks: confirmed totals, D5/D6 annotations, D8 same-name separation, D2/D3/D10 HTML/docs/FTP
    issue3_summary = "skipped"
    st_path = os.path.join(ROOT, "js", "strategy_data.js")
    cp_path = os.path.join(ROOT, "js", "county_points_data.js")
    lic_path = os.path.join(ROOT, "LICENSE")
    guide_path = os.path.join(ROOT, "guide.html")
    readme_path = os.path.join(ROOT, "README.md")
    ftp_path = os.path.join(ROOT, "scripts", "upload_ftp.py")

    def _load_window_json(js_file, var_name):
        with open(js_file, "r", encoding="utf-8") as f:
            txt = f.read()
        m = re.search(rf"window\.{re.escape(var_name)}\s*=\s*", txt)
        if not m:
            fail(f"Missing window.{var_name} in {js_file}")
            return None
        obj, _ = json.JSONDecoder().raw_decode(txt, m.end())
        return obj

    # 10a) StrategyData & CountyPointsData confirmed counts
    sg = _load_window_json(st_path, "StrategyData") if os.path.exists(st_path) else None
    cp = _load_window_json(cp_path, "CountyPointsData") if os.path.exists(cp_path) else None
    if sg:
        if len(sg.get("xingshi", {})) != 204:
            fail(f"StrategyData.xingshi count={len(sg.get('xingshi', {}))}, expected 204")
        if len(sg.get("sites", [])) != 914:
            fail(f"StrategyData.sites count={len(sg.get('sites', []))}, expected 914")
        if len(sg.get("campaigns", [])) != 16:
            fail(f"StrategyData.campaigns count={len(sg.get('campaigns', []))}, expected 16")
        # Verify exact 9 units without xingshi
        missing_xs = sorted(
            f"{pn}|{u['name']}" for pn, u in all_units if f"{pn}|{u['name']}" not in sg.get("xingshi", {})
        )
        expected_missing_xs = sorted([
            "雲南|南甸宣撫司", "雲南|干崖宣撫司", "雲南|隴川宣撫司",
            "雲南|孟定府", "雲南|耿馬安撫司", "雲南|孟艮府", "雲南|孟密宣撫司",
            "貴州|五開衛", "貴州|烏撒衛",
        ])
        if missing_xs != expected_missing_xs:
            fail(f"Units missing xingshi unexpected: {missing_xs}")
    else:
        fail("Missing js/strategy_data.js")

    if cp:
        cm = cp.get("meta", {})
        for k, ev in [("total", 1171), ("placed_count", 1018), ("coords_verified", 738), ("needs_verification", 433), ("unverified_null", 153)]:
            if cm.get(k) != ev:
                fail(f"CountyPointsData.meta.{k}={cm.get(k)}, expected {ev}")
    else:
        fail("Missing js/county_points_data.js")

    # 10b) D5: unified Nanjing/Beijing capital distance ratio flags & 鄖陽府 市政司
    for pn, un, key, exp_val in [
        ("湖廣", "襄陽府", "to_nanjing", 3700),
        ("湖廣", "鄖陽府", "to_nanjing", 4190),
        ("湖廣", "襄陽府", "to_jingshi", 6760),
        ("湖廣", "鄖陽府", "to_jingshi", 7250),
        ("陝西", "岷州衛", "to_nanjing", 40),
    ]:
        u = next((x for x in prov_map[pn]["states"] if x["name"] == un), None)
        rec = (u.get("capital_distances") or {}).get(key) if u else None
        if not rec or rec.get("distance_value") != exp_val or not rec.get("flag"):
            fail(f"D5 flag check failed for {pn}/{un}.{key}: {rec}")
    yy = next((x for x in prov_map["湖廣"]["states"] if x["name"] == "鄖陽府"), None)
    yy_bz = (yy.get("capital_distances") or {}).get("to_buzhengsi") if yy else None
    if not yy_bz or yy_bz.get("distance_value") != 1200 or "市政司" not in (yy_bz.get("raw_clause") or "") or not yy_bz.get("flag"):
        fail(f"D5 鄖陽府 to_buzhengsi check failed: {yy_bz}")

    # 10c) D6: 4 mutual sizhi mismatch pairs retain original values & carry mutual_note
    for (pa, ua, da), (pb, ub, db) in [
        (("浙江", "嚴州府", 260), ("浙江", "衢州府", 360)),
        (("福建", "延平府", 450), ("福建", "福州府", 405)),
        (("福建", "延平府", 510), ("福建", "漳州府", 550)),
        (("河南", "歸德府", 350), ("河南", "開封府", 315)),
    ]:
        u1 = next((x for x in prov_map[pa]["states"] if x["name"] == ua), None)
        u2 = next((x for x in prov_map[pb]["states"] if x["name"] == ub), None)
        s1 = next((s for s in (u1.get("sizhi") or []) if s.get("distance_value") == da and ub in (s.get("destination") or "")), None) if u1 else None
        s2 = next((s for s in (u2.get("sizhi") or []) if s.get("distance_value") == db and ua in (s.get("destination") or "")), None) if u2 else None
        if not s1 or not s1.get("mutual_note"):
            fail(f"D6 mutual_note missing for {pa}/{ua} -> {pb}/{ub} ({da})")
        if not s2 or not s2.get("mutual_note"):
            fail(f"D6 mutual_note missing for {pb}/{ub} -> {pa}/{ua} ({db})")

    # 10d) D8: Same-name unit 太平府 × 2 separation check
    tp_units = [(pn, u) for pn, u in all_units if u["name"] == "太平府"]
    if len(tp_units) != 2 or sorted(pn for pn, _ in tp_units) != ["南直", "廣西"]:
        fail(f"D8 expected exactly two 太平府 (南直, 廣西), got {[(pn, u['vol']) for pn, u in tp_units]}")
    else:
        u_nz = dict(tp_units)["南直"]
        u_gx = dict(tp_units)["廣西"]
        if (u_nz["vol"], u_gx["vol"]) != (27, 110):
            fail(f"D8 太平府 vols unexpected: 南直={u_nz['vol']}, 廣西={u_gx['vol']}")
        dist_tp = haversine_km(u_nz["lng"], u_nz["lat"], u_gx["lng"], u_gx["lat"])
        if dist_tp < 1000:
            fail(f"D8 太平府 coords too close: {dist_tp:.1f} km")
        c_nz = {c["name"] for c in u_nz["counties"]}
        c_gx = {c["name"] for c in u_gx["counties"]}
        if c_nz & c_gx:
            fail(f"D8 太平府 county overlap: {c_nz & c_gx}")
        if sg:
            if "南直|太平府" not in sg["xingshi"] or "廣西|太平府" not in sg["xingshi"]:
                fail("D8 missing separate xingshi keys for 南直|太平府 / 廣西|太平府")
            for s in sg["sites"]:
                st_key = s.get("state") or ""
                if "太平府" in st_key and "|" not in st_key:
                    fail(f"D8 bare 太平府 state key in site {s['id']}: {st_key}")

    # 10e) D2 / D3 / D10: LICENSE, OGP/canonical/noscript, no stale 213, FTP 12-file scope
    if not os.path.exists(lic_path):
        fail("D3 missing LICENSE file")
    else:
        with open(lic_path, "r", encoding="utf-8") as f:
            lic_txt = f.read()
        for tok in ["MIT License", "CC BY-SA 4.0", "CC0", "Natural Earth", "Wikisource", "CHGIS"]:
            if tok not in lic_txt:
                fail(f"D3 LICENSE missing required attribution token: {tok}")

    for html_f in (index_path, guide_path):
        with open(html_f, "r", encoding="utf-8") as f:
            htxt = f.read()
        for pat, desc in [
            (r'rel="canonical"', "rel=canonical"),
            (r'property="og:title"', "og:title"),
            (r'property="og:description"', "og:description"),
            (r'property="og:url"', "og:url"),
            (r'property="og:image"[^>]*assets/terrain_relief\.webp', "og:image terrain_relief.webp"),
            (r'name="twitter:card"', "twitter:card"),
        ]:
            if not re.search(pat, htxt):
                fail(f"D2 {os.path.basename(html_f)} missing {desc}")
        if html_f == index_path:
            if not re.search(r"<noscript>.*?guide\.html.*?</noscript>", htxt, flags=re.S):
                fail("D2 index.html missing <noscript> linking to guide.html")

    for doc_f in (index_path, guide_path, readme_path):
        with open(doc_f, "r", encoding="utf-8") as f:
            dtxt = f.read()
        if re.search(r"\b213\b", dtxt):
            fail(f"D10 stale count '213' found in {os.path.basename(doc_f)}")
        for tok in ["212", "1,171", "914", "16", "1,018"]:
            if tok not in dtxt:
                fail(f"D10 {os.path.basename(doc_f)} missing confirmed number '{tok}'")

    if os.path.exists(ftp_path):
        with open(ftp_path, "r", encoding="utf-8") as f:
            ftxt = f.read()
        m_files = re.search(r"FILES\s*=\s*\[(.*?)\]", ftxt, flags=re.S)
        if not m_files:
            fail("D10 could not parse FILES in scripts/upload_ftp.py")
        else:
            entries = re.findall(r'"([^"]+)"', m_files.group(1))
            if len(entries) != 12:
                fail(f"D10 upload_ftp.py FILES count={len(entries)}, expected 12")
            bad_pub = [e for e in entries if e.startswith(("data/", "scripts/")) or e in ("source.txt", "LICENSE", "AI_COLLAB.md")]
            if bad_pub:
                fail(f"D10 upload_ftp.py exposes non-public files: {bad_pub}")

    issue3_summary = "OK (D2/D3/D5/D6/D8/D10 checked)"

    print(f"=== VALIDATION REPORT ===")
    print(f"  Units checked: {len(all_units)}")
    print(f"  Terrain relief rect: {terrain_summary}")
    print(f"  Issue #3 checks: {issue3_summary}")
    print(f"  Coord x sizhi cross-checks run: {xcheck_checked}")
    print(f"  Coord x sizhi anomalies: {len(xcheck_anomalies)}")
    for a in xcheck_anomalies[:15]:
        print("    [WARN]", a)
    print(f"  Warnings: {len(warnings)}")
    for w in warnings:
        print("    [WARN]", w)
    print(f"  Errors: {len(errors)}")
    for e in errors:
        print("    [ERROR]", e)

    if errors:
        sys.exit(1)
    print("ALL CRITICAL ASSERTIONS PASSED.")


if __name__ == "__main__":
    main()
