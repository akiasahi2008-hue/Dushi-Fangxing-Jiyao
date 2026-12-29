#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build verified 『讀史方輿紀要』 GIS dataset strictly from cached Wikisource raw texts.
NO guessing or fabrication: anything that cannot be matched/verified against Wikisource
is explicitly emitted as null / "未確認".

Inputs:
  - data/wikisource_raw.json
  - data/ming_seat_coords.json

Outputs:
  - data/readshi_dataset.json
  - js/readshi_data.js
  - data/audit_report.json
"""

import json
import math
import os
import re
import sys
import urllib.parse
from datetime import datetime, timezone

try:
    from opencc import OpenCC
    _S2T = OpenCC("s2t")
except ImportError:
    raise SystemExit("opencc is required. Install with: pip install opencc-python-reimplemented")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_PATH = os.path.join(ROOT, "data", "wikisource_raw.json")
COORDS_PATH = os.path.join(ROOT, "data", "ming_seat_coords.json")
OUT_JSON = os.path.join(ROOT, "data", "readshi_dataset.json")
OUT_JS = os.path.join(ROOT, "js", "readshi_data.js")
OUT_AUDIT = os.path.join(ROOT, "data", "audit_report.json")

# Ming li conversion used ONLY for provisional geometry & sanity cross-checks
LI_TO_KM = 0.576
BEIJING_COORD = (116.40, 39.90)
NANJING_COORD = (118.78, 32.04)

# Original 171 units (pre-rebuild) for deterministic legacy_5 vs restored_7 tracking
LEGACY_171_SET = {
    "北直|順天府", "北直|保定府", "北直|河間府", "北直|真定府", "北直|順德府",
    "北直|廣平府", "北直|大名府", "北直|永平府", "北直|萬全都指揮使司",
    "南直|應天府", "南直|鳳陽府", "南直|淮安府", "南直|揚州府", "南直|蘇州府",
    "南直|松江府", "南直|常州府", "南直|鎮江府", "南直|廬州府", "南直|安慶府",
    "南直|池州府", "南直|寧國府", "南直|徽州府",
    "山東|濟南府", "山東|兗州府", "山東|東昌府", "山東|青州府", "山東|萊州府",
    "山東|登州府", "山東|遼東都指揮使司",
    "山西|太原府", "山西|平陽府", "山西|汾州府", "山西|潞安府", "山西|大同府",
    "河南|開封府", "河南|河南府", "河南|懷慶府", "河南|衛輝府", "河南|彰德府",
    "河南|歸德府", "河南|汝寧府", "河南|南陽府",
    "陝西|西安府", "陝西|鳳翔府", "陝西|漢中府", "陝西|延安府", "陝西|慶陽府",
    "陝西|平涼府", "陝西|鞏昌府", "陝西|臨洮府", "陝西|陝西行都指揮使司",
    "四川|成都府", "四川|保寧府", "四川|順慶府", "四川|夔州府", "四川|重慶府",
    "四川|遵義府", "四川|敘州府", "四川|龍安府", "四川|馬湖府", "四川|鎮雄軍民府",
    "四川|烏蒙軍民府", "四川|烏撒軍民府", "四川|東川軍民府", "四川|四川行都指揮使司",
    "湖廣|武昌府", "湖廣|漢陽府", "湖廣|黃州府", "湖廣|承天府", "湖廣|德安府",
    "湖廣|岳州府", "湖廣|荊州府", "湖廣|襄陽府", "湖廣|鄖陽府", "湖廣|長沙府",
    "湖廣|常德府", "湖廣|衡州府", "湖廣|永州府", "湖廣|寶慶府", "湖廣|辰州府",
    "江西|南昌府", "江西|瑞州府", "江西|南康府", "江西|九江府", "江西|饒州府",
    "江西|廣信府", "江西|建昌府", "江西|撫州府", "江西|吉安府", "江西|臨江府",
    "江西|袁州府", "江西|贛州府", "江西|南安府",
    "浙江|杭州府", "浙江|嚴州府", "浙江|嘉興府", "浙江|湖州府", "浙江|紹興府",
    "浙江|寧波府", "浙江|台州府", "浙江|金華府", "浙江|衢州府", "浙江|處州府",
    "浙江|溫州府",
    "福建|福州府", "福建|興化府", "福建|建寧府", "福建|延平府", "福建|汀州府",
    "福建|邵武府", "福建|泉州府", "福建|漳州府",
    "廣東|廣州府", "廣東|肇慶府", "廣東|韶州府", "廣東|南雄府", "廣東|惠州府",
    "廣東|潮州府", "廣東|高州府", "廣東|雷州府", "廣東|廉州府", "廣東|瓊州府",
    "廣西|桂林府", "廣西|平樂府", "廣西|梧州府", "廣西|潯州府", "廣西|柳州府",
    "廣西|慶遠府", "廣西|南寧府", "廣西|太平府", "廣西|思恩軍民府", "廣西|鎮安府",
    "廣西|思明府",
    "雲南|雲南府", "雲南|曲靖軍民府", "雲南|尋甸府", "雲南|臨安府", "雲南|澂江府",
    "雲南|廣西府", "雲南|廣南府", "雲南|元江軍民府", "雲南|楚雄府", "雲南|姚安軍民府",
    "雲南|武定軍民府", "雲南|景東府", "雲南|鎮沅府", "雲南|大理府", "雲南|鶴慶軍民府",
    "雲南|麗江軍民府", "雲南|永寧府", "雲南|瀾滄衛軍民指揮使司", "雲南|永昌軍民府",
    "雲南|蒙化府", "雲南|順寧府", "雲南|孟定府", "雲南|孟艮府",
    "貴州|貴陽軍民府", "貴州|安順軍民府", "貴州|普安衛", "貴州|都勻府", "貴州|平越軍民府",
    "貴州|黎平府", "貴州|五開衛", "貴州|思南府", "貴州|思州府", "貴州|鎮遠府",
    "貴州|銅仁府", "貴州|石阡府", "貴州|安莊衛", "貴州|畢節衛", "貴州|赤水衛",
}

# Exact verified volume corrections for Guizhou garrisons inside Vol 121 (not Vol 123)
GUIZHOU_VOL121_WEIS = {"普安衛", "五開衛"}

# Yunnan tusi units recorded inside appendix Vol 119 (車里等各羈縻土司附)
YUNNAN_APPENDIX_119_UNITS = {
    "南甸宣撫司", "干崖宣撫司", "隴川宣撫司", "孟定府", "耿馬安撫司", "孟艮府", "孟密宣撫司",
}

# 封域巻の字下げでは直隸州と区別できない屬州（原典本文で所属先が明記されているもの）
SUBORDINATE_TOC_UNITS = {
    ("雲南", "雲州"): ("順寧府", "卷113封域では順寧府の屬州（順寧府「屬州一」）として列挙、卷118本文にも「屬順寧府」と明記。トップレベル集計からは除外し、四至等の詳細は卷118の獨立見出しから順寧府の屬州項目へ保持。"),
}

# Verified Wikisource line-level evidence for structural missing sizhi (no guessing!)
STRUCTURAL_SIZHI_EVIDENCE = {
    "雲南|瀾滄衛軍民指揮使司": {"kind": "no_sizhi_same_city_or_ref", "vol": 117, "line": 367, "note": "卷117に「與北勝州同城。」のみ記載（独立四至なし）"},
    "貴州|普安衛": {"kind": "no_sizhi_same_city_or_ref", "vol": 121, "line": 387, "note": "卷121に「州治西南。洪武二十二年建…領守御所四。」のみ記載（独立四至なし）"},
    "貴州|五開衛": {"kind": "no_sizhi_same_city_or_ref", "vol": 121, "line": 769, "note": "卷121に「在府治北。洪武十八年建，隸湖廣都司。」のみ記載（独立四至なし）"},
    "貴州|烏撒衛": {"kind": "no_sizhi_same_city_or_ref", "vol": 123, "line": 241, "note": "卷123に「在烏撒府治南。…今詳見四川烏撒軍民府。」のみ記載（他府参照）"},
    "貴州|永寧衛": {"kind": "no_sizhi_same_city_or_ref", "vol": 123, "line": 245, "note": "卷123に「在永寧司治西南。…今詳見四川永寧宣慰司。」のみ記載（他司参照）"},
    "雲南|耿馬安撫司": {"kind": "no_sizhi_same_city_or_ref", "vol": 119, "line": 167, "note": "卷119（孟定府附見）に「府北百里。」のみ記載（独立四至なし）"},
    "雲南|孟定府": {"kind": "tusi_boundary_no_li", "vol": 119, "line": 155, "note": "卷119（原文：孟定禦夷府）に至先4方位と布政司「一十八程」のみ記載（里数なし）"},
    "雲南|孟艮府": {"kind": "tusi_boundary_no_li", "vol": 119, "line": 173, "note": "卷119（原文：孟艮禦夷府）に至先4方位と布政司「三十八程」のみ記載（里数なし）"},
    "雲南|南甸宣撫司": {"kind": "tusi_boundary_no_li", "vol": 119, "line": 91, "note": "卷119に至先4方位と布政司「二十二程」のみ記載（里数なし）"},
    "雲南|干崖宣撫司": {"kind": "tusi_boundary_no_li", "vol": 119, "line": 111, "note": "卷119に至先3記述と布政司「二十三程」のみ記載（里数なし）"},
    "雲南|隴川宣撫司": {"kind": "tusi_boundary_no_li", "vol": 119, "line": 131, "note": "卷119に至先4方位と布政司「六十六程」のみ記載（里数なし）"},
    "雲南|孟密宣撫司": {"kind": "tusi_boundary_no_li", "vol": 119, "line": 213, "note": "卷119に至先3方位と布政司「三十三程」のみ記載（里数なし）"},
}

PROV_JA_MAP = {
    "北直": "明代の首都・北京（順天府）を中心とする北直隸（京師）。",
    "南直": "明初の故都・南京（應天府）を中心とする南直隸。",
    "山東": "泰山を抱き渤海・黃海に臨む山東布政使司（遼東都司を含む）。",
    "山西": "太行山以西・黃河以東の山西布政使司。北邊防衛の要衝。",
    "河南": "黃河中流域、開封府・河南府を擁する河南布政使司。",
    "陝西": "關中平原および甘肅河西・北邊諸鎮を含む陝西布政使司。",
    "四川": "巴蜀・長江上流域および西南邊境土司・建昌行都司を含む四川布政使司。",
    "湖廣": "長江中流域・洞庭湖周辺（現湖北・湖南）の湖廣布政使司。",
    "江西": "鄱陽湖・贛江流域の江西布政使司。",
    "浙江": "錢塘江流域・東海沿岸の浙江布政使司。",
    "福建": "武夷山以東・東南沿岸の福建布政使司。",
    "廣東": "珠江流域・南海沿岸（瓊州を含む）の廣東布政使司。",
    "廣西": "嶺南西部・西江上流域（羈縻土府州を含む）の廣西布政使司。",
    "雲南": "西南邊疆・滇池・洱海周辺の雲南布政使司。",
    "貴州": "黔山萬壑・府州と諸衛所・土司が錯綜する貴州布政使司。",
}

# Variant normalization for MATCHING keys only (never mutates *_raw text!)
VARIANT_MAP = str.maketrans({
    "鎭": "鎮", "衞": "衛", "兖": "兗", "眞": "真", "甯": "寧",
    "臯": "皋", "户": "戶", "戸": "戶", "裡": "里", "裏": "里",
    "臺": "台", "臺": "台", "罋": "甕", "禄": "祿", "寜": "寧",
    "爲": "為", "泝": "溯", "凉": "涼", "黃": "黃", "黄": "黃",
    "吳": "吳", "吴": "吳", "廣": "廣", "广": "廣", "歸": "歸",
    "帰": "歸", "衛": "衛", "卫": "衛", "縣": "縣", "县": "縣",
    "州": "州", "府": "府", "司": "司", "鎮": "鎮", "镇": "鎮",
    "關": "關", "关": "關", "開": "開", "开": "開", "陽": "陽",
    "阳": "陽", "陰": "陰", "阴": "陰", "漢": "漢", "汉": "漢",
    "華": "華", "华": "華", "鳳": "鳳", "凤": "鳳", "慶": "慶",
    "庆": "慶", "順": "順", "顺": "順", "興": "興", "兴": "興",
    "臨": "臨", "临": "臨", "鞏": "鞏", "巩": "鞏", "寶": "寶",
    "宝": "寶", "懷": "懷", "怀": "懷", "澤": "澤", "泽": "澤",
    "遼": "遼", "辽": "遼", "濟": "濟", "济": "濟", "東": "東",
    "东": "東", "國": "國", "国": "國", "進": "進", "进": "進",
    "鄖": "鄖", "郧": "鄖", "撫": "撫", "抚": "撫", "饒": "饒",
    "饶": "饒", "贛": "贛", "赣": "贛", "溫": "溫", "温": "溫",
    "處": "處", "处": "處", "嚴": "嚴", "严": "嚴", "紹": "紹",
    "绍": "紹", "揚": "揚", "扬": "揚", "廬": "廬", "庐": "廬",
    "蘇": "蘇", "苏": "蘇", "應": "應", "应": "應", "間": "間",
    "间": "間", "萬": "萬", "万": "萬", "雲": "雲", "云": "雲",
    "貴": "貴", "贵": "貴", "鶴": "鶴", "鹤": "鶴", "麗": "麗",
    "丽": "麗", "澂": "澂", "澄": "澂", "尋": "尋", "寻": "尋",
    "龍": "龍", "龙": "龍", "銅": "銅", "铜": "銅", "黎": "黎",
    "鎮": "鎮", "銅": "銅", "淵": "淵", "淵": "淵", "淵": "淵",
    "陝": "陝", "陕": "陝", "陝": "陝", "陜": "陝", "榆": "榆",
    "楡": "榆", "洮": "洮", "岷": "岷", "涼": "涼", "涼": "涼",
    "豐": "豐", "丰": "豐", "榮": "榮", "荣": "榮", "樂": "樂",
    "乐": "樂", "邊": "邊", "边": "邊", "風": "風",  # note: keep 風 separate below!
    "敍": "敘", "叙": "敘", "漷": "漷", "澺": "澺",
})
# Undo accidental 風->風 (already identity) - safe.
# Actually handle typo 風陽縣 -> 鳳陽縣 carefully only in county check.


def norm_match(s: str) -> str:
    if not s:
        return ""
    t = _S2T.convert(s)
    t = t.translate(VARIANT_MAP)
    t = re.sub(r"[\s　・‧•·,，。；;、()（）\[\]「」『』《》〈〉\-—]", "", t)
    return t


def clean_unit_key(s: str) -> str:
    """Canonical matching key for a unit name (normalizes 行都司/都司/都指揮使司/軍民府)."""
    k = norm_match(s)
    k = k.replace("行都指揮使司", "行都司").replace("都指揮使司", "都司")
    # Also normalize 萬全行都司 <-> 萬全都司, 遼東行都司 <-> 遼東都司
    k = k.replace("遼東行都司", "遼東都司").replace("萬全行都司", "萬全都司")
    k = k.replace("建昌行都司", "四川行都司")
    return k


def strip_wiki_markup(text: str, keep_annot: bool = True) -> str:
    """Convert MediaWiki markup into readable plain text while preserving wording."""
    if not text:
        return ""
    t = text
    # Handle language converter -{zh:...;...}- or -{云}-
    def _conv(m):
        inner = m.group(1)
        if ";" in inner:
            for part in inner.split(";"):
                if ":" in part:
                    return part.split(":", 1)[1]
            return inner.split(";")[-1]
        return inner
    t = re.sub(r"-\{([^}]*)\}-", _conv, t)
    # Handle [[target|label]] and [[target]]
    t = re.sub(r"\[\[[^|\]]+\|([^\]]+)\]\]", r"\1", t)
    t = re.sub(r"\[\[([^\]]+)\]\]", r"\1", t)
    # Handle <ref>...</ref>, <small>...</small>, HTML tags
    t = re.sub(r"<ref[^>]*>.*?</ref>", "", t, flags=re.S)
    t = re.sub(r"</?(?:small|br|span|div|onlyinclude|noinclude|includeonly)[^>]*>", "", t)
    # Handle {{PUA|...}}
    t = re.sub(r"\{\{PUA\|([^}]*)\}\}", "□", t)
    # Unwrap templates like {{YL|...}}, {{annotate|...}} iteratively for nesting
    for _ in range(8):
        prev = t
        if keep_annot:
            t = re.sub(r"\{\{(?:annotate|YL|注|註|\*|small|lang\|zh-hant|w)\|([^{}]*)\}\}", r"\1", t, flags=re.I)
        else:
            t = re.sub(r"\{\{(?:annotate|注|註)\|([^{}]*)\}\}", "", t, flags=re.I)
            t = re.sub(r"\{\{(?:YL|small|lang\|zh-hant|w)\|([^{}]*)\}\}", r"\1", t, flags=re.I)
        t = re.sub(r"\{\{[^|{}]+\|([^{}]*)\}\}", r"\1", t)
        if t == prev:
            break
    # Remove any leftover stray }} or {{
    t = t.replace("{{", "").replace("}}", "")
    # Normalize spaces
    t = re.sub(r"[　\t]+", " ", t)
    t = re.sub(r" {2,}", " ", t)
    return t.strip()


def extract_balanced_templates(text: str):
    """Split a line into list of (is_template, template_name, content)."""
    out = []
    i = 0
    n = len(text)
    buf = []
    while i < n:
        if text[i:i+2] == "{{":
            if buf:
                out.append((False, None, "".join(buf)))
                buf = []
            depth = 1
            j = i + 2
            while j < n and depth > 0:
                if text[j:j+2] == "{{":
                    depth += 1
                    j += 2
                elif text[j:j+2] == "}}":
                    depth -= 1
                    j += 2
                else:
                    j += 1
            inner = text[i+2:j-2] if depth == 0 else text[i+2:]
            if "|" in inner:
                tname, tval = inner.split("|", 1)
                out.append((True, tname.strip(), tval))
            else:
                out.append((True, inner.strip(), ""))
            i = j
        else:
            buf.append(text[i])
            i += 1
    if buf:
        out.append((False, None, "".join(buf)))
    return out


# ---------------- Chinese numeral parser ----------------
ZH_D = {"零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
ZH_U = {"十": 10, "百": 100, "千": 1000}


def parse_zh_num(s: str):
    """
    Strictly parse Chinese numeral string into int, or None if unparseable.
    Handles: 一百二十, 百二十, 二百有八 (208), 千里->千 (1000), 一千一十五 (1015),
    一萬四百五十 (10450), 一萬二千二百四十 (12240), 廿, 卅, digits.
    """
    if not s:
        return None
    s = s.strip()
    if s.isdigit():
        return int(s)
    # Replace connecting 有/又 with 零 so e.g. 二百有八 -> 二百零八 (=208), NOT 二百八 (=280)!
    s = s.replace("有", "零").replace("又", "零")
    # Normalize 廿/卅
    s = s.replace("廿", "二十").replace("卅", "三十")
    s = s.replace("两", "兩").replace("万", "萬")

    if not re.fullmatch(r"[零〇一二兩三四五六七八九十百千萬]+", s):
        return None

    def _parse_section(sec: str) -> int:
        if not sec:
            return 0
        total = 0
        num = None
        last_unit = 10000
        saw_zero = False
        for ch in sec:
            if ch in ZH_D:
                d = ZH_D[ch]
                if d == 0:
                    num = 0
                    saw_zero = True
                else:
                    num = d
            elif ch in ZH_U:
                u = ZH_U[ch]
                if num is None or num == 0:
                    # 省略1: 十=10, 百=100, 千=1000
                    val = 1
                else:
                    val = num
                total += val * u
                last_unit = u
                num = None
                saw_zero = False
        if num is not None and num != 0:
            # Handle shorthand ONLY when NO explicit zero marker (零/〇/有/又) preceded it
            # e.g. 一百二 -> 120, 二百五 -> 250, 三千二 -> 3200
            # whereas 二百有八 -> 二百零八 -> 208, 一百零五 -> 105
            if (not saw_zero) and last_unit >= 100 and len(sec) >= 2 and sec[-2] in ZH_U and sec[-2] != "十":
                total += num * (last_unit // 10)
            else:
                total += num
        return total

    if "萬" in s:
        parts = s.split("萬", 1)
        left = _parse_section(parts[0]) if parts[0] else 1
        right = _parse_section(parts[1]) if parts[1] else 0
        return left * 10000 + right
    return _parse_section(s)


def parse_count_zh(s: str):
    """Parse small count numeral strictly (no shorthand multiplication like 二百五)."""
    if not s:
        return None
    s = s.strip().replace("有", "").replace("又", "").replace("廿", "二十").replace("卅", "三十").replace("两", "兩")
    if s.isdigit():
        return int(s)
    if not re.fullmatch(r"[零〇一二兩三四五六七八九十百]+", s):
        return None
    total = 0
    num = None
    for ch in s:
        if ch in ZH_D:
            num = ZH_D[ch]
        elif ch in ("十", "百"):
            u = 10 if ch == "十" else 100
            total += (1 if (num is None or num == 0) else num) * u
            num = None
    if num is not None:
        total += num
    return total


# ---------------- Geo helpers ----------------
def haversine_km(lng1, lat1, lng2, lat2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def bearing_deg(lng1, lat1, lng2, lat2):
    """0=N, 90=E, 180=S, 270=W."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


DIR_ANGLES = {
    "北": 0, "東北": 45, "東": 90, "東南": 135,
    "南": 180, "西南": 225, "西": 270, "西北": 315,
}
DIR_ORDER = ["東", "東南", "南", "西南", "西", "西北", "北", "東北"]


def project_offset(lng, lat, km, brg_deg):
    """Simple equirectangular offset (sufficient for provisional sizhi polygon)."""
    rad = math.radians(brg_deg)
    dlat = (km * math.cos(rad)) / 111.32
    dlng = (km * math.sin(rad)) / (111.32 * max(0.15, math.cos(math.radians(lat))))
    return [round(lng + dlng, 4), round(lat + dlat, 4)]


# ---------------- TOC Parser ----------------
def parse_toc(raw_data: dict):
    """Parse exact 15 provinces & volume -> units mapping from TOC wikitext."""
    toc_wt = raw_data["toc_wikitext"]
    provinces = []
    cur_prov = None

    # Special aliases where TOC shorthand differs from full heading
    TOC_UNIT_ALIASES = {
        "萬全行都司": "萬全都指揮使司",
        "遼東行都司": "遼東都指揮使司",
        "建昌行都司": "四川行都指揮使司",
        "武定府": "武定軍民府",
        # 尋甸軍民府は成化十二年（1476）に尋甸府へ改置（卷114原文・目次とも「尋甸府」）
    }

    for line in toc_wt.splitlines():
        ls = line.strip()
        m_p = re.match(r"^\*\s*\[\[/([^|\]]+)方輿紀要[序敍敘]\|", ls)
        if m_p:
            pname = m_p.group(1).strip()
            cur_prov = {
                "name": pname,
                "ja": PROV_JA_MAP.get(pname, ""),
                "overview_vol": None,
                "detail_vols": [],
                "appendix_vols": [],
                "volume_entries": [],
                "unit_to_vols": {},  # canonical key -> [vol, ...]
                "unit_display_names": {},  # canonical key -> display name
            }
            provinces.append(cur_prov)
            continue

        if cur_prov is None:
            continue

        # Stop when reaching 川瀆異同序
        if "川瀆異同" in ls:
            break

        m_v = re.match(r"^\*\*\s*\[\[/卷([^|\]]+)\|[^\]]+\]\]\s*(.*)$", ls)
        if not m_v:
            continue
        vzh = m_v.group(1).strip()
        # Find volume number by matching raw_data["volumes"]
        vnum = None
        for k, vobj in raw_data["volumes"].items():
            if vobj["vol_zh"] == vzh:
                vnum = vobj["vol"]
                break
        if vnum is None:
            continue

        rest_full = m_v.group(2).strip()
        small_parts = re.findall(r"<small>(.*?)</small>", rest_full)
        rest_main = re.sub(r"<small>.*?</small>", "", rest_full).strip()
        tokens = [t for t in re.split(r"[\s　]+", rest_main) if t]
        # tokens[0] is e.g. 北直一, tokens[1:] are subjects
        subjects = tokens[1:] if len(tokens) > 1 else []

        v_entry = {
            "vol": vnum,
            "vol_zh": vzh,
            "page_title": raw_data["volumes"][str(vnum)]["page_title"],
            "wikisource_url": "https://zh.wikisource.org/wiki/" + urllib.parse.quote(raw_data["volumes"][str(vnum)]["page_title"], safe="/"),
            "toc_main": rest_main,
            "toc_note": " ".join(small_parts).strip() or None,
            "subjects": subjects,
            "is_overview": False,
            "is_appendix": False,
        }

        if any("封域" in s for s in subjects):
            cur_prov["overview_vol"] = vnum
            v_entry["is_overview"] = True
        elif any(k in rest_main for k in ["朝鮮", "蒙古", "哈密", "安南", "車里"]):
            cur_prov["appendix_vols"].append(vnum)
            v_entry["is_appendix"] = True
        else:
            cur_prov["detail_vols"].append(vnum)

        # Register unit -> volume(s)
        for s in subjects:
            if "封域" in s or "山川" in s:
                continue
            if any(k in s for k in ["朝鮮", "蒙古", "哈密", "安南", "車里", "番戎"]):
                continue
            # Strip trailing 下 (e.g., 兗州府下, 西安府下, 陝西行都指揮使司下)
            s_clean = re.sub(r"下$", "", s)
            # Strip trailing 各衛所 / 衛所 note attached directly (e.g., 黎平府各衛所)
            s_clean = re.sub(r"各衛所$", "", s_clean)
            # Handle 河、洮、岷三衛
            if s_clean == "河、洮、岷三衛":
                for sub in ["河州衛", "洮州衛", "岷州衛"]:
                    ck = clean_unit_key(sub)
                    cur_prov["unit_to_vols"].setdefault(ck, [])
                    if vnum not in cur_prov["unit_to_vols"][ck]:
                        cur_prov["unit_to_vols"][ck].append(vnum)
                    cur_prov["unit_display_names"][ck] = sub
                continue
            # Handle 龍里軍民等衛 (index garrisons from OV 120 later)
            if s_clean == "龍里軍民等衛":
                continue
            canonical = TOC_UNIT_ALIASES.get(s_clean, s_clean)
            ck = clean_unit_key(canonical)
            cur_prov["unit_to_vols"].setdefault(ck, [])
            if vnum not in cur_prov["unit_to_vols"][ck]:
                cur_prov["unit_to_vols"][ck].append(vnum)
            cur_prov["unit_display_names"].setdefault(ck, canonical)

        # Also check <small> attachment hints for secondary units (鎮雄, 烏蒙, 烏撒, 東川, 瀾滄衛, 普安衛, 五開衛...)
        for sp in small_parts:
            if "鎮雄" in sp:
                for sub in ["鎮雄軍民府", "烏蒙軍民府", "烏撒軍民府", "東川軍民府"]:
                    ck = clean_unit_key(sub)
                    cur_prov["unit_to_vols"].setdefault(ck, [])
                    if vnum not in cur_prov["unit_to_vols"][ck]:
                        cur_prov["unit_to_vols"][ck].append(vnum)
                    cur_prov["unit_display_names"].setdefault(ck, sub)
            if "瀾滄衛" in sp:
                ck = clean_unit_key("瀾滄衛軍民指揮使司")
                cur_prov["unit_to_vols"].setdefault(ck, [])
                if vnum not in cur_prov["unit_to_vols"][ck]:
                    cur_prov["unit_to_vols"][ck].append(vnum)
                cur_prov["unit_display_names"].setdefault(ck, "瀾滄衛軍民指揮使司")

        cur_prov["volume_entries"].append(v_entry)

    return provinces


# ---------------- Overview Volume (封域) Parser ----------------
def infer_unit_type(name: str, is_jimi: bool = False) -> str:
    if is_jimi:
        return "羈縻"
    if "行都指揮使司" in name or "行都司" in name:
        return "行都指揮使司"
    if "都指揮使司" in name or "都司" in name:
        return "都指揮使司"
    if "衛軍民指揮使司" in name or "軍民指揮使司" in name:
        return "衛"
    if "宣慰使司" in name or "宣慰司" in name:
        return "宣慰使司"
    if name.endswith("宣撫司"):
        return "宣撫司"
    if name.endswith("安撫司"):
        return "安撫司"
    if name.endswith("招討司"):
        return "招討司"
    if name.endswith("長官司"):
        return "長官司"
    if "軍民府" in name:
        return "軍民府"
    if name.endswith("府"):
        return "府"
    if name.endswith("鎮"):
        return "鎮"
    if name.endswith("衛") or "軍民衛" in name:
        return "衛"
    if name.endswith("州"):
        return "直隸州"
    return "府"


def parse_declared_counts(annot_text: str):
    """Extract declared counts from annotation like '屬州五，縣二十二。'."""
    if not annot_text:
        return {"raw": None, "zhou": None, "xian": None, "wei": None, "suo": None, "tusi": None}
    t = _S2T.convert(annot_text)
    if not any(k in t for k in ["屬", "領", "縣", "州", "衛", "所", "司", "府"]):
        return {"raw": annot_text.strip(), "zhou": None, "xian": None, "wei": None, "suo": None, "tusi": None}

    def _find_num(pattern):
        m = re.search(pattern, t)
        if m:
            return parse_count_zh(m.group(1))
        return None

    num_pat = r"([零〇一二兩三四五六七八九十百]+)"
    zhou = _find_num(r"(?:屬|領|轄)[^。]*?州" + num_pat)
    xian = _find_num(r"縣" + num_pat)
    # Note: if text is '屬州二，縣九', zhou=2, xian=9.
    # For 長官司 / 安撫司 / 宣撫司
    tusi = 0
    found_tusi = False
    for m in re.finditer(r"(長官司|安撫司|宣撫司|招討司|土州|土縣)" + num_pat, t):
        v = parse_count_zh(m.group(2))
        if v is not None:
            tusi += v
            found_tusi = True
    wei = _find_num(r"衛" + num_pat)
    suo = _find_num(r"(?<!衛)所" + num_pat)
    return {
        "raw": annot_text.strip(),
        "zhou": zhou,
        "xian": xian,
        "wei": wei,
        "suo": suo,
        "tusi": tusi if found_tusi else None,
    }


def parse_item_list_with_notes(raw_line: str):
    """
    Parse a comma-separated line containing county/tusi/garrison names with inline
    {{annotate|...}} templates. Never truncates after {{annotate|附郭。}}!
    Returns list of {"name": str, "note": str|None, "is_fuguo": bool}.
    """
    segs = extract_balanced_templates(raw_line)
    # Build tokens preserving inline annotations attached to the immediately preceding item
    items = []

    def _push_text(txt: str):
        # Fix missing comma cases like '興濟縣，今廢靜海縣' or '今廢靜海縣'
        # Split on comma / dunhao / period / semicolon
        txt = txt.replace("，", ",").replace("、", ",").replace("。", ",").replace("；", ",")
        # Handle inline status words directly glued before another name, e.g. '今廢靜海縣'
        parts = [p.strip() for p in txt.split(",") if p.strip()]
        for p in parts:
            # Skip pure note fragments
            if p in ("附", "同上", "俱附", "附郭", "今廢", "今省", "今革", "已上皆長官司"):
                if items:
                    prev_note = items[-1]["note"]
                    items[-1]["note"] = (prev_note + "；" + p) if prev_note else p
                    if "附郭" in p:
                        items[-1]["is_fuguo"] = True
                continue
            # Handle '今廢靜海縣' -> note on previous ('今廢') + new item ('靜海縣')
            m_lead = re.match(r"^(今廢|今省|今革|今改屬[^縣州]+(?:州|府)|舊為[^縣州]+)(.+)$", p)
            if m_lead:
                lead_note, rest = m_lead.group(1), m_lead.group(2).strip()
                if items:
                    prev_note = items[-1]["note"]
                    items[-1]["note"] = (prev_note + "；" + lead_note) if prev_note else lead_note
                p = rest
            # Handle '羅次縣，今屬安寧州' (after comma split, '今屬安寧州' becomes its own part)
            if re.match(r"^(?:今屬|今改|今省|今廢|今革|舊屬|初屬|與[^，。]+同城|屬[^，。]+|在[^，。]+|俱在|又[^，。]+衛|已上)", p):
                if items:
                    prev_note = items[-1]["note"]
                    items[-1]["note"] = (prev_note + "；" + p) if prev_note else p
                continue
            # Skip non-name prose
            if len(p) > 12 or any(ch in p for ch in ["「", "」", "《", "》", "：", ":"]):
                continue
            # Clean stray brackets/prefixes
            p = re.sub(r"^[：:\s]+", "", p)
            if p:
                items.append({"name": p, "note": None, "is_fuguo": False})

    for is_tpl, tname, tval in segs:
        if not is_tpl:
            _push_text(tval)
        else:
            note_txt = strip_wiki_markup(tval, keep_annot=True)
            if tname.lower() in ("annotate", "注", "註"):
                if items:
                    prev = items[-1]["note"]
                    items[-1]["note"] = (prev + "；" + note_txt) if prev else note_txt
                    if "附郭" in note_txt:
                        items[-1]["is_fuguo"] = True
            elif tname.upper() == "PUA":
                # Rare PUA character in name
                if items:
                    items[-1]["name"] += "□"
                else:
                    items.append({"name": "□", "note": None, "is_fuguo": False})
            else:
                _push_text(note_txt)
    return items


def classify_sub_item(name: str, note: str, parent_declared_tusi: bool, parent_declared_wei: bool, is_guizhou_tusi_ctx: bool, parent_declared_suo: bool = False):
    """
    Strictly classify a child entry under a 府/州/衛 into:
      'county' | 'garrison' | 'jimi_tusi' | 'ignore'
    """
    n = norm_match(name)
    if not n or len(n) > 10:
        return "ignore"
    if any(k in n for k in ["長官司", "安撫司", "宣撫司", "宣慰司", "宣慰使司", "招討司", "蠻夷", "土州", "土縣", "千戶所"]) and not n.endswith("千戶所"):
        return "jimi_tusi"
    if n.endswith("衛") or n.endswith("所") or "千戶所" in n or "守禦所" in n or "軍民衛" in n:
        return "garrison"
    if n.endswith("司"):
        return "jimi_tusi"
    if n.endswith("州") and not n.endswith("縣"):
        # Usually a sub-prefecture or jimi zhou; shouldn't go in counties
        return "jimi_tusi" if is_guizhou_tusi_ctx else "ignore"
    if n.endswith("縣"):
        if note and any(k in note for k in ["附見", "長官司"]):
            # Still a real 縣 if it ends with 縣 (e.g. 汶川縣 has note 靜州等長官司附見)
            return "county"
        return "county"
    # Bare names without suffix (e.g. 程番, 小程番, 韋番, 木瓜, 水東, 寧谷, 都勻...)
    # 衛の「屬所N」注記に続く裸名（樂民・平夷など）は土司ではなく所。
    if parent_declared_suo:
        return "garrison"
    if parent_declared_tusi or is_guizhou_tusi_ctx:
        return "jimi_tusi"
    if parent_declared_wei:
        return "garrison"
    if note and any(k in note for k in ["長官司", "安撫司", "蠻夷"]):
        return "jimi_tusi"
    return "ignore"


def parse_overview_volume(prov_name: str, ov_wikitext: str):
    """
    Parse the administrative hierarchy section at the top of an overview volume (封域).
    Returns dict mapping clean_unit_key(name) -> structured unit hierarchy dict.
    """
    units = []
    cur_unit = None
    cur_zhou = None
    in_admin_section = False
    started_prosecut = False

    # Patterns indicating the end of the administrative list and start of geographic prose
    STOP_PAT = re.compile(
        r"^(?:自|東至|南至|西至|北至|南控|北控|東臨|西阻|北屆|西界|東距|其名山|其大川|"
        r"[東西南北](?:瀕|據|抵|屆|控|臨|阻|距|界|接|連|通)|"
        r"名山|大川|大抵|按|綜|合|凡|蓋|是以|故|今考|今按|夫|至若|又按|其形勝|險要|"
        r"山川|形勝|形勢|東北|西北|東南|西南|思州、|廣西柳州|川南亦|自普安)"
    )

    # Handle `::XXX府` (e.g. OV 19 太平府 mistakenly indented at depth 2) and
    # `:: {{annotate|直隸}}澤州...` (e.g. OV 39 澤州/沁州/遼州) by promoting to depth 1.
    # Also handle `麗江軍民府屬州四` (missing comma before 屬).
    UNIT_SUFFIX_RE = re.compile(
        r"^(.{1,12}?(?:軍民府|都指揮使司|行都指揮使司|宣慰使司|宣撫司|安撫司|都司|府|州|衛|鎮))((?:屬|領|轄).*)$"
    )

    lines = ov_wikitext.splitlines()
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("==") or s.startswith("{{") or s.startswith("<"):
            continue
        if not s.startswith(":"):
            if in_admin_section:
                # Non-indented line after admin section started -> usually prose or section header
                break
            continue

        # Determine colon depth
        depth = 0
        while depth < len(s) and s[depth] == ":":
            depth += 1
        body = s[depth:].strip()
        body_plain_head = strip_wiki_markup(body, keep_annot=False)
        body_plain_head = re.sub(r"^[：:\s]+", "", body_plain_head).strip()

        # Promote wrongly-indented primary units in Wikisource:
        # e.g., OV 19 `::太平府，{{annotate|屬縣三。}}`
        # e.g., OV 39 `:: {{annotate|直隸}}澤州屬縣四`
        if depth == 2:
            if re.match(r"^\{\{annotate\|\s*直隸[^}]*\}\}", body):
                depth = 1
            elif re.match(r"^[^，,。；;、]{1,8}府(?:[，,。]|屬|\{\{annotate)", body_plain_head):
                depth = 1

        # Check stop conditions
        if in_admin_section and depth == 1:
            if STOP_PAT.match(body_plain_head) or len(body_plain_head) > 45:
                # Note: check if it looks like a unit header (ends with 府/州/司/衛/鎮)
                if not re.search(r"(?:府|州|都指揮使司|行都指揮使司|宣慰使司|宣撫司|安撫司|都司|衛|鎮)$", body_plain_head.split("，")[0].split("。")[0].strip()):
                    break
        if in_admin_section and depth == 2 and cur_zhou is None and cur_unit is not None:
            # Guard against prose accidentally at depth 2 (e.g., '燕、齊地界相錯...')
            if len(body_plain_head) > 60 and "縣" not in body_plain_head:
                break

        # Depth 1: primary unit (府 / 軍民府 / 直隸州 / 都指揮使司 / 行都指揮使司 / 鎮 / 衛 / 宣慰使司)
        if depth == 1:
            # Extract leading inline note like {{annotate|直隸。}}延慶州
            lead_note = None
            segs = extract_balanced_templates(body)
            idx = 0
            if segs and segs[0][0] and segs[0][1].lower() in ("annotate", "注", "註"):
                lead_note = strip_wiki_markup(segs[0][2], keep_annot=True)
                idx = 1
            # Reconstruct rest
            rest_raw = ""
            for is_t, tn, tv in segs[idx:]:
                rest_raw += ("{{" + (f"{tn}|{tv}" if tv else tn) + "}}") if is_t else tv
            rest_raw = rest_raw.strip()

            # Check unit name before first comma/period/template
            head_segs = extract_balanced_templates(rest_raw)
            uname_raw = ""
            uannot_parts = []
            if lead_note:
                uannot_parts.append(lead_note)
            if head_segs:
                first_txt = head_segs[0][2] if not head_segs[0][0] else ""
                uname_raw = re.split(r"[，,。；;、]", first_txt)[0].strip()
                # Handle missing comma before 屬/領/轄 (e.g. '麗江軍民府屬州四', '澤州屬縣四')
                m_glued = UNIT_SUFFIX_RE.match(uname_raw)
                if m_glued:
                    uname_raw = m_glued.group(1).strip()
                    uannot_parts.append(m_glued.group(2).strip())
                # Collect annotation templates
                for is_t, tn, tv in head_segs:
                    if is_t and tn.lower() in ("annotate", "注", "註"):
                        uannot_parts.append(strip_wiki_markup(tv, keep_annot=True))

            # Verify it's actually an administrative unit name
            u_norm = norm_match(uname_raw)
            is_unit = bool(
                u_norm
                and len(u_norm) <= 14
                and (
                    u_norm.endswith("府")
                    or u_norm.endswith("州")
                    or u_norm.endswith("都指揮使司")
                    or u_norm.endswith("行都指揮使司")
                    or u_norm.endswith("宣慰使司")
                    or u_norm.endswith("都司")
                    or u_norm.endswith("衛軍民指揮使司")
                    or u_norm.endswith("軍民指揮使司")
                    or u_norm.endswith("衛")
                    or u_norm.endswith("鎮")
                    or u_norm.endswith("安撫司")
                    or u_norm.endswith("宣撫司")
                )
            )
            if not is_unit:
                if in_admin_section:
                    # Could be prose or end of admin section
                    if len(body_plain_head) > 25:
                        break
                continue

            in_admin_section = True
            annot_joined = "；".join(uannot_parts) if uannot_parts else ""
            decl = parse_declared_counts(annot_joined)
            cur_unit = {
                "name": uname_raw,
                "unit_type": infer_unit_type(uname_raw),
                "overview_note": annot_joined or None,
                "declared_counts": decl,
                "counties": [],
                "sub_prefectures": [],
                "garrisons": [],
                "jimi_tusi": [],
                "jimi_wei": [],
                "former_garrisons": [],
                "garrison_source_note": None,
            }
            units.append(cur_unit)
            cur_zhou = None
            continue

        # Depth 2: could be 屬州 header, 屬衛 header, 安撫司 header, OR direct 縣 list (e.g., OV 10 真定府, OV 106 鬱林州)
        if depth == 2 and cur_unit is not None:
            head_txt = strip_wiki_markup(body, keep_annot=False)
            first_tok = re.split(r"[，,。；;、]", head_txt)[0].strip()
            ft_norm = norm_match(first_tok)

            # Case A: direct list of counties at depth 2 (e.g. ::真定縣，... or ::博白縣，... under :::鬱林州)
            if ft_norm.endswith("縣") and "州" not in first_tok:
                items = parse_item_list_with_notes(body)
                pz = cur_zhou["name"] if (cur_zhou and not cur_zhou.get("_is_virtual")) else None
                for it in items:
                    cls = classify_sub_item(it["name"], it["note"], False, False, False)
                    if cls == "county":
                        cur_unit["counties"].append({
                            "name": it["name"],
                            "parent_zhou": pz,
                            "is_fuguo": it["is_fuguo"],
                            "note": it["note"],
                        })
                        if pz:
                            cur_zhou["counties"].append(it["name"])
                    elif cls == "garrison":
                        cur_unit["garrisons"].append({"name": it["name"], "kind": "衛所", "note": it["note"]})
                    elif cls == "jimi_tusi":
                        cur_unit["jimi_tusi"].append({"name": it["name"], "kind": "羈縻", "note": it["note"]})
                continue

            # Case B: sub-prefecture (屬州)
            segs = extract_balanced_templates(body)
            lead_note = None
            start_i = 0
            if segs and segs[0][0] and segs[0][1].lower() in ("annotate", "注", "註"):
                lead_note = strip_wiki_markup(segs[0][2], keep_annot=True)
                start_i = 1
            annot_parts = [lead_note] if lead_note else []
            for is_t, tn, tv in segs[start_i:]:
                if is_t and tn.lower() in ("annotate", "注", "註"):
                    annot_parts.append(strip_wiki_markup(tv, keep_annot=True))
            annot_j = "；".join(annot_parts) if annot_parts else ""
            # Clean name from first non-template segment
            name_tok = ""
            if start_i < len(segs) and not segs[start_i][0]:
                name_tok = re.split(r"[，,。；;、]", segs[start_i][2])[0].strip()
            else:
                name_tok = first_tok
            nt_norm = norm_match(name_tok)

            if nt_norm.endswith("州") and len(nt_norm) <= 8:
                z_decl = parse_declared_counts(annot_j)
                is_tusi_z = bool("領長官司" in annot_j or "長官司" in annot_j or "土州" in name_tok)
                cur_zhou = {
                    "name": name_tok,
                    "declared_xian_count": z_decl["xian"],
                    "declared_tusi_count": z_decl["tusi"],
                    "counties": [],
                    "jimi_tusi": [],
                    "note": annot_j or None,
                    "_is_tusi_ctx": is_tusi_z,
                }
                cur_unit["sub_prefectures"].append(cur_zhou)
                continue

            # Case C: garrison (衛 / 所)
            if (nt_norm.endswith("衛") or nt_norm.endswith("所") or "千戶所" in nt_norm) and len(nt_norm) <= 12:
                kind = "衛" if nt_norm.endswith("衛") else "千戶所"
                cur_unit["garrisons"].append({"name": name_tok, "kind": kind, "note": annot_j or None})
                cur_zhou = None
                continue

            # Case D: tusi (安撫司 / 宣撫司 / 長官司 / 宣慰司)
            if any(k in nt_norm for k in ["安撫司", "宣撫司", "宣慰司", "長官司", "招討司"]) and len(nt_norm) <= 14:
                cur_unit["jimi_tusi"].append({"name": name_tok, "kind": "土司", "note": annot_j or None})
                cur_zhou = {"name": name_tok, "_is_tusi_ctx": True, "_is_virtual": True, "jimi_tusi": [], "counties": []}
                continue

            # Case E: comma-separated list of garrisons or bare names at depth 2
            items = parse_item_list_with_notes(body)
            is_u_wei = cur_unit["unit_type"] in ("都指揮使司", "行都指揮使司", "衛", "鎮")
            is_u_tusi = bool(cur_unit["declared_counts"]["tusi"]) or cur_unit["unit_type"] in ("宣慰使司", "羈縻")
            is_u_suo = bool(cur_unit["declared_counts"]["suo"]) and cur_zhou is None
            for it in items:
                cls = classify_sub_item(it["name"], it["note"], is_u_tusi, is_u_wei, False, is_u_suo)
                if cls == "county":
                    cur_unit["counties"].append({
                        "name": it["name"], "parent_zhou": None,
                        "is_fuguo": it["is_fuguo"], "note": it["note"],
                    })
                elif cls == "garrison":
                    cur_unit["garrisons"].append({"name": it["name"], "kind": "衛所", "note": it["note"]})
                elif cls == "jimi_tusi":
                    cur_unit["jimi_tusi"].append({"name": it["name"], "kind": "羈縻", "note": it["note"]})
            continue

        # Depth >= 3: counties / tusi / garrisons under cur_zhou (if set) or cur_unit
        if depth >= 3 and cur_unit is not None:
            # Handle wrongly-indented sub-prefecture headers at depth 3 (e.g. OV 39 `:::保德州。`, OV 106 `:::鬱林州，`)
            body_head3 = strip_wiki_markup(body, keep_annot=False)
            first3 = re.split(r"[，,。；;、]", body_head3)[0].strip()
            if (
                norm_match(first3).endswith("州")
                and len(norm_match(first3)) <= 6
                and not re.search(r"[縣衛所司]", body_head3[:len(first3)+2])
                and cur_unit["unit_type"] in ("府", "軍民府")
                and not any(z["name"] == first3 for z in cur_unit["sub_prefectures"])
            ):
                cur_zhou = {
                    "name": first3,
                    "declared_xian_count": None,
                    "declared_tusi_count": None,
                    "counties": [],
                    "jimi_tusi": [],
                    "note": "封域注記で深度3記載（原文の字下げ揺れ）",
                    "_is_tusi_ctx": False,
                }
                cur_unit["sub_prefectures"].append(cur_zhou)
                continue

            items = parse_item_list_with_notes(body)
            # 封域一覧で句読点なしに連結された別個の土司（卷113新化州「左能寨落恐甸」）。
            # 詳細卷115に「左能寨長官司」「落恐甸長官司」が別々に立つため2件として展開する。
            expanded = []
            for it in items:
                parts = CONCATENATED_TUSI_SPLITS.get(it["name"])
                if parts:
                    for pt in parts:
                        expanded.append({
                            "name": pt,
                            "note": f"封域原文「{it['name']}」を卷115の見出し（左能寨長官司・落恐甸長官司）に従い2件に分割",
                            "is_fuguo": False,
                        })
                else:
                    expanded.append(it)
            items = expanded
            z_is_tusi = bool(cur_zhou and cur_zhou.get("_is_tusi_ctx"))
            u_has_tusi = bool(cur_unit["declared_counts"]["tusi"])
            u_has_suo = bool(cur_unit["declared_counts"]["suo"])
            u_is_wei = cur_unit["unit_type"] in ("都指揮使司", "行都指揮使司", "衛", "鎮")
            # 州配下でも、府全体の封域注記が長官司を宣言していれば裸名は土司。
            parent_decl_tusi = z_is_tusi or u_has_tusi
            parent_decl_suo = (cur_zhou is None and u_has_suo)
            for it in items:
                cls = classify_sub_item(
                    it["name"], it["note"],
                    parent_decl_tusi, u_is_wei,
                    z_is_tusi or (prov_name == "貴州" and not it["name"].endswith("縣") and not it["name"].endswith("衛") and not it["name"].endswith("所")),
                    parent_decl_suo,
                )
                if cls == "county":
                    pz = cur_zhou["name"] if (cur_zhou and not cur_zhou.get("_is_virtual")) else None
                    cur_unit["counties"].append({
                        "name": it["name"],
                        "parent_zhou": pz,
                        "is_fuguo": it["is_fuguo"],
                        "note": it["note"],
                    })
                    if pz:
                        cur_zhou["counties"].append(it["name"])
                elif cls == "garrison":
                    gname = it["name"]
                    gnote = it["note"]
                    if parent_decl_suo and not gname.endswith(("衛", "所")):
                        # 「屬所四。樂民，平夷…」のような裸名を所名として表示
                        gnote = (f"原文「{gname}」（封域注記「屬所{cur_unit['declared_counts']['suo']}」の一）"
                                 + (f"；{gnote}" if gnote else ""))
                        gname = gname + "所"
                    cur_unit["garrisons"].append({
                        "name": gname,
                        "kind": "衛" if gname.endswith("衛") else "千戶所",
                        "note": gnote,
                    })
                elif cls == "jimi_tusi":
                    cur_unit["jimi_tusi"].append({"name": it["name"], "kind": "羈縻", "note": it["note"]})
                    if cur_zhou and not cur_zhou.get("_is_virtual"):
                        cur_zhou["jimi_tusi"].append(it["name"])

    # Clean internal helper keys
    for u in units:
        for z in u["sub_prefectures"]:
            z.pop("_is_tusi_ctx", None)
            z.pop("_is_virtual", None)

    return units


# ---------------- Source-verified subunit patches (封域注記の館内・別見・附見) ----------------
# 封域一覧で句読点なしに連結された別個の土司名（詳細巻の見出しで裏付け）
CONCATENATED_TUSI_SPLITS = {
    "左能寨落恐甸": ["左能寨", "落恐甸"],
}

# 封域注記の宣言数と抽出結果が食い違う理由（原文内部の記載差。抽出漏れではないもの）
COUNT_MISMATCH_EXPLANATIONS = {
    ("山東", "東昌府"): "封域注記「屬州二，縣十六」に対し、同巻一覧は州3・縣15。注記と一覧の差",
    ("陝西", "陝西行都指揮使司"): "封域注記「屬衛七」に対し、同巻一覧は8衛、卷63本文は甘州五衛を分記して12衛、明史地理志も12衛。原文内の記載差として保持",
    ("湖廣", "衡州府"): "封域注記の縣八に対し、同巻一覧は縣九。注記と一覧の差",
    ("廣西", "柳州府"): "封域注記の縣七に対し、同巻一覧は縣十。注記と一覧の差",
    ("貴州", "貴陽軍民府"): "封域注記は安撫司1・長官司17（計18）とするが、同巻一覧は定番州13・金築安撫司1・木瓜等3の計17。原文内の記載差として保持",
}


def _mk_garrison(name, note=None, kind=None):
    if kind is None:
        kind = "衛" if name.endswith("衛") else "千戶所"
    return {"name": name, "kind": kind, "note": note}


def _mk_former_garrison(name, kind, note=None):
    return {"name": name, "kind": kind, "note": note}


def _mk_sub_prefecture(name, note=None):
    return {
        "name": name,
        "declared_xian_count": None,
        "declared_tusi_count": None,
        "counties": [],
        "jimi_tusi": [],
        "note": note,
    }


def _mk_jimi(name, note=None, kind="羈縻"):
    return {"name": name, "kind": kind, "note": note}


def apply_source_verified_subunit_patches(prov_name: str, units):
    """
    封域注記（「又有…俱在郭內」「別見」「附見」）にしか列挙されない衛所・屬州を、
    原典の該当行に基づいて明示的に補完する。封域注記の宣言数と照合できるよう、
    現役の衛所・屬州だけを garrisons / sub_prefectures に入れ、舊衛・廢所は分離する。
    """
    by_key = {clean_unit_key(u["name"]): u for u in units}

    def get(name):
        return by_key.get(clean_unit_key(name))

    # ---- 北直・萬全都指揮使司（封域卷10、詳細卷17・18・44）----
    if prov_name == "北直":
        u = get("萬全都指揮使司")
        if u:
            u["garrisons"] = [
                _mk_garrison("宣府左衛", "卷10宣府左衛注「又有宣府右衛、前衛及興和所，俱在郭內」。"),
                _mk_garrison("宣府右衛", "卷10宣府左衛注。卷18「附郭。今左、右二衛省」。"),
                _mk_garrison("宣府前衛", "卷10宣府左衛注。卷18「附郭。今仍設前衛」。"),
                _mk_garrison("萬全左衛"),
                _mk_garrison("萬全右衛"),
                _mk_garrison("懷安衛"),
                _mk_garrison("保安右衛", "卷10懷安衛注「保安右衛在郭內」。卷18「在懷安城內」。"),
                _mk_garrison("懷來衛"),
                _mk_garrison("延慶右衛", "卷10懷來衛注「延慶右衛在郭內」。卷18「在懷來城內」。"),
                _mk_garrison("開平衛"),
                _mk_garrison("龍門衛", "卷10注「蔚州、延慶左、永寧、保安四衛別見」。"),
                _mk_garrison("蔚州衛", "卷10龍門衛注「別見」。卷44「宣德五年改隸萬全都司」。"),
                _mk_garrison("延慶左衛", "卷10龍門衛注「延慶左…別見」。卷17延慶衛条注「又有延慶左衛…宣德五年移入永寧縣」。"),
                _mk_garrison("永寧衛", "卷10龍門衛注「別見」。卷17「在永寧縣治西」。"),
                _mk_garrison("保安衛", "卷10龍門衛注「別見」。卷17「在州治西北」。"),
                _mk_garrison("龍門所", "卷10「龍門所」。卷18「龍門守禦千戶所」。"),
                _mk_garrison("廣昌所", "卷10龍門所注「廣昌、美峪二所別見」。卷44廣昌守禦千戶所。"),
                _mk_garrison("美峪所", "卷10龍門所注「美峪…別見」。卷17「美峪守禦千戶所」。"),
            ]
            u["former_garrisons"] = [
                _mk_former_garrison("興和所", "廢所", "卷10宣府左衛注「興和所俱在郭內」。卷18「今所廢」のため現役屬所3に含めない。"),
                _mk_former_garrison("舊開平衛", "舊衛", "卷10「舊開平衛，附」。卷18「廢開平衛」。"),
                _mk_former_garrison("舊大寧衛", "舊衛", "卷10「舊大寧衛，附」。卷18「廢大寧衛」。"),
            ]
            u["garrison_source_note"] = (
                "封域注記（卷10「屬衛十五，所三」）の「在郭內」「別見」「附見」を原典に基づき展開。"
                "現役は屬衛15（同城4衛・別見4衛を含む）・屬所3（龍門所・廣昌所・美峪所）。"
                "興和所は卷18に「今所廢」、舊開平衛・舊大寧衛は「附」のため現役集計から分け、舊・廢衛所として表示。"
            )

    # ---- 山東・遼東都指揮使司（封域卷30、詳細卷37）----
    if prov_name == "山東":
        u = get("遼東都指揮使司")
        if u:
            u["garrisons"] = [
                _mk_garrison("定遼中衛", "附郭。"),
                _mk_garrison("定遼左衛", "卷30定遼中衛注「定遼左、右、前、後四衛…俱在郭內」。"),
                _mk_garrison("定遼右衛", "卷30定遼中衛注。"),
                _mk_garrison("定遼前衛", "卷30定遼中衛注。"),
                _mk_garrison("定遼後衛", "卷30定遼中衛注。"),
                _mk_garrison("東寧衛", "卷30定遼中衛注「東寧衛…俱在郭內」。"),
                _mk_garrison("海州衛"),
                _mk_garrison("蓋州衛"),
                _mk_garrison("復州衛"),
                _mk_garrison("金州衛"),
                _mk_garrison("廣寧衛"),
                _mk_garrison("廣寧中衛", "卷30廣寧衛注「中、左、右三衛，俱在郭內」。"),
                _mk_garrison("廣寧左衛", "卷30廣寧衛注。"),
                _mk_garrison("廣寧右衛", "卷30廣寧衛注。"),
                _mk_garrison("義州衛"),
                _mk_garrison("廣寧後屯衛", "卷30義州衛注「廣寧後屯衛在郭內」。卷37に「今廢」とあるが封域注記の屬衛25に含まれる。"),
                _mk_garrison("廣寧中屯衛"),
                _mk_garrison("廣寧左屯衛", "卷30廣寧中屯衛注「廣寧左屯衛亦在郭內」。"),
                _mk_garrison("廣寧右屯衛"),
                _mk_garrison("廣寧前屯衛"),
                _mk_garrison("寧遠衛"),
                _mk_garrison("瀋陽中衛"),
                _mk_garrison("鐵嶺衛"),
                _mk_garrison("三萬衛", "卷30三萬衛注「又遼海衛及安樂州俱在郭內，羈縻屬夷附見」。"),
                _mk_garrison("遼海衛", "卷30三萬衛注。卷37「在三萬衛治東北。洪武二十一年置」。"),
            ]
            u["sub_prefectures"] = [
                _mk_sub_prefecture("自在州", "卷30定遼中衛注「自在州…俱在郭內」。卷37「附郭。永樂七年置…後徙置於東寧衛西偏」。"),
                _mk_sub_prefecture("安樂州", "卷30三萬衛注「又遼海衛及安樂州俱在郭內」。卷37の見出しは「安東州」、本文「在三萬衛治西南。永樂七年置」；封域一覧の表記「安樂州」を採用。"),
            ]
            u["garrison_source_note"] = (
                "封域注記（卷30「屬衛二十五，州二」）の「在郭內」を原典に基づき展開。"
                "定遼中衛の同城4衛・東寧衛、廣寧衛の同城3衛、義州衛の廣寧後屯衛、廣寧中屯衛の廣寧左屯衛、三萬衛の遼海衛を追加して屬衛25。"
                "自在州・安樂州（卷37では安東州）を屬州2として追加。"
            )

    # ---- 陝西・陝西行都指揮使司（封域卷52、詳細卷63・64）----
    if prov_name == "陝西":
        u = get("陝西行都指揮使司")
        if u:
            u["garrisons"] = [
                _mk_garrison("甘州左衛", "附郭。卷52一覧は「甘州衛」と略記。卷63「洪武二十九年分置甘州五衛，此為左衛」。"),
                _mk_garrison("甘州右衛", "卷63「附郭。今仍設左右二衛」。"),
                _mk_garrison("甘州中衛", "卷63「附郭」。"),
                _mk_garrison("甘州前衛", "卷63「附郭」。"),
                _mk_garrison("甘州後衛", "卷63「附郭」。"),
                _mk_garrison("肅州衛"),
                _mk_garrison("山丹衛"),
                _mk_garrison("永昌衛"),
                _mk_garrison("涼州衛"),
                _mk_garrison("鎮番衛"),
                _mk_garrison("莊浪衛", "卷52注「三所附見」。"),
                _mk_garrison("西寧衛", "卷52注「碾伯所附見，羈縻司衛及屬夷附見」。"),
                _mk_garrison("鎮夷所", "卷52莊浪衛注「三所附見」。卷63「鎮夷守禦千戶所」。"),
                _mk_garrison("古浪所", "卷52莊浪衛注「三所附見」。卷63「古浪守禦千戶所」。"),
                _mk_garrison("高臺所", "卷52莊浪衛注「三所附見」。卷63「高臺守禦千戶所」。"),
                _mk_garrison("碾伯所", "卷52西寧衛注「碾伯所附見」。卷64「碾伯守禦千戶所」。"),
            ]
            u["jimi_wei"] = [
                _mk_jimi("沙州衛", "卷52西寧衛注「羈縻司衛及屬夷附見」。卷64「沙州衛…在肅州衛西八百有六里」。", "羈縻衛"),
                _mk_jimi("赤斤蒙古衛", "卷64「赤斤蒙古衛…東至肅州界四百三十里」。", "羈縻衛"),
                _mk_jimi("罕東衛", "卷64「罕東衛…在故沙州東南」。", "羈縻衛"),
                _mk_jimi("安定衛", "卷64「安定衛…在罕東衛西、沙州衛南」。", "羈縻衛"),
                _mk_jimi("曲先衛", "卷64「曲先衛…在安定衛西」。", "羈縻衛"),
            ]
            u["garrison_source_note"] = (
                "封域一覧（卷52）の「甘州衛」を卷63本文の甘州五衛（左・右・中・前・後）に分けて12衛とし、"
                "莊浪衛注「三所附見」の鎮夷・古浪・高臺、西寧衛注「碾伯所附見」の碾伯を加えて屬所4。"
                "西寧衛注「羈縻司衛及屬夷附見」の沙州衛・赤斤蒙古衛・罕東衛・安定衛・曲先衛は羈縻衛5として別集計。"
                "封域注記「屬衛七」は同巻一覧8衛・卷63本文12衛と食い違うため、注記の7を保持したまま記載差として表示。"
            )

    # ---- 四川・四川行都指揮使司（封域卷66、詳細卷74）----
    if prov_name == "四川":
        u = get("四川行都指揮使司")
        if u:
            u["garrisons"] = [
                _mk_garrison("建昌衛", "附郭。"),
                _mk_garrison("建昌前衛", "卷66建昌衛注「又有建昌前衛亦在郭內」。卷74に「萬曆三年并入建昌衛」とあるが、封域注記の屬衛6に列挙。"),
                _mk_garrison("禮州後所"),
                _mk_garrison("禮州中所", "卷74の見出しは「守禦禮州中中千戶」、注に「今亦置禮州中所」。"),
                _mk_garrison("打沖河中前所"),
                _mk_garrison("德昌所"),
                _mk_garrison("寧番衛"),
                _mk_garrison("冕山橋所"),
                _mk_garrison("越嶲衛"),
                _mk_garrison("打沖河中左所", "封域原文「打衝河中左所」（「衝」は「沖」の異体・誤記）。卷74「打沖河守禦中左千戶所」。"),
                _mk_garrison("鎮西所", "封域原文は裸名「鎮西」。卷74「鎮西千戶所」。"),
                _mk_garrison("鹽井衛"),
                _mk_garrison("會川衛"),
                _mk_garrison("迷易所", "封域原文は裸名「迷易」。卷74「守禦迷易千戶所」。"),
            ]
            u["jimi_tusi"] = [
                _mk_jimi("昌州", "封域原文は裸名「昌州」。卷74「昌州長官司」。"),
                _mk_jimi("威龍", "卷74「威龍長官司」。"),
                _mk_jimi("普濟", "卷74「普濟長官司」。"),
                _mk_jimi("邛部", "卷74「邛部長官司」。"),
                _mk_jimi("馬剌", "卷74「馬剌長官司」。"),
            ]
            u["garrison_source_note"] = (
                "封域注記（卷66「屬衛六，所八，長官司五」）の「在郭內」建昌前衛を追加。"
                "各衛に続く注記の裸名を卷74の見出し（各長官司・千戶所）に照合し、昌州を長官司、鎮西・迷易を千戶所に整理。"
                "屬衛6・屬所8・長官司5。"
            )

    # ---- 貴州の衛に付く「屬所N」の裸名（普安衛・五開衛・安莊衛・畢節衛・赤水衛）----
    if prov_name == "貴州":
        guizhou_wei_notes = {
            "普安衛": "卷120封域注「屬所四」。同卷一覧の裸名（樂民・平夷・安南・安籠）を屬所として抽出。",
            "五開衛": "卷120封域注「屬所五」。同卷一覧の裸名（黎平・中潮・新化亮寨・隆里・新化屯）を屬所として抽出。",
            "安莊衛": "卷120封域注「屬所一」。同卷一覧の裸名「關索嶺」を屬所として抽出。",
            "畢節衛": "卷120封域注「屬所一」。同卷一覧の裸名「七星關」を屬所として抽出。",
            "赤水衛": "卷120封域注「屬所四」。同卷一覧の裸名（赤水前・摩尼・阿落密・白撒）を屬所として抽出。",
        }
        for name, note in guizhou_wei_notes.items():
            u = get(name)
            if u:
                u["garrison_source_note"] = note

    return units


def normalize_garrison_kinds(units):
    """既存の「衛所」という曖昧な kind を、名前の末尾に従って「衛」「千戶所」に統一する。"""
    for u in units:
        for g in u.get("garrisons", []):
            if g.get("kind") not in ("衛", "千戶所"):
                g["kind"] = "衛" if g["name"].endswith("衛") else "千戶所"


# ---------------- Detail Volume: Sizhi & Capital Distance Parser ----------------
def find_unit_opening_sizhi(unit_name: str, prov_name: str, vols: list, raw_data: dict):
    """
    Search ONLY the verified detail volume(s) assigned by the TOC for the unit's
    opening geographic paragraph containing 四至 (東至/南至/西至/北至/東南至/...) or 京師里程.
    Returns (sizhi_raw, source_vol) or (None, None).
    """
    # Build candidate normalized names for matching start of line
    base_n = norm_match(unit_name)
    candidates = [base_n]
    if "行都指揮使司" in base_n:
        candidates.append(base_n.replace("行都指揮使司", "行都司"))
    if "都指揮使司" in base_n:
        candidates.append(base_n.replace("都指揮使司", "都司"))
    if "軍民府" in base_n:
        candidates.append(base_n.replace("軍民府", "府"))
    if "軍民衛" in base_n:
        candidates.append(base_n.replace("軍民衛", "衛"))
    if unit_name == "四川行都指揮使司":
        candidates.extend(["建昌行都司", "四川行都司"])
    if unit_name == "遼東都指揮使司":
        candidates.extend(["遼東行都司", "遼東都司"])
    if unit_name == "萬全都指揮使司":
        candidates.extend(["萬全行都司", "萬全都司"])
    if unit_name == "寧夏鎮":
        candidates.extend(["寧夏衛", "寧夏鎮"])
    if unit_name in ("尋甸府", "尋甸軍民府"):
        candidates.extend(["尋甸州", "尋甸府", "尋甸軍民府"])
    if unit_name == "河州衛":
        candidates.extend(["河州衛", "河州"])
    if unit_name == "廣西府":
        candidates.append("廣西府")
    if unit_name == "孟定府":
        candidates.extend(["孟定禦夷府", "孟定府"])
    if unit_name == "孟艮府":
        candidates.extend(["孟艮禦夷府", "孟艮府"])

    def _is_sizhi_line(plain: str) -> bool:
        if "}}" in plain:
            return False
        if len(plain) < 12 or len(plain) > 650:
            return False
        has_dir = bool(re.search(r"(?:東|南|西|北|東南|西南|東北|西北)(?:渡江|過江|由海道|俱至|至|抵)", plain))
        has_cap = bool(re.search(r"至(?:京師|南京|應天府|江寧府|布政司)", plain))
        has_unit = ("里" in plain or "裡" in plain or "程" in plain or "□" in plain or "見上" in plain)
        # Reject commentary/historical prose snippets
        if not (has_dir and has_unit) and not (has_cap and has_unit):
            return False
        # Must not be a county entry describing a historic boundary like "是其地" without distances
        if "是其地" in plain and not re.search(r"[一二兩三四五六七八九十百千萬][里程]", plain):
            return False
        return True

    for v in vols:
        vobj = raw_data["volumes"].get(str(v))
        if not vobj:
            continue
        wt = vobj["wikitext"]
        lines = wt.splitlines()

        # Pass 1: exact heading `==X==` or `===X===` followed by opening line
        for idx, ln in enumerate(lines):
            ls = ln.strip()
            m_h = re.match(r"^={2,4}\s*([^=]+?)\s*={2,4}$", ls)
            if m_h:
                h_norm = norm_match(strip_wiki_markup(m_h.group(1), keep_annot=False))
                if h_norm in candidates:
                    # Inspect next few non-empty lines
                    for j in range(idx + 1, min(idx + 6, len(lines))):
                        cand = lines[j].strip()
                        if not cand or cand.startswith("="):
                            continue
                        cand_clean = re.sub(r"^[:◇○●◆\s　]+", "", cand)
                        plain = strip_wiki_markup(cand_clean, keep_annot=True)
                        # Some lines are `東至...` directly under the heading without repeating the name
                        if _is_sizhi_line(plain):
                            return plain, v
                        break

        # Pass 2: line starting with unit name (after optional :, ◇, ○, ◆, spaces)
        for ln in lines:
            ls = re.sub(r"^[:◇○●◆\s　]+", "", ln.strip())
            if not ls or ls.startswith("=") or ls.startswith("{{") or ls.startswith("<"):
                continue
            plain = strip_wiki_markup(ls, keep_annot=True)
            # Check prefix match on normalized head
            head = norm_match(plain[:20])
            matched = False
            for c in candidates:
                if head.startswith(c):
                    # Ensure next char is punctuation/space/方向 (not e.g. 遼東都司衛 or 順天府屬)
                    after = plain[len(c):len(c)+3] if len(plain) > len(c) else ""
                    if _is_sizhi_line(plain):
                        matched = True
                        break
            if matched:
                # Truncate trailing commentary paragraph if separated by newline or huge length
                # Usually opening sentence ends at first '。' after '至京師'/'至南京'/'至布政司'
                m_end = re.search(r"(至(?:京師|南京|應天府|江寧府|布政司)[^。]*。)", plain)
                if m_end and m_end.end() < len(plain):
                    # Check if there is still another 至...里 right after
                    rest = plain[m_end.end():m_end.end()+35]
                    if not re.match(r"^(?:，|,|\s)*(?:又|自|至(?:京師|南京|應天府|江寧府|布政司))", rest):
                        plain = plain[:m_end.end()].strip()
                return plain, v

    return None, None


# Strict clause-level sizhi & capital distance parser
DIR_2 = r"(?:東南|西南|東北|西北)"
DIR_1 = r"(?:東|南|西|北)"
DIR_RE = re.compile(
    r"^(?:又|其)?"
    r"(?:(由海道|自府治|自州治|自司治|自鎮治|自衛治|由陸路|由水路)\s*)?"
    r"(" + DIR_2 + r"|" + DIR_1 + r")"
    r"((?:渡江|過江|渡河|越山|涉海|抵海|抵江|俱|抵|循)?)\s*至\s*"
    r"(.+)$"
)
CAP_RE = re.compile(
    r"^(?:又|自府治|自州治|自司治|自鎮治|自衛治|自都司|自鎮)?(?:東北|西北|東南|西南|東|南|西|北)?"
    r"至\s*"
    r"(京師|南京|江南江寧府|應天府|江寧府|山東布政司|山西布政司|河南布政司|陝西布政司|四川布政司|湖廣布政司|江西布政司|浙江布政司|福建布政司|廣東布政司|廣西布政司|雲南布政司|貴州布政司|布政司|市政司)"
    r"\s*(.+)$"
)
# Also handle bare "京師一千七百里" after "自都司至山東布政司二千三百三十里，"
CAP_BARE_RE = re.compile(r"^(京師|南京|江南江寧府|應天府|江寧府|布政司|市政司)\s*(.+)$")
# Unified straight-line distance ratio anomaly thresholds for BOTH 京師 and 南京
CAP_RATIO_MIN = 0.75
CAP_RATIO_MAX = 3.2


def parse_distance_tail(tail: str):
    """
    Split destination/route from trailing distance phrase in a clause.
    Returns (destination, dist_raw, dist_val, unit, is_approx, qualifier, parse_status).
    """
    tail = tail.strip().rstrip("。；;，, ")
    # Check 見上 / 見前
    if tail in ("見上", "見前", "同上"):
        return None, tail, None, None, False, None, "他項参照"
    if re.search(r"見上$", tail):
        dest = re.sub(r"見上$", "", tail).strip() or None
        return dest, "見上", None, None, False, None, "他項参照"
    # Check missing glyphs □□
    m_sq = re.match(r"^(.*?)(□+)(?:餘)?[里裡裏](?:許|餘|奇|有奇)?$", tail)
    if m_sq:
        dest = m_sq.group(1).strip() or None
        return dest, m_sq.group(2), None, "里", False, None, "原文缺字"
    # Check standard numeric Chinese distance at end (里 or 程 for frontier tusi stages)
    m_d = re.match(
        r"^(.*?)(亦)?([零〇一二兩两三四五六七八九十百千萬万有又廿卅\d]+)\s*(餘|余)?\s*([里裡裏程])(餘|余|奇|有奇|許)?$",
        tail,
    )
    if m_d:
        dest = m_d.group(1).strip() or None
        qualifier = m_d.group(2) or None
        dist_raw = m_d.group(3)
        approx = bool(m_d.group(4) or m_d.group(6))
        unit = "程" if m_d.group(5) == "程" else "里"
        dist_val = parse_zh_num(dist_raw)
        # Round-trip sanity: never mark 程 (itinerary stage) as 里-verified
        if unit == "程":
            status = "verified_cheng" if (dist_val is not None and dist_val > 0) else "未確認"
        else:
            status = "verified" if (dist_val is not None and dist_val > 0) else "未確認"
        return dest, dist_raw, dist_val, unit, approx, qualifier, status
    # Special case: "千里" (destination + 千里) - already matched above because 千 is in class
    # If no distance number at all (e.g. "東至海" or "東至永昌府潞江安撫司界")
    return tail or None, None, None, None, False, None, "距離記載なし"


def parse_sizhi_and_capitals(sizhi_raw: str, unit_name: str, coord: dict):
    """
    Strictly parse sizhi_raw into (sizhi_list, sizhi_status, capital_distances).
    Never conflates 2-char corner directions (東南/西南/東北/西北) with 1-char (東/南/西/北).
    Never emits duplicate representations like '百二十里約120里'.
    """
    def _empty_cap(status="未確認", flag="原文未記載", note=None):
        return {
            "raw_clause": None, "target_raw": None,
            "distance_raw": None, "distance_value": None, "unit": None,
            "is_approx": False, "status": status, "flag": flag, "flag_note": note,
        }

    is_jingshi_self = (unit_name == "順天府")
    is_nanjing_self = (unit_name == "應天府")

    cap = {
        "to_jingshi": _empty_cap("self_capital", None, "明代首都（北京・京師）") if is_jingshi_self else _empty_cap(),
        "to_nanjing": _empty_cap("self_capital", None, "明代陪都（南京・應天府）") if is_nanjing_self else _empty_cap(),
        "to_buzhengsi": {
            "raw_clause": None, "target_raw": None,
            "distance_raw": None, "distance_value": None, "unit": None,
            "status": "未確認",
        },
    }

    if not sizhi_raw:
        return [], "未確認", cap

    # Normalize full-width / variant punctuation for clause splitting ONLY
    # Also handle cases where '自府治至...' starts after period or comma
    split_text = re.sub(r"[，,。；;]", "|", sizhi_raw)
    clauses = [c.strip() for c in split_text.split("|") if c.strip()]

    sizhi = []
    # Keep track of last direction to resolve "又渡河西北至..." (matched naturally by DIR_RE)
    for cl in clauses:
        # Strip leading unit_name (or 禦夷府 variant) only if clause starts with it
        if cl.startswith(unit_name):
            cl_clean = cl[len(unit_name):].strip()
        elif cl.startswith(unit_name.replace("府", "禦夷府")):
            cl_clean = cl[len(unit_name.replace("府", "禦夷府")):].strip()
        elif cl.startswith(unit_name.replace("都指揮使司", "行都司")):
            cl_clean = cl[len(unit_name.replace("都指揮使司", "行都司")):].strip()
        else:
            cl_clean = cl

        # Normalize simplified direction chars for matching only (never mutate raw_clause!)
        cl_m = _S2T.convert(cl_clean)
        cl_m = cl_m.replace("裡", "里").replace("裏", "里")

        # 1) Check capital / buzhengsi clauses FIRST (so "自府治至京師" never falls into direction)
        m_cap = CAP_RE.match(cl_m) or CAP_BARE_RE.match(cl_m)
        if m_cap:
            target_raw = m_cap.group(1)
            tail = m_cap.group(2)
            # If clause has "至京師亦一千八百里"
            _, dist_raw, dist_val, unit, approx, qual, status = parse_distance_tail(tail)
            # Convert status flags
            flag = None
            flag_note = None
            if status == "原文缺字":
                flag = "原文缺字"
                flag_note = "Wikisource原文が缺字（□）"
            elif status == "他項参照":
                flag = "他項参照"
                flag_note = f"原文記載：{dist_raw}"
            elif status != "verified":
                flag = "未確認"
                flag_note = "数値里程を特定できず"

            rec = {
                "raw_clause": cl_clean,
                "target_raw": target_raw,
                "distance_raw": dist_raw,
                "distance_value": dist_val,
                "unit": unit,
                "is_approx": approx,
                "status": status,
                "flag": flag,
                "flag_note": flag_note,
            }
            if target_raw == "京師" and not is_jingshi_self:
                cap["to_jingshi"] = rec
            elif target_raw in ("南京", "應天府", "江寧府", "江南江寧府") and not is_nanjing_self:
                # Special: for 應天府, "至南京" wouldn't appear; for others record it
                cap["to_nanjing"] = rec
            elif "布政司" in target_raw or "市政司" in target_raw:
                bz_rec = {
                    "raw_clause": cl_clean,
                    "target_raw": target_raw,
                    "distance_raw": dist_raw,
                    "distance_value": dist_val,
                    "unit": unit,
                    "status": status,
                    "flag": None,
                    "flag_note": None,
                }
                if "市政司" in target_raw and "布政司" not in target_raw:
                    bz_rec["flag"] = "校注（底本誤記疑い）"
                    bz_rec["flag_note"] = "原文表記「市政司」をそのまま保持しつつ、布政司の誤記として解釈して収録しています。"
                cap["to_buzhengsi"] = bz_rec
            continue

        # 2) Check directional sizhi clause (2-char corners matched before 1-char cardinals!)
        m_dir = DIR_RE.match(cl_m)
        if m_dir:
            prefix = m_dir.group(1) or None
            direction = m_dir.group(2)
            action = m_dir.group(3) or None
            tail = m_dir.group(4)
            # Verify no extra leading cardinal glued (safety assertion)
            dest, dist_raw, dist_val, unit, approx, qual, status = parse_distance_tail(tail)
            # Clean destination if it starts with a verb like '至'
            if dest:
                dest = dest.strip(" 、，")
            route_parts = [p for p in [prefix, action] if p]
            route_note = "・".join(route_parts) if route_parts else None
            # Reject false matches where destination is a whole historical sentence
            if dest and len(dest) > 28 and dist_val is None:
                continue
            sizhi.append({
                "direction": direction,
                "destination": dest,
                "route_note": route_note,
                "raw_clause": cl_clean,
                "distance_raw": dist_raw,
                "distance_value": dist_val,
                "unit": unit,
                "is_approx": approx,
                "qualifier": qual,
                "parse_status": status,
            })

    # Capital distance sanity cross-check against straight-line distance from Beijing / Nanjing
    if coord and coord.get("lng") is not None and coord.get("lat") is not None:
        lng, lat = coord["lng"], coord["lat"]
        for key, ref_coord, label in [
            ("to_jingshi", BEIJING_COORD, "北京（京師）"),
            ("to_nanjing", NANJING_COORD, "南京（應天府）"),
        ]:
            rec = cap[key]
            if rec.get("status") == "verified" and rec.get("distance_value"):
                straight_km = haversine_km(lng, lat, ref_coord[0], ref_coord[1])
                recorded_km = rec["distance_value"] * LI_TO_KM
                if straight_km > 30:
                    ratio = recorded_km / straight_km
                    rec["straight_km_approx"] = round(straight_km, 1)
                    rec["ratio_to_straight"] = round(ratio, 2)
                    if ratio < CAP_RATIO_MIN or ratio > CAP_RATIO_MAX:
                        rec["flag"] = "要照合（距離比異常）"
                        rec["flag_note"] = (
                            f"校注：直線距離約{straight_km:.0f}km に対し原文{rec['distance_value']}里"
                            f"（換算約{recorded_km:.0f}km、比{ratio:.2f}）。原文表記のまま保持（底本誤記・迂回経路・比定地差異を要確認）。"
                        )

    # Strict non-promotion rule:
    # A unit is "verified" ONLY if it has at least one numeric 里 direction clause!
    # Tusi entries with boundary names only (no 里 distances) become "partial_no_distance".
    has_li_verified = any(x["parse_status"] == "verified" and x.get("unit") == "里" and x.get("distance_value") for x in sizhi)
    if not sizhi:
        sz_status = "未確認"
    elif not has_li_verified:
        sz_status = "partial_no_distance"
    elif all(x["parse_status"] == "verified" for x in sizhi):
        sz_status = "verified"
    else:
        sz_status = "partial"

    return sizhi, sz_status, cap


def build_sizhi_polygon(lng, lat, sizhi_list):
    """
    Generate provisional polygon from >= 3 verified numeric sizhi directions.
    If multiple clauses share the same direction, use the median value (no arbitrary overwrite).
    """
    if lng is None or lat is None:
        return None, None
    by_dir = {}
    for s in sizhi_list:
        if s["parse_status"] == "verified" and s["distance_value"] and s["direction"] in DIR_ANGLES:
            by_dir.setdefault(s["direction"], []).append(s["distance_value"])
    if len(by_dir) < 3:
        return None, None

    dir_vals = {}
    for d, vals in by_dir.items():
        sv = sorted(vals)
        dir_vals[d] = sv[len(sv) // 2]

    # Sort vertices clockwise by azimuth angle
    ordered = sorted(dir_vals.items(), key=lambda kv: DIR_ANGLES[kv[0]])
    ring = []
    for d, li in ordered:
        km = li * LI_TO_KM
        ring.append(project_offset(lng, lat, km, DIR_ANGLES[d]))

    meta = {
        "kind": "auto_from_sizhi",
        "is_provisional": True,
        "external_source": None,
        "li_to_km": LI_TO_KM,
        "direction_count": len(ordered),
        "directions_used": [d for d, _ in ordered],
        "label": "原文四至里程からの自動生成仮ポリゴン（概略・非外部史料）",
    }
    return ring, meta


def main():
    with open(RAW_PATH, "r", encoding="utf-8") as f:
        raw_data = json.load(f)
    with open(COORDS_PATH, "r", encoding="utf-8") as f:
        coords_json = json.load(f)
    coords_map = coords_json.get("units", {})

    toc_provs = parse_toc(raw_data)
    print(f"Parsed TOC: {len(toc_provs)} provinces")

    out_provs = []
    audit = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_url": raw_data["source_url"],
        "toc_revid": raw_data["toc_revid"],
        "totals": {},
        "missing_coords": [],
        "missing_sizhi": [],
        "count_mismatches": [],
        "capital_flags": [],
        "needs_verification_seats": [],
        "subordinate_units": [],
    }

    total_units = 0
    total_counties = 0
    total_sub_zhou = 0
    total_garrisons = 0
    total_tusi = 0
    total_jimi_wei = 0
    total_sizhi_verified = 0
    total_sizhi_partial_no_dist = 0
    total_sizhi_partial = 0
    total_sizhi_missing = 0
    total_needs_verif = 0
    total_unverif_coord = 0
    all_audit_units = []

    for tp in toc_provs:
        pname = tp["name"]
        ov_vol = tp["overview_vol"]
        ov_wt = raw_data["volumes"][str(ov_vol)]["wikitext"]
        ov_units = parse_overview_volume(pname, ov_wt)
        apply_source_verified_subunit_patches(pname, ov_units)
        normalize_garrison_kinds(ov_units)

        # Build lookup by clean_unit_key
        ov_by_key = {}
        for ou in ov_units:
            k = clean_unit_key(ou["name"])
            if k not in ov_by_key:
                ov_by_key[k] = ou

        # Determine final ordered list of units for this province:
        # 1) All primary units in the TOC detail volumes (in TOC order)
        # 2) Any extra units present in overview volume with coords (e.g. 貴州衛所, 四川土府)
        ordered_units = []
        seen_keys = set()

        for ck, vols in tp["unit_to_vols"].items():
            seen_keys.add(ck)
            disp = tp["unit_display_names"].get(ck)
            ou = ov_by_key.get(ck)
            # Match alt keys (e.g. 武定軍民府 vs 武定府, 尋甸軍民府 vs 尋甸府)
            if ou is None:
                for ok, oobj in ov_by_key.items():
                    if ok.replace("軍民", "") == ck.replace("軍民", ""):
                        ou = oobj
                        seen_keys.add(ok)
                        break
            name = disp if disp else (ou["name"] if ou else None)
            if not name:
                continue
            # Keep full formal title when OV has 軍民府 / 都指揮使司 etc. and TOC used shorthand
            if ou and disp:
                if ou["name"].replace("軍民", "") == disp.replace("軍民", "") and "軍民" in ou["name"] and "軍民" not in disp:
                    name = ou["name"]
                elif ("都指揮使司" in ou["name"] or "行都指揮使司" in ou["name"]) and "指揮使司" not in disp:
                    name = ou["name"]
            ordered_units.append((name, vols, ou))

        # Include secondary garrisons/units listed in overview volume (especially 貴州 vol 123 龍里軍民等衛)
        for ou in ov_units:
            ck = clean_unit_key(ou["name"])
            if ck in seen_keys or ck.replace("軍民", "") in {sk.replace("軍民", "") for sk in seen_keys}:
                continue
            # Include 貴州 衛s (普安衛・五開衛 are inside Vol 121; others in Vol 123 龍里軍民等衛)
            coord_key = f"{pname}|{ou['name']}"
            if pname == "貴州" and ou["unit_type"] == "衛" and coord_key in coords_map:
                seen_keys.add(ck)
                w_vols = [121] if ou["name"] in GUIZHOU_VOL121_WEIS else [123]
                ordered_units.append((ou["name"], w_vols, ou))
            # Include 遼東都指揮使司 / 萬全都指揮使司 / 雲南附卷119の羈縻土司 if not already matched
            elif ou["unit_type"] in ("府", "軍民府", "都指揮使司", "行都指揮使司", "鎮") or (
                pname == "雲南" and ou["name"] in YUNNAN_APPENDIX_119_UNITS
            ):
                seen_keys.add(ck)
                # Try matching volume via overview/appendix
                fallback_vols = tp["unit_to_vols"].get(ck, [])
                ordered_units.append((ou["name"], fallback_vols, ou))

        states_out = []
        subordinate_unit_objs = {}
        for uname, vols, ou in ordered_units:
            sub_info = SUBORDINATE_TOC_UNITS.get((pname, uname))
            # Resolve coordinate entry
            coord = coords_map.get(f"{pname}|{uname}")
            if coord is None:
                # Try normalized match inside same province
                for ck_str, cv in coords_map.items():
                    cp, cu = ck_str.split("|", 1)
                    if cp == pname and clean_unit_key(cu) == clean_unit_key(uname):
                        coord = cv
                        break
            if coord is None:
                coord_obj = {
                    "lng": None, "lat": None,
                    "basis": "現代比定地（概略）",
                    "modern_place": "未確認",
                    "confidence": "unverified",
                    "needs_verification": True,
                    "shift_note": "座標データ未登録（推測配置を禁止）",
                }
                if sub_info is None:
                    audit["missing_coords"].append(f"{pname}|{uname}")
            else:
                coord_obj = {
                    "lng": coord["lng"], "lat": coord["lat"],
                    "basis": "現代比定地（概略）",
                    "modern_place": coord.get("modern_place", "未確認"),
                    "confidence": coord.get("confidence", "modern_approx"),
                    "needs_verification": bool(coord.get("needs_verification", False)),
                    "shift_note": coord.get("shift_note"),
                }

            if sub_info is None:
                if coord_obj["confidence"] == "unverified" or coord_obj["lng"] is None:
                    total_unverif_coord += 1
                if coord_obj["needs_verification"]:
                    total_needs_verif += 1
                    audit["needs_verification_seats"].append({
                        "province": pname, "unit": uname,
                        "modern_place": coord_obj["modern_place"],
                        "shift_note": coord_obj["shift_note"],
                    })

            # Correct Guizhou garrison volume (普安衛, 五開衛 -> Vol 121)
            if pname == "貴州" and uname in GUIZHOU_VOL121_WEIS:
                vols = [121]

            # Identify appendix Vol 119 Yunnan tusi units (separate from core detail vols!)
            is_appendix_vol = False
            appendix_vol = None
            search_vols = vols
            if pname == "雲南" and uname in YUNNAN_APPENDIX_119_UNITS and not vols:
                is_appendix_vol = True
                appendix_vol = 119
                search_vols = [119]

            # Extract sizhi & capital distances strictly from verified detail (or explicit appendix) vols
            sizhi_raw, sizhi_vol = find_unit_opening_sizhi(uname, pname, search_vols, raw_data)
            sizhi_list, sizhi_status, cap_dists = parse_sizhi_and_capitals(sizhi_raw, uname, coord_obj)

            full_key = f"{pname}|{uname}"
            is_legacy_171 = full_key in LEGACY_171_SET
            ev_info = STRUCTURAL_SIZHI_EVIDENCE.get(full_key)

            # Unified audit fields (source_status, missing_fields, missing_sizhi_reason)
            missing_fields = []
            if not vols:
                missing_fields.append("detail_vol")
            if coord_obj["lng"] is None or coord_obj["lat"] is None:
                missing_fields.append("coord")

            if sizhi_status == "verified":
                if sub_info is None:
                    total_sizhi_verified += 1
                source_status = "verified"
                missing_sizhi_reason = None
            elif sizhi_status == "partial_no_distance":
                if sub_info is None:
                    total_sizhi_partial_no_dist += 1
                    total_sizhi_missing += 1
                source_status = "partial_no_distance"
                missing_sizhi_reason = "structural_tusi_no_li" if (ev_info and ev_info["kind"] == "tusi_boundary_no_li") else "parser_review"
                missing_fields.append("sizhi_distances")
                if sub_info is None:
                    audit["missing_sizhi"].append({
                        "province": pname, "unit": uname, "vols": vols, "appendix_vol": appendix_vol,
                        "is_legacy_171": is_legacy_171, "source_status": source_status,
                        "reason": missing_sizhi_reason, "note": ev_info["note"] if ev_info else None,
                    })
            elif sizhi_status == "partial":
                if sub_info is None:
                    total_sizhi_partial += 1
                source_status = "partial"
                missing_sizhi_reason = "parser_review"
                missing_fields.append("sizhi_distances")
            else:
                if sub_info is None:
                    total_sizhi_missing += 1
                source_status = "structural_missing" if ev_info else "missing_review"
                missing_sizhi_reason = "structural_no_sizhi" if ev_info else "parser_review"
                missing_fields.append("sizhi_clauses")
                if sub_info is None:
                    audit["missing_sizhi"].append({
                        "province": pname, "unit": uname, "vols": vols, "appendix_vol": appendix_vol,
                        "is_legacy_171": is_legacy_171, "source_status": source_status,
                        "reason": missing_sizhi_reason, "note": ev_info["note"] if ev_info else None,
                    })

            # Collect capital flags (including 布政司 typo/annotation flags)
            for ck_cap in ("to_jingshi", "to_nanjing", "to_buzhengsi"):
                fl = cap_dists[ck_cap].get("flag")
                if fl and fl != "原文未記載" and sub_info is None:
                    audit["capital_flags"].append({
                        "province": pname, "unit": uname, "which": ck_cap,
                        "flag": fl, "raw_clause": cap_dists[ck_cap].get("raw_clause"),
                        "note": cap_dists[ck_cap].get("flag_note"),
                    })

            # Build administrative subdivisions strictly from overview vol
            counties = ou["counties"] if ou else []
            sub_zhous = ou["sub_prefectures"] if ou else []
            garrisons = ou["garrisons"] if ou else []
            jimi_tusi = ou["jimi_tusi"] if ou else []
            jimi_wei = ou.get("jimi_wei", []) if ou else []
            former_garrisons = ou.get("former_garrisons", []) if ou else []
            decl = ou["declared_counts"] if ou else {"raw": None, "zhou": None, "xian": None, "wei": None, "suo": None, "tusi": None}
            unit_type = ou["unit_type"] if ou else infer_unit_type(uname)
            garrison_source_note = ou.get("garrison_source_note") if ou else None
            if sub_info is not None:
                unit_type = "屬州"  # 封域巻で親府の屬州として列挙される單位

            # Verify declared vs extracted counts (州・縣・衛・所・土司)
            dx = decl.get("xian")
            dz = decl.get("zhou")
            dw = decl.get("wei")
            ds = decl.get("suo")
            dt = decl.get("tusi")
            ex = len(counties)
            ez = len(sub_zhous)
            ew = sum(1 for g in garrisons if g.get("kind") == "衛")
            es = sum(1 for g in garrisons if g.get("kind") == "千戶所")
            et = len(jimi_tusi)
            if all(v is None for v in (dx, dz, dw, ds, dt)):
                cv_status = "未確認"
                cv_note = "封域注記に州縣・衛所・土司数の明記なし" if not decl.get("raw") else None
            elif (
                (dx is None or dx == ex)
                and (dz is None or dz == ez)
                and (dw is None or dw == ew)
                and (ds is None or ds == es)
                and (dt is None or dt == et)
            ):
                cv_status = "matched"
                cv_note = None
            else:
                cv_status = "mismatch"
                parts_n = []
                if dx is not None and dx != ex:
                    parts_n.append(f"縣: 原文記載{dx} / 抽出{ex}")
                if dz is not None and dz != ez:
                    parts_n.append(f"州: 原文記載{dz} / 抽出{ez}")
                if dw is not None and dw != ew:
                    parts_n.append(f"衛: 原文記載{dw} / 抽出{ew}")
                if ds is not None and ds != es:
                    parts_n.append(f"所: 原文記載{ds} / 抽出{es}")
                if dt is not None and dt != et:
                    parts_n.append(f"土司: 原文記載{dt} / 抽出{et}")
                cv_note = "、".join(parts_n)
                extra_note = COUNT_MISMATCH_EXPLANATIONS.get((pname, uname))
                if extra_note:
                    cv_note = f"{cv_note}（{extra_note}）"
                if sub_info is None:
                    audit["count_mismatches"].append({
                        "province": pname, "unit": uname, "note": cv_note, "decl_raw": decl.get("raw"),
                        "declared_xian": dx, "extracted_xian": ex,
                        "declared_zhou": dz, "extracted_zhou": ez,
                        "declared_wei": dw, "extracted_wei": ew,
                        "declared_suo": ds, "extracted_suo": es,
                        "declared_tusi": dt, "extracted_tusi": et,
                    })

            count_verification = {
                "status": cv_status,
                "declared_xian": dx,
                "extracted_xian": ex,
                "declared_zhou": dz,
                "extracted_zhou": ez,
                "declared_wei": dw,
                "extracted_wei": ew,
                "declared_suo": ds,
                "extracted_suo": es,
                "declared_tusi": dt,
                "extracted_tusi": et,
                "note": cv_note,
            }

            # Volume metadata strictly from TOC (or explicit appendix_vol for Yunnan Vol 119 tusi)
            primary_vol = vols[0] if vols else None
            link_vol = primary_vol if primary_vol is not None else appendix_vol
            vol_zh = raw_data["volumes"][str(primary_vol)]["vol_zh"] if primary_vol else None
            link_vol_zh = raw_data["volumes"][str(link_vol)]["vol_zh"] if link_vol else None
            ws_page = raw_data["volumes"][str(link_vol)]["page_title"] if link_vol else None
            ws_url = (
                "https://zh.wikisource.org/wiki/" + urllib.parse.quote(ws_page, safe="/")
                if ws_page else None
            )

            # Provisional sizhi polygon (only if >=3 verified directions and coords exist)
            sz_poly, sz_poly_meta = build_sizhi_polygon(coord_obj["lng"], coord_obj["lat"], sizhi_list)

            # Build Japanese concise summary (NO duplicate like 百二十里約120里!)
            ja_parts = [f"{pname}方輿紀要に属する{unit_type}。"]
            if primary_vol:
                vlabel = f"卷{vol_zh}" if len(vols) == 1 else "卷" + "・".join(raw_data["volumes"][str(v)]["vol_zh"] for v in vols)
                ja_parts.append(f"底本：{vlabel}。")
            elif appendix_vol:
                ja_parts.append(f"底本：附卷（卷{link_vol_zh}）。")
            if sub_zhous or counties:
                j_sub = []
                if sub_zhous:
                    j_sub.append(f"屬州{len(sub_zhous)}")
                if counties:
                    j_sub.append(f"屬縣{len(counties)}")
                ja_parts.append("管轄：" + "・".join(j_sub) + "。")
            if garrisons:
                ja_parts.append(f"衛所{len(garrisons)}（屬縣とは別集計）。")
            if jimi_tusi:
                ja_parts.append(f"羈縻・土司{len(jimi_tusi)}（屬縣とは別集計）。")
            if jimi_wei:
                ja_parts.append(f"羈縻衛{len(jimi_wei)}（屬縣とは別集計）。")
            if sizhi_status == "partial_no_distance":
                ja_parts.append("四至：至先のみ記載（里数未確認）。")
            elif sizhi_status == "未確認":
                ja_parts.append("四至八到：未確認。")

            unit_obj = {
                "name": uname,
                "unit_type": unit_type,
                "vol": primary_vol,
                "vols": vols,
                "vol_zh": vol_zh,
                "is_appendix_vol": is_appendix_vol,
                "appendix_vol": appendix_vol,
                "appendix_vol_zh": link_vol_zh if is_appendix_vol else None,
                "wikisource_page": ws_page,
                "wikisource_url": ws_url,
                "overview_vol": ov_vol,
                "overview_note": ou["overview_note"] if ou else None,
                "is_legacy_171": is_legacy_171,
                "source_status": source_status,
                "missing_fields": missing_fields,
                "missing_sizhi_reason": missing_sizhi_reason,
                "lng": coord_obj["lng"],
                "lat": coord_obj["lat"],
                "coord_meta": {
                    "basis": coord_obj["basis"],
                    "modern_place": coord_obj["modern_place"],
                    "confidence": coord_obj["confidence"],
                    "needs_verification": coord_obj["needs_verification"],
                    "shift_note": coord_obj["shift_note"],
                },
                "declared_counts": decl,
                "count_verification": count_verification,
                "counties": counties,
                "sub_prefectures": sub_zhous,
                "garrisons": garrisons,
                "jimi_tusi": jimi_tusi,
                "jimi_wei": jimi_wei,
                "former_garrisons": former_garrisons,
                "garrison_source_note": garrison_source_note,
                "n": len(counties),
                "sizhi_raw": sizhi_raw,
                "sizhi_source_vol": sizhi_vol,
                "sizhi_status": sizhi_status,
                "sizhi": sizhi_list,
                "capital_distances": cap_dists,
                "sizhi_polygon": sz_poly,
                "sizhi_polygon_meta": sz_poly_meta,
                "ja_summary": "".join(ja_parts),
            }
            if sub_info is not None:
                # トップレベル集計には含めず、親ユニットの屬州項目へ詳細を引き継ぐ
                subordinate_unit_objs[uname] = unit_obj
                continue

            states_out.append(unit_obj)
            all_audit_units.append((pname, unit_obj))

            total_units += 1
            total_counties += len(counties)
            total_sub_zhou += len(sub_zhous)
            total_garrisons += len(garrisons)
            total_tusi += len(jimi_tusi)
            total_jimi_wei += len(jimi_wei)

        # 目次獨立項目だが他府の屬州である單位（例：雲州）の詳細を、親の屬州項目へ保持
        for sub_uname, unit_obj in subordinate_unit_objs.items():
            parent_name, sub_note = SUBORDINATE_TOC_UNITS[(pname, sub_uname)]
            parent = next((s for s in states_out if s["name"] == parent_name), None)
            if parent is None:
                print(f"WARNING: parent unit not found for subordinate {pname}|{sub_uname}: {parent_name}")
                continue
            detail_obj = {
                "vol": unit_obj["vol"],
                "vols": unit_obj["vols"],
                "vol_zh": unit_obj["vol_zh"],
                "wikisource_page": unit_obj["wikisource_page"],
                "wikisource_url": unit_obj["wikisource_url"],
                "lng": unit_obj["lng"],
                "lat": unit_obj["lat"],
                "coord_meta": unit_obj["coord_meta"],
                "declared_counts": unit_obj["declared_counts"],
                "count_verification": unit_obj["count_verification"],
                "source_status": unit_obj["source_status"],
                "is_legacy_171": unit_obj["is_legacy_171"],
                "sizhi_raw": unit_obj["sizhi_raw"],
                "sizhi_source_vol": unit_obj["sizhi_source_vol"],
                "sizhi_status": unit_obj["sizhi_status"],
                "sizhi": unit_obj["sizhi"],
                "capital_distances": unit_obj["capital_distances"],
                "sizhi_polygon": unit_obj["sizhi_polygon"],
                "sizhi_polygon_meta": unit_obj["sizhi_polygon_meta"],
                "ja_summary": unit_obj["ja_summary"],
            }
            z_entry = next((z for z in (parent.get("sub_prefectures") or []) if z["name"] == sub_uname), None)
            if z_entry is None:
                z_entry = {
                    "name": sub_uname, "declared_xian_count": None, "declared_tusi_count": None,
                    "counties": [], "jimi_tusi": [], "note": sub_note,
                }
                parent.setdefault("sub_prefectures", []).append(z_entry)
                total_sub_zhou += 1
            z_entry["note"] = sub_note
            z_entry["detail"] = detail_obj
            audit["subordinate_units"].append({
                "province": pname, "unit": sub_uname, "parent": parent_name,
                "vol": unit_obj["vol"], "sizhi_status": unit_obj["sizhi_status"],
                "note": sub_note,
            })

        out_provs.append({
            "name": pname,
            "ja": tp["ja"],
            "overview_vol": ov_vol,
            "detail_vols": tp["detail_vols"],
            "appendix_vols": tp["appendix_vols"],
            "volume_entries": tp["volume_entries"],
            "boundary_meta": {
                "kind": "auto_convex_hull_seats",
                "is_provisional": True,
                "external_source": None,
                "label": "仮領域（収録治所座標の凸包・非外部史料）",
            },
            "states": states_out,
        })

    # D6: Detect mutual sizhi distance discrepancies and attach 校注 (NEVER alter original numbers!)
    by_name_units = {}
    for p in out_provs:
        for u in p["states"]:
            by_name_units.setdefault(u["name"], []).append((p["name"], u))

    def _resolve_mutual_target(dest: str, from_prov: str, from_u: dict):
        if not dest:
            return None
        clean = re.sub(r"^.*?(?:省|布政司)", "", dest).replace("界", "").strip()
        for cand in (dest.strip(), clean):
            cands = by_name_units.get(cand) or by_name_units.get(re.sub(r"府$", "軍民府", cand))
            if not cands:
                continue
            valid = [(pn, u) for pn, u in cands if not (pn == from_prov and u["name"] == from_u["name"])]
            if not valid:
                continue
            same = [x for x in valid if x[0] == from_prov]
            pool = same if same else valid
            if from_u.get("lng") is not None and all(x[1].get("lng") is not None for x in pool):
                pool = sorted(pool, key=lambda x: haversine_km(from_u["lng"], from_u["lat"], x[1]["lng"], x[1]["lat"]))
            return pool[0]
        return None

    mutual_edges = {}
    for p in out_provs:
        pname = p["name"]
        for u in p["states"]:
            for sz in u.get("sizhi") or []:
                dv = sz.get("distance_value")
                if not dv or sz.get("unit") != "里":
                    continue
                tgt = _resolve_mutual_target(sz.get("destination"), pname, u)
                if not tgt:
                    continue
                key_a = (pname, u["name"])
                key_b = (tgt[0], tgt[1]["name"])
                mutual_edges.setdefault((key_a, key_b), []).append((u, sz))

    sizhi_mutual_mismatches = []
    seen_mutual = set()
    for (ka, kb), list_ab in sorted(mutual_edges.items()):
        if (kb, ka) not in mutual_edges or (kb, ka) in seen_mutual:
            continue
        seen_mutual.add((ka, kb))
        ua, sza = list_ab[0]
        ub, szb = mutual_edges[(kb, ka)][0]
        d1 = sza["distance_value"]
        d2 = szb["distance_value"]
        if d1 == d2:
            continue
        diff = abs(d1 - d2)
        pct = diff / max(d1, d2)
        if diff >= 30 or pct >= 0.10:
            sza["mutual_note"] = (
                f"相互里程差（校注）：{kb[1]}條では{ka[1]}まで{szb['direction']}{d2}里（差{diff}里）。原文のまま保持。"
            )
            szb["mutual_note"] = (
                f"相互里程差（校注）：{ka[1]}條では{kb[1]}まで{sza['direction']}{d1}里（差{diff}里）。原文のまま保持。"
            )
            sizhi_mutual_mismatches.append({
                "a": f"{ka[0]}/{ka[1]}", "a_dir": sza["direction"], "a_li": d1, "a_raw": sza["raw_clause"],
                "b": f"{kb[0]}/{kb[1]}", "b_dir": szb["direction"], "b_li": d2, "b_raw": szb["raw_clause"],
                "diff_li": diff, "diff_pct": round(pct * 100, 1),
            })
    audit["sizhi_mutual_mismatches"] = sizhi_mutual_mismatches

    # Compute structured missing_directions_breakdown (synced to BOTH audit_report.json and readshi_data.js)
    missing_units = [(pn, u) for pn, u in all_audit_units if u["sizhi_status"] != "verified"]
    legacy_5 = [
        {"province": pn, "unit": u["name"], "vol": u["vol"], "appendix_vol": u["appendix_vol"],
         "source_status": u["source_status"], "missing_sizhi_reason": u["missing_sizhi_reason"],
         "note": (STRUCTURAL_SIZHI_EVIDENCE.get(f"{pn}|{u['name']}") or {}).get("note")}
        for pn, u in missing_units if u["is_legacy_171"]
    ]
    restored_7 = [
        {"province": pn, "unit": u["name"], "vol": u["vol"], "appendix_vol": u["appendix_vol"],
         "source_status": u["source_status"], "missing_sizhi_reason": u["missing_sizhi_reason"],
         "note": (STRUCTURAL_SIZHI_EVIDENCE.get(f"{pn}|{u['name']}") or {}).get("note")}
        for pn, u in missing_units if not u["is_legacy_171"]
    ]
    reason_no_sizhi = [
        f"{pn}/{u['name']}" for pn, u in missing_units if u["missing_sizhi_reason"] == "structural_no_sizhi"
    ]
    reason_tusi_no_li = [
        f"{pn}/{u['name']}" for pn, u in missing_units if u["missing_sizhi_reason"] == "structural_tusi_no_li"
    ]
    reason_parser_review = [
        f"{pn}/{u['name']}" for pn, u in missing_units if u["missing_sizhi_reason"] == "parser_review"
    ]
    core_vol_units = [(pn, u) for pn, u in all_audit_units if u["vol"] is not None]
    core_vol_diff_units = [
        {"province": pn, "unit": u["name"], "vol": u["vol"], "source_status": u["source_status"],
         "note": (STRUCTURAL_SIZHI_EVIDENCE.get(f"{pn}|{u['name']}") or {}).get("note")}
        for pn, u in core_vol_units if u["sizhi_status"] != "verified"
    ]

    miss_set = {f"{pn}/{u['name']}" for pn, u in missing_units}
    unverif_coord_set = {f"{pn}/{u['name']}" for pn, u in all_audit_units if u["lng"] is None or u["lat"] is None}

    missing_directions_breakdown = {
        "total": len(missing_units),
        "legacy_5": legacy_5,
        "legacy_5_count": len(legacy_5),
        "restored_7": restored_7,
        "restored_7_count": len(restored_7),
        "reason_structural": {
            "count": len(reason_no_sizhi) + len(reason_tusi_no_li),
            "no_sizhi_same_city_or_ref_count": len(reason_no_sizhi),
            "no_sizhi_same_city_or_ref": reason_no_sizhi,
            "tusi_boundary_no_li_count": len(reason_tusi_no_li),
            "tusi_boundary_no_li": reason_tusi_no_li,
        },
        "reason_parser_review": {
            "count": len(reason_parser_review),
            "units": reason_parser_review,
        },
        "core_vol_vs_sizhi_diff": {
            "core_vol_count": len(core_vol_units),
            "sizhi_verified_count": total_sizhi_verified,
            "diff_count": len(core_vol_diff_units),
            "units": core_vol_diff_units,
        },
        "overlap_with_unverified_coords": {
            "unverified_coords_count": len(unverif_coord_set),
            "intersection_count": len(miss_set & unverif_coord_set),
            "intersection_units": sorted(miss_set & unverif_coord_set),
            "missing_sizhi_only_count": len(miss_set - unverif_coord_set),
            "missing_sizhi_only_units": sorted(miss_set - unverif_coord_set),
            "unverified_coords_only_count": len(unverif_coord_set - miss_set),
            "unverified_coords_only_units": sorted(unverif_coord_set - miss_set),
        },
    }
    audit["missing_directions_breakdown"] = missing_directions_breakdown

    # 要考証座標の分類（座標未登録7件と、比定地はあるが要確認の48件）
    nv_units = [(pn, u) for pn, u in all_audit_units if u.get("coord_meta", {}).get("needs_verification")]
    nv_unverified = [(pn, u) for pn, u in nv_units if u.get("lng") is None or u.get("lat") is None]
    nv_by_prov = {}
    for pn, u in nv_units:
        nv_by_prov[pn] = nv_by_prov.get(pn, 0) + 1
    needs_verification_breakdown = {
        "total": len(nv_units),
        "unverified_coords_count": len(nv_unverified),
        "unverified_coords_units": [f"{pn}/{u['name']}" for pn, u in nv_unverified],
        "coord_review_count": len(nv_units) - len(nv_unverified),
        "by_province": [{"province": pn, "count": nv_by_prov[pn]} for pn in [p["name"] for p in out_provs] if pn in nv_by_prov],
        "note": (
            "「要考証」は比定が誤りであることを意味せず、座標が概略値であることや遷治・水没・同城・"
            "現代市中心との乖離・羈縻土府等の確認を要することを示す。内訳は、現代比定地はあるが要確認の"
            f"{len(nv_units) - len(nv_unverified)}件と、座標データ未登録（地図非表示）の{len(nv_unverified)}件の合計。"
            "個別理由は各ユニットの coord_meta.shift_note に記載。"
        ),
    }
    audit["needs_verification_breakdown"] = needs_verification_breakdown

    audit["totals"] = {
        "provinces": len(out_provs),
        "units": total_units,
        "core_vol_units": len(core_vol_units),
        "appendix_vol_units": total_units - len(core_vol_units),
        "sub_prefectures": total_sub_zhou,
        "counties": total_counties,
        "garrisons": total_garrisons,
        "jimi_tusi": total_tusi,
        "jimi_wei": total_jimi_wei,
        "sizhi_verified": total_sizhi_verified,
        "sizhi_partial_no_distance": total_sizhi_partial_no_dist,
        "sizhi_partial": total_sizhi_partial,
        "sizhi_missing": total_sizhi_missing,
        "needs_verification_coords": total_needs_verif,
        "unverified_coords": total_unverif_coord,
        "count_mismatches": len(audit["count_mismatches"]),
        "capital_flags": len(audit["capital_flags"]),
        "sizhi_mutual_mismatches": len(audit["sizhi_mutual_mismatches"]),
    }

    dataset = {
        "meta": {
            "title": "讀史方輿紀要・明代天下輿図（Wikisource再検証版）",
            "source_url": raw_data["source_url"],
            "source_toc_revid": raw_data["toc_revid"],
            "fetched_at": raw_data["fetched_at"],
            "built_at": audit["generated_at"],
            "li_to_km_approx": LI_TO_KM,
            "capital_ratio_thresholds": {"min": CAP_RATIO_MIN, "max": CAP_RATIO_MAX},
            "totals": audit["totals"],
            "missing_directions_breakdown": missing_directions_breakdown,
            "needs_verification_breakdown": needs_verification_breakdown,
            "field_notes": {
                "ja_summary": "機械生成の構造メタデータ（UI本文には直接表示せず、画面では原文照合表および形勢論の現代語訳・要約を使用）。",
                "overview_note": "null の場合は封域巻の項目直下に括弧書き注記が存在しないことを示す。",
            },
            "strict_policy": "推測・穴埋め禁止。Wikisource原文と照合できない項目は null / 未確認 として出力。",
        },
        "provinces": out_provs,
    }

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(dataset, f, ensure_ascii=False, indent=2)

    js_str = "window.ReadshiData = " + json.dumps(dataset, ensure_ascii=False, separators=(",", ":")) + ";\n"
    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write(js_str)

    with open(OUT_AUDIT, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)

    print("=== BUILD SUMMARY ===")
    for k, v in audit["totals"].items():
        print(f"  {k}: {v}")
    print(f"Saved {OUT_JS} ({os.path.getsize(OUT_JS)/1024:.1f} KB)")
    print(f"Saved {OUT_AUDIT}")


if __name__ == "__main__":
    main()
