#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build js/chgis_ming_layer.js from the open-licensed Wikimedia Commons SVG.

Source
------
File:China Ming-Dynastie zh-Hant.svg
  Author : Furfur (Wikimedia Commons)
  License: CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)
  Derived from: File:Ming Dynasty Administrative division.jpg by Jason22 (CC BY 2.5)
  URL    : https://commons.wikimedia.org/wiki/File:China_Ming-Dynastie_zh-Hant.svg

The SVG has no graticule.  Its 15 metropolitan/provincial fill paths
(両京十三省) are extracted, georeferenced from SVG pixel space to
longitude/latitude with a smoothing thin-plate spline fitted to 30
control points (cities + coastal landmarks), simplified, and written
out as a browser-ready GeoJSON layer (window.CHGIS_MING_LAYER).

The original SVG is Yongle-era (1407-1428).  Only the 15 regular
provinces (北直隷・南直隷 + 13 布政使司) are included; 交州, 奴兒干都司,
遼陽都司, 哈密, 烏斯藏都司, 朵甘都司 are intentionally omitted.

Requires: svgpathtools, shapely, scipy, numpy
Usage:
    python scripts/build_ming_boundary_layer.py [path/to/China_Ming-Dynastie_zh-Hant.svg] [out.js]
"""
from __future__ import annotations

import json
import os
import sys
import xml.etree.ElementTree as ET

import numpy as np
from scipy.interpolate import RBFInterpolator
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union
from svgpathtools import parse_path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SVG = os.path.join(ROOT, "data", "China_Ming-Dynastie_zh-Hant.svg")
DEFAULT_OUT = os.path.join(ROOT, "js", "chgis_ming_layer.js")

SOURCE_URL = "https://commons.wikimedia.org/wiki/File:China_Ming-Dynastie_zh-Hant.svg"
LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
DERIVED_FROM_URL = "https://commons.wikimedia.org/wiki/File:Ming_Dynasty_Administrative_division.jpg"

# (province_key used by ReadshiData, display name in the SVG, fill path indices)
PROVINCES = [
    ("北直", "北直隷", [20]),
    ("南直", "南直隷", [16]),
    ("山東", "山東", [15]),
    ("山西", "山西", [24]),
    ("河南", "河南", [21]),
    ("陝西", "陝西", [31]),
    ("四川", "四川", [30]),
    ("湖廣", "湖廣", [26]),
    ("江西", "江西", [17]),
    ("浙江", "浙江", [9]),
    ("福建", "福建", [13]),
    # 廣東 = mainland + Hainan island (瓊州府) + the coastal Leizhou/Lianzhou piece
    ("廣東", "廣東", [22, 23, 25]),
    ("廣西", "廣西", [33]),
    ("雲南", "雲南", [34]),
    ("貴州", "貴州", [27]),
]

# Control points: (label, svg_x, svg_y, lng, lat, use)
#   1 = city marker printed on the SVG whose modern location is well known
#   2 = coastal / edge landmark read from the SVG outline (used to pin the
#       coast, Hainan and Leizhou peninsula where the hand-drawn source is
#       locally compressed)
#   0 = known printed marker, not used for fitting (its placement in the
#       source is schematic or it lies outside the 15-province area)
CONTROL_POINTS = [
    ("瀋陽", 739.614, 274.177, 123.43, 41.80, 1),
    ("順天府", 652.019, 325.776, 116.40, 39.90, 1),
    ("宣府", 629.862, 315.521, 115.00, 40.82, 1),
    ("薊州", 676.009, 320.762, 117.41, 40.05, 1),
    ("濟南", 673.317, 384.335, 117.00, 36.67, 1),
    ("大同", 588.434, 319.933, 113.30, 40.08, 1),
    ("太原", 608.573, 371.376, 112.55, 37.87, 1),
    ("開封", 644.228, 423.505, 114.35, 34.80, 1),
    ("應天府", 715.100, 460.647, 118.80, 32.06, 1),
    ("杭州", 739.851, 485.438, 120.15, 30.27, 1),
    ("武昌", 654.366, 501.552, 114.30, 30.55, 1),
    ("南昌", 684.317, 528.517, 115.86, 28.68, 1),
    ("福州", 743.583, 561.456, 119.30, 26.08, 1),
    ("廣州", 655.821, 629.157, 113.26, 23.13, 1),
    ("桂林", 600.237, 599.493, 110.29, 25.27, 1),
    ("雲南", 478.626, 611.763, 102.71, 25.04, 1),
    ("貴陽", 541.443, 582.745, 106.63, 26.65, 1),
    ("成都", 496.830, 512.784, 104.07, 30.67, 1),
    ("西寧", 462.893, 414.387, 101.78, 36.62, 1),
    ("西安", 562.726, 443.491, 108.94, 34.34, 1),
    ("交阯", 528.170, 681.074, 105.85, 21.03, 1),
    ("遼陽", 734.738, 287.331, 123.17, 41.27, 1),
    ("甘州", 422.978, 362.685, 100.45, 38.93, 1),
    # coastal / edge controls
    ("成山角", 749.2, 356.3, 122.70, 37.40, 2),
    ("山海關", 702.5, 316.0, 119.75, 40.00, 2),
    ("長江口", 764.4, 468.6, 121.90, 31.40, 2),
    ("粵東海岸", 716.4, 613.2, 117.00, 23.40, 2),
    ("雷州半島南端", 608.3, 688.2, 110.10, 20.25, 2),
    ("瓊州北岸", 620.1, 689.1, 110.60, 20.10, 2),
    ("瓊州南端", 603.0, 723.6, 109.50, 18.25, 2),
    # known but excluded (schematic placement / outside scope)
    ("拉薩", 289.580, 527.842, 91.12, 29.65, 0),
    ("寧夏", 520.845, 364.703, 106.27, 38.47, 0),
    ("固原", 515.805, 404.837, 106.24, 36.00, 0),
    ("延綏", 568.806, 390.836, 109.73, 38.28, 0),
    ("哈密", 320.602, 295.538, 93.51, 42.83, 0),
    ("榆木川", 648.503, 278.875, 116.50, 42.20, 0),
    ("建州", 772.438, 223.374, 125.00, 42.50, 0),
]

SMOOTHING = 0.01          # thin-plate spline smoothing (normalised SVG units)
SIMPLIFY_DEG = 0.025      # Douglas-Peucker tolerance in degrees (~2.5 km)
MIN_POLY_AREA = 0.004     # drop tiny slivers (deg^2)


def find_group(el, group_id):
    for child in el:
        if child.attrib.get("id") == group_id:
            return child
        found = find_group(child, group_id)
        if found is not None:
            return found
    return None


def path_to_geometry(d):
    """Flatten an SVG path into a shapely polygonal geometry in SVG pixels."""
    path = parse_path(d)
    polygons = []
    for sub in path.continuous_subpaths():
        pts = []
        for seg in sub:
            n = max(2, min(60, int(seg.length(error=1e-3) / 1.5) + 1))
            for k in range(n):
                z = seg.point(k / n)
                pts.append((z.real, z.imag))
        z = sub[-1].end
        pts.append((z.real, z.imag))
        if len(pts) < 4:
            continue
        pg = Polygon(pts)
        if not pg.is_valid:
            pg = pg.buffer(0)
        if pg.area > 1.0:
            polygons.append(pg)
    return unary_union(polygons)


def build_georeferencer():
    arr = np.array([p[1:5] for p in CONTROL_POINTS], dtype=float)
    use = np.array([p[5] for p in CONTROL_POINTS], dtype=int) >= 1
    src_xy = (arr[use, :2] - [550.0, 450.0]) / 250.0
    dst_ll = arr[use, 2:4]
    rbf = RBFInterpolator(src_xy, dst_ll, kernel="thin_plate_spline", smoothing=SMOOTHING)

    def to_ll(points):
        xy = (np.asarray(points, dtype=float) - [550.0, 450.0]) / 250.0
        return rbf(xy)

    return to_ll


def project_geometry(geom, to_ll):
    """Transform a shapely geometry from SVG pixels to lon/lat and simplify."""
    parts = list(geom.geoms) if isinstance(geom, MultiPolygon) else [geom]
    out = []
    for part in parts:
        if not isinstance(part, Polygon):
            continue
        exterior = to_ll(np.array(part.exterior.coords))
        # Drop the duplicated closing vertex before rebuilding.
        ext = [tuple(p) for p in exterior[:-1]]
        if len(ext) < 3:
            continue
        pg = Polygon(ext)
        if not pg.is_valid:
            pg = pg.buffer(0)
        pg = pg.simplify(SIMPLIFY_DEG, preserve_topology=True)
        if pg.is_empty:
            continue
        for sub in (list(pg.geoms) if isinstance(pg, MultiPolygon) else [pg]):
            if not isinstance(sub, Polygon) or sub.area < MIN_POLY_AREA:
                continue
            ring = [[round(x, 3), round(y, 3)] for x, y in sub.exterior.coords]
            if len(ring) >= 4:
                out.append(ring)
    return out


def main():
    svg_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SVG
    out_path = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_OUT
    if not os.path.exists(svg_path):
        raise SystemExit(
            f"SVG not found: {svg_path}\n"
            f"Download it from {SOURCE_URL} and pass its path as the first argument."
        )

    root = ET.parse(svg_path).getroot()
    flaechen = find_group(root, "Flächen1")
    if flaechen is None:
        raise SystemExit("Could not find <g id=\"Flächen1\"> in the SVG")
    fills = [c for c in flaechen if c.tag.endswith("path")]
    to_ll = build_georeferencer()

    features = []
    total_pts = 0
    for prov_key, display_name, indices in PROVINCES:
        geom_svg = unary_union([path_to_geometry(fills[i].attrib["d"]) for i in indices])
        rings = project_geometry(geom_svg, to_ll)
        if not rings:
            raise SystemExit(f"No polygon produced for {display_name}")
        if len(rings) == 1:
            geometry = {"type": "Polygon", "coordinates": [rings[0]]}
        else:
            geometry = {"type": "MultiPolygon", "coordinates": [[r] for r in rings]}
        total_pts += sum(len(r) for r in rings)
        features.append({
            "type": "Feature",
            "properties": {
                "name": display_name,
                "province_key": prov_key,
                "matched_province": prov_key,
                "kind": "ming_province",
                "boundary_kind": "open_license_ming_province",
                "beg_yr": 1368,
                "end_yr": 1644,
                "source": "Wikimedia Commons / Furfur, China Ming-Dynastie zh-Hant.svg",
                "license": "CC BY-SA 4.0",
                "note": "1407–1428年頃の原図から抽出した両京十三省の概略境界（ジオリファレンス・簡略化済）",
            },
            "geometry": geometry,
        })
        xs = [p[0] for r in rings for p in r]
        ys = [p[1] for r in rings for p in r]
        print(f"  {display_name:4s} {geometry['type']:12s} parts={len(rings)} pts={sum(len(r) for r in rings):4d} bbox=({min(xs):.2f},{min(ys):.2f})-({max(xs):.2f},{max(ys):.2f})")

    meta = {
        "loaded": True,
        "dataset": "ming_border_provinces_15",
        "title": "明代両京十三省 概略境界",
        "source": "Wikimedia Commons『China Ming-Dynastie zh-Hant』（Furfur 作・CC BY-SA 4.0、Jason22『Ming Dynasty Administrative division.jpg』CC BY 2.5 に基づく）",
        "source_short": "Wikimedia Commons「China Ming-Dynastie zh-Hant」Furfur作・CC BY-SA 4.0",
        "source_url": SOURCE_URL,
        "author": "Furfur",
        "license": "CC BY-SA 4.0",
        "license_url": LICENSE_URL,
        "derived_from": "Ming Dynasty Administrative division.jpg (Jason22, CC BY 2.5)",
        "derived_from_url": DERIVED_FROM_URL,
        "baseline_year": None,
        "period_label": "明代両京十三省",
        "source_period": "1407–1428年頃",
        "feature_count": len(features),
        "geometry_level": "province",
        "georeference": "thin-plate spline (30 control points, smoothing=0.01), simplified 0.025°",
        "note": "原図の両京十三省（北直隷・南直隷・山東・山西・河南・陝西・四川・湖廣・江西・浙江・福建・廣東・廣西・雲南・貴州）のみを抽出し、緯経度へジオリファレンスして簡略化した概略境界です。交州・奴兒干都司・遼陽都司・哈密・烏斯藏都司・朵甘都司は含みません。原図は1407–1428年頃の行政区画図であり、1600年時点の厳密な境界を保証するものではありません。",
    }
    payload = {"meta": meta, "features": features}

    header = """/**
 * 明代両京十三省 概略境界レイヤー（オープンライセンス）
 *
 * 原典: Wikimedia Commons "China Ming-Dynastie zh-Hant.svg"
 *   Author : Furfur (https://commons.wikimedia.org/wiki/User:Furfur)
 *   License: CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)
 *   Source : https://commons.wikimedia.org/wiki/File:China_Ming-Dynastie_zh-Hant.svg
 *   Based on: "Ming Dynasty Administrative division.jpg" by Jason22 (CC BY 2.5)
 *
 * 改変内容: 原図の両京十三省（15省）の塗りパスを抽出し、都市・海岸の
 * 30制御点による薄板スプラインで SVG 座標から緯経度へジオリファレンス、
 * 簡略化したうえで GeoJSON 化しました。交州・奴兒干等都司は除外しています。
 * 本ファイル（派生データ）は CC BY-SA 4.0 で提供されます。
 *
 * 生成スクリプト: scripts/build_ming_boundary_layer.py
 */
"""
    js = header + "window.CHGIS_MING_LAYER = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n"
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(js)
    print(f"Wrote {out_path}: {len(js):,} bytes, {len(features)} features, {total_pts} vertices")


if __name__ == "__main__":
    main()
