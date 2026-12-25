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

        # Verify unified audit keys exist on all 213 units
        for pn, u in all_units:
            for req_k in ("source_status", "missing_fields", "missing_sizhi_reason", "is_legacy_171", "is_appendix_vol"):
                if req_k not in u:
                    fail(f"Unit {pn}/{u['name']} missing unified audit field '{req_k}'")

    print(f"=== VALIDATION REPORT ===")
    print(f"  Units checked: {len(all_units)}")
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
