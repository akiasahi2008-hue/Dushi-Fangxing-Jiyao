#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pure-Python CHGIS v6 (Shapefile .zip / .shp+.dbf / GeoJSON) converter for
『讀史方輿紀要』明代天下輿図.

No external GIS libraries (gdal/shapely/geopandas) required — uses only Python stdlib
plus opencc (for Traditional/Simplified matching key normalization only).

License notice:
  CHGIS Version 6 (Harvard Fairbank Center / Fudan CHGS) is licensed:
  "free for academic research, no commercial use, resale, or redistribution permitted."
  Do NOT upload generated CHGIS polygon data to a public redistributable server.

Output:
  By default this writes only a local GeoJSON file
  (data/chgis_ming_<year>.geojson).  Load it from the map UI via
  「出典レイヤー」→「ローカルGeoJSONで上書き」 to use it as a temporary
  browser-side override of the built-in open-licensed Ming province layer
  (js/chgis_ming_layer.js, CC BY-SA 4.0).  Pass --out-js only for private,
  non-public use; never upload the generated JS to the public server.

Usage:
  python scripts/import_chgis.py <input.zip | input.shp | input.geojson> [--year 1582] [--tolerance 0.015]
  python scripts/import_chgis.py --self-test
"""

import argparse
import io
import json
import math
import os
import re
import struct
import sys
import tempfile
import zipfile
from datetime import datetime, timezone

try:
    from opencc import OpenCC
    _S2T = OpenCC("s2t")
except ImportError:
    _S2T = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DS_PATH = os.path.join(ROOT, "data", "readshi_dataset.json")
# NOTE: js/chgis_ming_layer.js is the built-in open-licensed layer
# (Wikimedia Commons / Furfur, CC BY-SA 4.0) and must NOT be overwritten here.

VARIANT_MAP = str.maketrans({
    "鎭": "鎮", "衞": "衛", "兖": "兗", "眞": "真", "甯": "寧",
    "臯": "皋", "户": "戶", "戸": "戶", "臺": "台", "禄": "祿",
    "爲": "為", "凉": "涼", "黃": "黃", "黄": "黃", "吳": "吳",
    "吴": "吳", "廣": "廣", "广": "廣", "歸": "歸", "衛": "衛",
    "卫": "衛", "縣": "縣", "县": "縣", "陝": "陝", "陕": "陝",
    "敍": "敘", "叙": "敘", "澂": "澂", "澄": "澂", "順": "順",
    "顺": "順", "應": "應", "应": "應", "真": "真", "間": "間",
    "间": "間", "萬": "萬", "万": "萬", "雲": "雲", "云": "雲",
    "貴": "貴", "贵": "貴", "龍": "龍", "龙": "龍", "臨": "臨",
    "临": "臨", "鳳": "鳳", "凤": "鳳", "慶": "慶", "庆": "慶",
    "陽": "陽", "阳": "陽", "懷": "懷", "怀": "懷", "澤": "澤",
    "泽": "澤", "遼": "遼", "辽": "遼",
})


def norm_key(s: str) -> str:
    if not s:
        return ""
    t = _S2T.convert(str(s)) if _S2T else str(s)
    t = t.translate(VARIANT_MAP)
    return re.sub(r"[\s　・‧•·,，。；;、()（）\[\]「」『』《》\-—]", "", t)


# ---------------- Ramer-Douglas-Peucker simplification ----------------
def _perp_dist(pt, a, b):
    px, py = pt[0], pt[1]
    ax, ay = a[0], a[1]
    bx, by = b[0], b[1]
    dx, dy = bx - ax, by - ay
    if dx == 0.0 and dy == 0.0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def rdp_ring(pts, tol: float):
    """Iterative RDP simplification on a coordinate ring."""
    if tol <= 0 or len(pts) <= 4:
        return [[round(p[0], 4), round(p[1], 4)] for p in pts]
    keep = [False] * len(pts)
    keep[0] = True
    keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        lo, hi = stack.pop()
        if hi <= lo + 1:
            continue
        max_d = -1.0
        idx = lo
        a, b = pts[lo], pts[hi]
        for i in range(lo + 1, hi):
            d = _perp_dist(pts[i], a, b)
            if d > max_d:
                max_d = d
                idx = i
        if max_d > tol:
            keep[idx] = True
            stack.append((lo, idx))
            stack.append((idx, hi))
    out = [[round(pts[i][0], 4), round(pts[i][1], 4)] for i in range(len(pts)) if keep[i]]
    if len(out) >= 3 and out[0] != out[-1]:
        out.append(out[0])
    return out


# ---------------- Pure-Python DBF Reader ----------------
def read_dbf(dbf_bytes: bytes, encoding: str = "utf-8"):
    if len(dbf_bytes) < 32:
        raise ValueError("Invalid DBF: too short")
    num_records, header_len, record_len = struct.unpack_from("<IHH", dbf_bytes, 4)
    fields = []
    pos = 32
    while pos < header_len and dbf_bytes[pos] != 0x0D:
        f_name = dbf_bytes[pos:pos + 11].split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
        f_type = chr(dbf_bytes[pos + 11])
        f_len = dbf_bytes[pos + 16]
        fields.append((f_name, f_type, f_len))
        pos += 32

    records = []
    rec_pos = header_len
    for _ in range(num_records):
        if rec_pos + record_len > len(dbf_bytes):
            break
        flag = dbf_bytes[rec_pos:rec_pos + 1]
        if flag == b"*":  # deleted
            rec_pos += record_len
            continue
        cur = rec_pos + 1
        row = {}
        for f_name, f_type, f_len in fields:
            raw = dbf_bytes[cur:cur + f_len]
            cur += f_len
            if f_type in ("C", "M"):
                try:
                    val = raw.decode(encoding).strip()
                except UnicodeDecodeError:
                    try:
                        val = raw.decode("gb18030").strip()
                    except UnicodeDecodeError:
                        val = raw.decode("latin1", errors="ignore").strip()
                row[f_name] = val
            elif f_type in ("N", "F"):
                s = raw.decode("ascii", errors="ignore").strip()
                if not s:
                    row[f_name] = None
                else:
                    try:
                        row[f_name] = int(s) if "." not in s else float(s)
                    except ValueError:
                        row[f_name] = None
            else:
                row[f_name] = raw.decode("latin1", errors="ignore").strip()
        records.append(row)
        rec_pos += record_len
    return records


# ---------------- Pure-Python SHP Reader (Polygon / PolygonZ / PolygonM) ----------------
def read_shp_polygons(shp_bytes: bytes):
    if len(shp_bytes) < 100:
        raise ValueError("Invalid SHP: too short")
    file_code = struct.unpack_from(">i", shp_bytes, 0)[0]
    if file_code != 9994:
        raise ValueError(f"Invalid SHP file code: {file_code} (expected 9994)")
    pos = 100
    geoms = []
    n = len(shp_bytes)
    while pos + 8 <= n:
        _rec_no, content_len_words = struct.unpack_from(">ii", shp_bytes, pos)
        pos += 8
        content_len = content_len_words * 2
        if pos + content_len > n:
            break
        rec_end = pos + content_len
        shape_type = struct.unpack_from("<i", shp_bytes, pos)[0]
        if shape_type == 0:  # Null shape
            geoms.append([])
        elif shape_type in (5, 15, 25):  # Polygon, PolygonZ, PolygonM
            # bbox (4 doubles = 32 bytes), num_parts (int), num_points (int)
            num_parts, num_points = struct.unpack_from("<ii", shp_bytes, pos + 36)
            parts = list(struct.unpack_from(f"<{num_parts}i", shp_bytes, pos + 44))
            pts_off = pos + 44 + num_parts * 4
            pts = [
                struct.unpack_from("<dd", shp_bytes, pts_off + i * 16)
                for i in range(num_points)
            ]
            rings = []
            for pi, start in enumerate(parts):
                end = parts[pi + 1] if pi + 1 < num_parts else num_points
                ring = [[pts[i][0], pts[i][1]] for i in range(start, end)]
                if len(ring) >= 3:
                    rings.append(ring)
            geoms.append(rings)
        else:
            geoms.append([])
        pos = rec_end
    return geoms


def load_features_from_input(path: str, encoding: str = "utf-8"):
    """Load list of (properties_dict, list_of_rings) from .zip, .shp, or .geojson/.json."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".geojson", ".json"):
        with open(path, "r", encoding="utf-8") as f:
            gj = json.load(f)
        out = []
        for feat in gj.get("features", []):
            props = feat.get("properties") or {}
            geom = feat.get("geometry") or {}
            gtype = geom.get("type")
            coords = geom.get("coordinates") or []
            rings = []
            if gtype == "Polygon":
                rings = coords
            elif gtype == "MultiPolygon":
                for poly in coords:
                    rings.extend(poly)
            if rings:
                out.append((props, rings))
        return out

    if ext == ".zip":
        with zipfile.ZipFile(path, "r") as zf:
            shp_names = [nm for nm in zf.namelist() if nm.lower().endswith(".shp")]
            if not shp_names:
                raise ValueError("No .shp file found inside ZIP archive.")
            shp_name = shp_names[0]
            base = shp_name[:-4]
            dbf_name = next((nm for nm in zf.namelist() if nm[:-4].lower() == base.lower() and nm.lower().endswith(".dbf")), None)
            if not dbf_name:
                raise ValueError(f"Matching .dbf file not found for {shp_name} inside ZIP.")
            shp_bytes = zf.read(shp_name)
            dbf_bytes = zf.read(dbf_name)
            cpg_name = next((nm for nm in zf.namelist() if nm[:-4].lower() == base.lower() and nm.lower().endswith(".cpg")), None)
            if cpg_name:
                cpg_txt = zf.read(cpg_name).decode("ascii", errors="ignore").strip()
                if cpg_txt:
                    encoding = cpg_txt
    elif ext == ".shp":
        base = path[:-4]
        dbf_path = base + ".dbf"
        if not os.path.exists(dbf_path):
            raise ValueError(f"Matching DBF not found: {dbf_path}")
        with open(path, "rb") as f:
            shp_bytes = f.read()
        with open(dbf_path, "rb") as f:
            dbf_bytes = f.read()
        cpg_path = base + ".cpg"
        if os.path.exists(cpg_path):
            with open(cpg_path, "r", encoding="ascii", errors="ignore") as f:
                cpg_txt = f.read().strip()
                if cpg_txt:
                    encoding = cpg_txt
    else:
        raise ValueError(f"Unsupported input format: {ext} (expected .zip, .shp, .geojson, or .json)")

    geoms = read_shp_polygons(shp_bytes)
    rows = read_dbf(dbf_bytes, encoding=encoding)
    if len(geoms) != len(rows):
        print(f"  [WARN] SHP record count ({len(geoms)}) != DBF record count ({len(rows)}); truncating to min.")
    count = min(len(geoms), len(rows))
    return [(rows[i], geoms[i]) for i in range(count) if geoms[i]]


def get_prop(props: dict, keys):
    lower_map = {str(k).lower(): v for k, v in props.items()}
    for k in keys:
        if k.lower() in lower_map and lower_map[k.lower()] not in (None, ""):
            return lower_map[k.lower()]
    return None


def parse_year_int(val):
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return int(val)
    m = re.match(r"^(-?\d+)", str(val).strip())
    return int(m.group(1)) if m else None


def build_unit_matcher():
    if not os.path.exists(DS_PATH):
        return {}
    with open(DS_PATH, "r", encoding="utf-8") as f:
        ds = json.load(f)
    m = {}
    for p in ds.get("provinces", []):
        pn = p["name"]
        for u in p.get("states", []):
            un = u["name"]
            full_key = f"{pn}|{un}"
            # Register strict canonical & 軍民/府 short forms ONLY if unambiguous
            for cand in {un, un.replace("軍民府", "府")}:
                nk = norm_key(cand)
                if nk in m and m[nk] != full_key:
                    m[nk] = None  # ambiguous -> never guess
                else:
                    m[nk] = full_key
    return {k: v for k, v in m.items() if v is not None}


def convert_chgis(input_path: str, year: int = 1582, tolerance: float = 0.015,
                  out_geojson: str = None, out_js: str = None, encoding: str = "utf-8"):
    raw_feats = load_features_from_input(input_path, encoding=encoding)
    matcher = build_unit_matcher()

    out_features = []
    matched_count = 0
    for props, rings in raw_feats:
        beg_yr = parse_year_int(get_prop(props, ["BEG_YR", "START_YR", "start_year", "BEG_YEAR"]))
        end_yr = parse_year_int(get_prop(props, ["END_YR", "END_YEAR", "end_year"]))
        # Apply temporal filter ONLY when years are present
        if beg_yr is not None and beg_yr > year:
            continue
        if end_yr is not None and end_yr < year:
            continue

        name_ft = get_prop(props, ["NAME_FT", "NAME_ZH", "name_zh", "NAME_CH", "NAME", "name"])
        name_py = get_prop(props, ["NAME_PY", "PINYIN", "name_en", "NAME_EN"])
        sys_id = get_prop(props, ["SYS_ID", "SYSTEM_ID", "id", "ID"])
        typ_ch = get_prop(props, ["TYPE_CH", "TYPE", "ADMIN_TYPE", "type"])

        matched_key = None
        if name_ft:
            nk = norm_key(name_ft)
            matched_key = matcher.get(nk)
            if not matched_key and not nk.endswith("府") and not nk.endswith("州"):
                matched_key = matcher.get(nk + "府")
        if matched_key:
            matched_count += 1

        simp_rings = []
        for r in rings:
            sr = rdp_ring(r, tolerance)
            if len(sr) >= 4:
                simp_rings.append(sr)
        if not simp_rings:
            continue

        out_features.append({
            "type": "Feature",
            "properties": {
                "sys_id": sys_id,
                "name": str(name_ft) if name_ft else "未詳",
                "name_py": name_py,
                "type": typ_ch,
                "beg_yr": beg_yr,
                "end_yr": end_yr,
                "matched_unit_key": matched_key,
            },
            "geometry": {
                "type": "MultiPolygon",
                "coordinates": [[r] for r in simp_rings],
            },
        })

    meta = {
        "loaded": len(out_features) > 0,
        "source": "CHGIS Version 6 (Harvard Fairbank Center / Fudan CHGS)",
        "baseline_year": year,
        "tolerance_deg": tolerance,
        "feature_count": len(out_features),
        "matched_unit_count": matched_count,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "license": "free for academic research, no commercial use, resale, or redistribution permitted",
        "note": "外部史料レイヤー。再配布禁止ライセンスのため公開サーバーへ同梱せずローカル環境でのみ使用すること。",
    }
    fc = {"type": "FeatureCollection", "meta": meta, "features": out_features}

    if out_geojson is None:
        out_geojson = os.path.join(ROOT, "data", f"chgis_ming_{year}.geojson")

    os.makedirs(os.path.dirname(os.path.abspath(out_geojson)), exist_ok=True)
    with open(out_geojson, "w", encoding="utf-8") as f:
        json.dump(fc, f, ensure_ascii=False, separators=(",", ":"))

    # JS output is opt-in only (private use); the default path is the local
    # GeoJSON override loaded from the browser.
    if out_js:
        os.makedirs(os.path.dirname(os.path.abspath(out_js)), exist_ok=True)
        with open(out_js, "w", encoding="utf-8") as f:
            f.write("window.CHGIS_MING_LAYER = " + json.dumps({"meta": meta, "features": out_features}, ensure_ascii=False, separators=(",", ":")) + ";\n")

    return meta, out_geojson, out_js


# ---------------- Synthetic Self-Test ----------------
def _write_synthetic_shp_zip(zip_path: str):
    """Create a tiny valid Polygon SHP + DBF inside a ZIP for self-testing."""
    # Two records: 順天府 (1582 active) and 廢府 (ended 1400 -> must be filtered out)
    polys = [
        [(115.8, 39.4), (116.4, 39.402), (117.0, 39.4), (117.0, 40.4), (115.8, 40.4), (115.8, 39.4)],
        [(110.0, 30.0), (111.0, 30.0), (111.0, 31.0), (110.0, 31.0), (110.0, 30.0)],
    ]
    records_data = []
    for rec_idx, ring in enumerate(polys, 1):
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        body = struct.pack("<i4dii", 5, min(xs), min(ys), max(xs), max(ys), 1, len(ring))
        body += struct.pack("<i", 0)
        for x, y in ring:
            body += struct.pack("<dd", x, y)
        rec_hdr = struct.pack(">ii", rec_idx, len(body) // 2)
        records_data.append(rec_hdr + body)

    total_len_bytes = 100 + sum(len(r) for r in records_data)
    shp_hdr = struct.pack(">iiiiiii", 9994, 0, 0, 0, 0, 0, total_len_bytes // 2)
    shp_hdr += struct.pack("<ii4d4d", 1000, 5, 110.0, 30.0, 117.0, 40.4, 0.0, 0.0, 0.0, 0.0)
    shp_bytes = shp_hdr + b"".join(records_data)

    # DBF: fields NAME_FT (C, 20), BEG_YR (N, 6), END_YR (N, 6)
    fields_spec = [("NAME_FT", "C", 20), ("BEG_YR", "N", 6), ("END_YR", "N", 6)]
    rec_len = 1 + sum(f[2] for f in fields_spec)
    hdr_len = 32 + 32 * len(fields_spec) + 1
    dbf_hdr = struct.pack("<BBBB IHH 20x", 3, 26, 12, 25, 2, hdr_len, rec_len)
    f_descs = b""
    for nm, ft, fl in fields_spec:
        f_descs += struct.pack("<11sc4xBB14x", nm.encode("ascii"), ft.encode("ascii"), fl, 0)
    dbf_rows = b""
    for nm, by, ey in [("順天府", 1403, 1911), ("舊廢府", 1200, 1400)]:
        row = b" "
        row += nm.encode("utf-8").ljust(20, b" ")
        row += f"{by:>6d}".encode("ascii")
        row += f"{ey:>6d}".encode("ascii")
        dbf_rows += row
    dbf_bytes = dbf_hdr + f_descs + b"\x0D" + dbf_rows + b"\x1A"

    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("test_pref.shp", shp_bytes)
        zf.writestr("test_pref.dbf", dbf_bytes)
        zf.writestr("test_pref.cpg", "UTF-8")


def run_self_test():
    with tempfile.TemporaryDirectory() as tmp:
        zpath = os.path.join(tmp, "chgis_test.zip")
        gj_in = os.path.join(tmp, "chgis_in.geojson")
        gj_out = os.path.join(tmp, "out_shp.geojson")
        js_out = os.path.join(tmp, "out_shp.js")
        gj_out2 = os.path.join(tmp, "out_gj.geojson")
        js_out2 = os.path.join(tmp, "out_gj.js")

        # Test 1: SHP+DBF ZIP
        _write_synthetic_shp_zip(zpath)
        meta1, _, _ = convert_chgis(zpath, year=1582, tolerance=0.015, out_geojson=gj_out, out_js=js_out)
        assert meta1["feature_count"] == 1, f"Expected 1 active feature in 1582, got {meta1}"
        assert meta1["matched_unit_count"] == 1, f"Expected 順天府 matched, got {meta1}"
        d1 = json.load(open(gj_out, encoding="utf-8"))
        assert d1["features"][0]["properties"]["matched_unit_key"] == "北直|順天府"
        # Verify RDP removed collinear midpoint (116.4, 39.402) within tol 0.015 -> 5 coords instead of 6
        assert len(d1["features"][0]["geometry"]["coordinates"][0][0]) == 5, "RDP did not simplify collinear vertex!"

        # Test 2: GeoJSON input with Simplified Chinese name (真定府)
        sample_gj = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"NAME_CH": "真定府", "BEG_YR": 1369, "END_YR": 1723},
                    "geometry": {"type": "Polygon", "coordinates": [[[114.0, 37.5], [115.2, 37.5], [115.2, 38.6], [114.0, 38.6], [114.0, 37.5]]]},
                }
            ],
        }
        with open(gj_in, "w", encoding="utf-8") as f:
            json.dump(sample_gj, f, ensure_ascii=False)
        meta2, _, _ = convert_chgis(gj_in, year=1582, tolerance=0.015, out_geojson=gj_out2, out_js=js_out2)
        assert meta2["feature_count"] == 1 and meta2["matched_unit_count"] == 1, f"GeoJSON test failed: {meta2}"
        print("SELF-TEST PASSED: SHP+DBF ZIP, CPG UTF-8, temporal filter, RDP simplification, GeoJSON, and ReadshiData matching all verified.")


def main():
    ap = argparse.ArgumentParser(description="Convert CHGIS v6 SHP/ZIP or GeoJSON into lightweight Ming boundary layers.")
    ap.add_argument("input", nargs="?", help="Path to CHGIS .zip, .shp, or .geojson file")
    ap.add_argument("--year", type=int, default=1582, help="Ming baseline year filter (default: 1582)")
    ap.add_argument("--tolerance", type=float, default=0.015, help="RDP simplification tolerance in degrees (default: 0.015)")
    ap.add_argument("--encoding", default="utf-8", help="DBF character encoding fallback (default: utf-8)")
    ap.add_argument("--out-geojson", default=None, help="Output GeoJSON path")
    ap.add_argument("--out-js", default=None, help="Optional JS layer path (private use only; default: none)")
    ap.add_argument("--self-test", action="store_true", help="Run synthetic unit tests")
    args = ap.parse_args()

    if args.self_test:
        run_self_test()
        return

    if not args.input:
        ap.error("Provide an input file path (.zip, .shp, .geojson) or --self-test")

    meta, out_gj, out_js = convert_chgis(
        args.input,
        year=args.year,
        tolerance=args.tolerance,
        out_geojson=args.out_geojson,
        out_js=args.out_js,
        encoding=args.encoding,
    )
    print(f"Converted CHGIS layer (year={meta['baseline_year']}):")
    print(f"  features: {meta['feature_count']} (matched to ReadshiData: {meta['matched_unit_count']})")
    print(f"  GeoJSON : {out_gj}")
    if out_js:
        print(f"  JS layer: {out_js}")
    print(f"  LICENSE : {meta['license']} (do NOT redistribute publicly)")
    print("  UI      : 「出典レイヤー」→「ローカルGeoJSONで上書き」で上記GeoJSONを読み込んでください。")


if __name__ == "__main__":
    main()
