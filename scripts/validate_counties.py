#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Validation suite for `js/county_points_data.js` (1,171 Ming county points layer).
Exits non-zero if any critical invariant fails.
"""

import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DS_PATH = os.path.join(ROOT, "data", "readshi_dataset.json")
CJS_PATH = os.path.join(ROOT, "js", "county_points_data.js")
MAX_RADIUS_KM = 260.0


def haversine_km(lng1, lat1, lng2, lat2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def main():
    errors = []
    ds = json.load(open(DS_PATH, encoding="utf-8"))
    raw = open(CJS_PATH, encoding="utf-8").read()
    cdata = json.loads(raw.split("=", 1)[1].rstrip("; \r\n"))

    counties = cdata.get("counties", [])
    meta = cdata.get("meta", {})

    # Parent fu coordinate lookup
    fu_coords = {}
    expected_keys = []
    for p in ds["provinces"]:
        for u in p["states"]:
            fu_coords[(p["name"], u["name"])] = (u.get("lng"), u.get("lat"))
            for c in u.get("counties", []):
                expected_keys.append((p["name"], u["name"], c.get("parent_zhou"), c["name"]))

    if len(counties) != 1171:
        errors.append(f"Expected 1171 counties, got {len(counties)}")
    if len(counties) != len(expected_keys):
        errors.append(f"County count mismatch vs readshi_dataset.json: {len(counties)} vs {len(expected_keys)}")

    under_zhou = sum(1 for c in counties if c.get("parent_zhou"))
    if under_zhou != 299:
        errors.append(f"Expected 299 under-zhou counties, got {under_zhou}")

    if meta.get("total") != len(counties):
        errors.append(f"meta.total ({meta.get('total')}) != len(counties) ({len(counties)})")

    for i, c in enumerate(counties):
        for req in ("coords_verified", "needs_verification", "coord_basis", "province", "fu", "name"):
            if req not in c:
                errors.append(f"County[{i}] missing '{req}'")
        if not isinstance(c.get("coords_verified"), bool) or not isinstance(c.get("needs_verification"), bool):
            errors.append(f"County[{i}] ({c.get('name')}) bool flags invalid")

        lng, lat = c.get("lng"), c.get("lat")
        if lng is None or lat is None:
            if c.get("coords_verified") is not False or c.get("needs_verification") is not True:
                errors.append(f"Null-coord county {c['fu']}/{c['name']} must have coords_verified=False & needs_verification=True")
        else:
            flng, flat = fu_coords.get((c["province"], c["fu"]), (None, None))
            if flng is not None and flat is not None:
                km = haversine_km(flng, flat, lng, lat)
                if km > MAX_RADIUS_KM + 0.1:
                    errors.append(f"Spatial guard violated: {c['province']}/{c['fu']}/{c['name']} is {km:.1f}km from parent fu!")

    print("=== COUNTY VALIDATION REPORT ===")
    print(f"  Total: {len(counties)} (under_zhou={under_zhou}, direct_fu={len(counties)-under_zhou})")
    print(f"  Placed: {meta.get('placed_count')} | coords_verified: {meta.get('coords_verified')} | needs_verification: {meta.get('needs_verification')} | null: {meta.get('unverified_null')}")
    print(f"  Errors: {len(errors)}")
    for e in errors[:15]:
        print("   [ERROR]", e)

    if errors:
        sys.exit(1)
    print("ALL COUNTY ASSERTIONS PASSED.")


if __name__ == "__main__":
    main()
