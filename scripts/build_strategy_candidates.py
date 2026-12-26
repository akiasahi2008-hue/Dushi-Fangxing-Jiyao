# -*- coding: utf-8 -*-
"""
build_strategy_candidates.py
============================
『讀史方輿紀要』原文から、まだ史跡レイヤー（strategy_curation.SITES）に
入っていない「局地戦・史跡」候補を機械抽出し、スコア付きバックログ
（data/strategy_candidates.json / .csv）を生成する。

目的:
  - 候補の再抽出を再現可能にし、追加済み・却下済みを管理する
  - 人がレビューしやすいよう、原文抜粋・巻・府州・種別・スコア・フラグを付ける
  - 出力はあくまで候補。公開データ（js/strategy_data.js）には自動投入しない。
    採用時は scripts/strategy_curation.py に人手で追加し、build_strategy_data.py の
    検証を通す。
"""
import csv
import hashlib
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
ROOT = os.path.dirname(SCRIPT_DIR)
RAW_PATH = os.path.join(ROOT, "data", "wikisource_raw.json")
DS_PATH = os.path.join(ROOT, "data", "readshi_dataset.json")
OUT_JSON = os.path.join(ROOT, "data", "strategy_candidates.json")
OUT_CSV = os.path.join(ROOT, "data", "strategy_candidates.csv")
REVIEW_PATH = os.path.join(ROOT, "data", "strategy_candidates_review.json")

from build_strategy_data import clean_wiki, norm, extract_xingshi  # noqa: E402
from strategy_curation import SITES  # noqa: E402

# ---------------------------------------------------------------------------
# 既存史跡の別名（照合・重複検出用）。site id をキーにする。
# ---------------------------------------------------------------------------
SITE_ALIASES = {
    "changping": ["長平", "長平城", "長平關", "長平古戦場"],
    "mating": ["馬陵", "馬陵道", "馬陵城"],
    "hangu": ["函谷關", "函谷", "函谷城"],
    "hulao": ["虎牢", "虎牢關", "虎牢城", "成皋", "成皐"],
    "handan": ["邯鄲", "邯鄲城", "邯鄲縣"],
    "xingyang": ["滎陽", "滎陽城", "滎陽縣"],
    "hongmen": ["鴻門", "鴻門坂"],
    "jingxing": ["井陘", "井陘關", "井陘口", "井陘道"],
    "julu": ["鉅鹿", "鉅鹿城", "鉅鹿郡", "巨鹿", "巨鹿城"],
    "gaixia": ["垓下", "垓下城"],
    "guandu": ["官渡", "官渡城", "官渡口"],
    "wuchao": ["烏巢", "烏巣", "烏巢城"],
    "xiaoyaojin": ["合肥", "合肥城", "合肥縣", "逍遥津", "逍遙津"],
    "chibi": ["赤壁", "赤壁山", "赤壁磯"],
    "jieting": ["街亭", "街亭城"],
    "wuzhangyuan": ["五丈原"],
    "dingjunshan": ["定軍山"],
    "jianmen": ["劍門", "劍門關", "劍門山", "劍門城", "劍閣", "劍州"],
    "feishui": ["淝水", "肥水", "壽陽", "壽陽城", "壽春", "壽春城", "壽州"],
    "zhongli": ["鍾離", "鍾離城", "鍾離縣", "鍾離郡"],
    "yubi": ["玉壁", "玉壁城", "玉壁戍"],
    "tongguan": ["潼關", "潼關城", "潼關口"],
    "suiyang": ["睢陽", "睢陽城", "睢陽郡"],
    "fanyang": ["范陽", "範陽", "范陽城", "幽州", "幽州城"],
    "yancheng": ["郾城", "郾城縣", "郾城鎮"],
    "zhuxian": ["朱仙鎮"],
    "caishi": ["采石", "採石", "采石磯", "採石磯", "采石山"],
    "xiangyang": ["襄陽", "襄陽城", "襄陽府", "樊城"],
    "diaoyucheng": ["釣魚城", "釣魚山"],
    "yashan": ["崖山", "厓山", "崖門", "崖門山"],
    "poyang": ["鄱陽湖", "鄱陽", "湖口", "湖口縣", "康郎山"],
    "tumu": ["土木", "土木堡", "土木驛"],
    "juyong": ["居庸關", "居庸", "居庸山", "居庸口"],
    "shanhai": ["山海關", "山海衛"],
    "zijing": ["紫荊關", "紫荊"],
    "daoma": ["倒馬關", "倒馬"],
    "dongchang": ["東昌", "東昌府", "東昌城", "聊城", "聊城縣"],
    "yiling": ["夷陵", "夷陵城", "夷陵郡", "夷陵縣", "西陵", "猇亭"],
    "gaoping": ["高平", "高平城", "高平縣", "高平郡"],
    "shunchang": ["順昌", "順昌城", "順昌府"],
    "heshangyuan": ["和尚原"],
    "xianrenguan": ["仙人關"],
    "raofengguan": ["饒風關", "饒風嶺", "饒風"],
    "baigouhe": ["白溝河", "白溝"],
    "jiahe": ["夾河", "夾河關"],
    "lingbi": ["靈璧", "靈壁", "靈璧城", "靈璧縣"],
    "jinchuanmen": ["金川門"],
    "fengtian": ["奉天", "奉天城", "奉天縣"],
    "baixiang": ["柏鄉", "柏郷", "柏鄉城", "柏鄉縣"],
}

# ---------------------------------------------------------------------------
# 戦闘語・種別
# ---------------------------------------------------------------------------
CUES = (
    r"(之戰|大戰|力戰|苦戰|決戰|水戰|野戰|巷戰|戰於|戰于|敗於|敗于|大敗|敗績|敗走|敗退|"
    r"大破|擊破|破之|攻破|攻拔|攻陷|拔其|克其|陷其|斬首|伏兵|圍攻|進圍|來圍|解圍|"
    r"襲擊|掩擊|邀擊|追擊|拒守|死守|城陷|陷城|拔城|克城|陷沒|戰死|死之|乘勝|進薄|逼城|"
    r"為[^，。]{1,8}所敗|敗死)"
)
RE_CUE = re.compile(CUES)
RE_STRONG = re.compile(
    r"(之戰|大戰|決戰|水戰|野戰|戰於|戰于|大敗|大破|擊破|攻破|攻拔|攻陷|進圍|包圍|解圍|"
    r"伏兵|追擊|襲擊|掩擊|邀擊|為[^，。]{1,8}所敗|敗死)"
)
RE_RESULT = re.compile(
    r"(敗走|敗退|敗死|大敗|大破|戰死|死之|陷沒|陷城|城陷|克之|拔之|攻拔|攻破|降|遁|退走|"
    r"全軍|覆沒|殲|盡獲|遂克|乃克)"
)
RE_CLASSICAL = re.compile(
    r"《(?:左傳|公羊傳|穀梁傳|史記|漢書|後漢書|三國志|晉書|宋書|南齊書|梁書|陳書|魏書|"
    r"北齊書|周書|隋書|舊唐書|新唐書|五代史|新五代史|宋史|遼史|金史|元史|明史|通鑑|"
    r"資治通鑑|通典|元和志|寰宇記|水經注|一統志)》"
)
RE_STRATEGY = re.compile(r"(險要|險固|要衝|衝要|控制|控扼|扼|咽喉|門戶|重地|戍守|要害|襟要|鎖鑰|藩屏)")
RE_YEAR = re.compile(r"(?:建武|永平|建初|元和|長慶|寶曆|會昌|大中|中和|光啟|文德|龍紀|景福|乾寧|光化|天復|天祐|貞觀|武德|總章|顯慶|開元|天寶|至德|乾元|上元|廣德|大曆|建中|興元|貞元|永貞|開成|咸通|乾符|廣明|建炎|紹興|紹熙|嘉定|淳熙|淳祐|景定|咸淳|宣和|政和|崇寧|元符|紹聖)[^，。]{0,4}年")
RE_DIST = re.compile(r"(?:在|去|距)[^，。]{0,10}[東西南北]?[^，。]{0,6}(?:里|步)")
RE_DIR = re.compile(r"在[^，。]{0,14}[東西南北]")
FORT_SUFFIX = tuple("城關関鎮鎭堡寨砦口臺台亭壁壘壘戍隘門門倉場驛驛屯所衛衞縣郡州府")
NATURE_SUFFIX = tuple("山水江河湖海嶺峰峯谷原坡岡岡洲沙灘灘溪澗泉井池澤陂塘橋津渡")
PASS_SUFFIX = tuple("關関口隘寨砦堡戍津渡橋門")

ERA_HINTS = [
    ("春秋", "春秋"), ("戰國", "戦国"), ("秦", "秦"), ("楚漢", "楚漢"),
    ("三國", "三国"), ("三國", "三国"), ("建安", "三国"), ("赤壁", "三国"),
    ("晉", "晋"), ("南北朝", "南北朝"), ("隋", "隋"), ("唐", "唐"),
    ("五代", "五代"), ("宋", "宋"), ("遼", "遼"), ("金", "金"),
    ("元", "元"), ("明", "明"),
]


def stable_id(lead):
    return "c" + hashlib.md5(lead.encode("utf-8")).hexdigest()[:8]


def build_alias_lookup():
    aliases = {}
    for s in SITES:
        sid = s["id"]
        base = norm(s["name"])
        names = [base, re.sub(r"古戦場$", "", base), re.sub(r"（.*?）", "", base)]
        names += re.split(r"[・（）()、\s]", base)
        names += SITE_ALIASES.get(sid, [])
        for nm in names:
            nm = nm.strip()
            if len(nm) >= 2:
                aliases[nm] = sid
    # 長い別名を優先
    return dict(sorted(aliases.items(), key=lambda kv: -len(kv[0])))


def alias_match(name, aliases):
    if name in aliases:
        return aliases[name]
    if len(name) >= 3:
        for a, sid in aliases.items():
            if len(a) >= 3 and (a in name or name in a):
                return sid
    return None


def direct_place(lead, text):
    """lead の出現（再出を含む）が戦闘キューの前20字〜後12字にあるか"""
    if len(lead) < 2:
        return False
    poses = [m.start() for m in re.finditer(re.escape(lead), text)]
    if not poses:
        return False
    cues = list(RE_CUE.finditer(text))
    for pos in poses:
        for m in cues:
            if m.start() - 20 <= pos <= m.end() + 12:
                return True
    return False


def find_direct_cue(lead, text):
    cues = list(RE_CUE.finditer(text))
    poses = [m.start() for m in re.finditer(re.escape(lead), text)]
    best = None
    for m in cues:
        for pos in poses:
            if m.start() - 20 <= pos <= m.end() + 12:
                d = abs(pos - m.start())
                if best is None or d < best[0]:
                    best = (d, m)
    return best[1] if best else (cues[0] if cues else None)


def sentence_spans(text):
    spans = []
    start = 0
    for m in re.finditer(r"[。！？；]", text):
        spans.append((start, m.end()))
        start = m.end()
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def make_excerpt(lead, text, cue):
    """原文の部分文字列として切り出せる、戦闘記述を中心とした抜粋（目安40〜220字）"""
    spans = sentence_spans(text)
    if not spans:
        return text[:220]
    scored = []
    for i, (a, b) in enumerate(spans):
        sn = text[a:b]
        sc = 0
        if cue is not None and cue.start() < b and cue.end() > a:
            sc += 6
        if lead in sn:
            sc += 2
        if RE_RESULT.search(sn):
            sc += 2
        if RE_CUE.search(sn):
            sc += 2
        scored.append((sc, -abs((a + b) // 2 - (cue.start() if cue else 0)), i))
    _, _, best_i = max(scored)
    a, b = spans[best_i]
    # 短すぎれば前後を足す（最大220字）
    j = best_i - 1
    while a > 0 and len(text[a:b]) < 60 and j >= 0:
        a = spans[j][0]
        j -= 1
    j = best_i + 1
    while b < len(text) and len(text[a:b]) < 80 and j < len(spans):
        b = spans[j][1]
        j += 1
    if b - a > 240:
        # 戦闘キューを中心に窓を切る
        center = cue.start() if cue else (a + b) // 2
        a = max(a, center - 100)
        b = min(b, center + 140)
    return text[a:b]


def detect_class(lead):
    if lead.endswith(FORT_SUFFIX):
        return "fort_admin"
    if lead.endswith(NATURE_SUFFIX):
        return "nature"
    return "other"


def era_hint(text):
    out = []
    for pat, label in ERA_HINTS:
        if pat in text and label not in out:
            out.append(label)
        if len(out) >= 3:
            break
    return "/".join(out)


def main():
    raw = json.load(io.open(RAW_PATH, encoding="utf-8"))
    ds = json.load(io.open(DS_PATH, encoding="utf-8"))
    aliases = build_alias_lookup()
    site_by_id = {s["id"]: s for s in SITES}

    # 府州キー・府州名・収録巻
    key_vols = {}
    state_names = set()
    province_names = set()
    vol_to_keys = defaultdict(set)
    for pv in ds["provinces"]:
        province_names.add(pv["name"])
        for st in pv["states"]:
            key = pv["name"] + "|" + st["name"]
            state_names.add(st["name"])
            key_vols[key] = set(st.get("vols") or [])
            for v in st.get("vols") or []:
                vol_to_keys[v].add(key)

    # 原文クリーン済みテキスト
    vols = sorted(raw["volumes"].keys(), key=lambda x: int(x))
    texts = {}
    for k in vols:
        v = int(k)
        texts[v] = clean_wiki(norm(raw["volumes"][k].get("wikitext", "")), keep_annotate=True)

    # 府州ブロックから (vol -> [(start, end, key)]) を作る
    _, _, _, blocks = extract_xingshi(raw, ds)
    ranges_by_vol = defaultdict(list)
    for key, (v, block) in blocks.items():
        cb = clean_wiki(block, keep_annotate=True)
        full = texts.get(v, "")
        if not cb:
            continue
        pos = full.find(cb)
        if pos < 0:
            # 境界の空白除去などの差で見つからない場合は状態名から前方一致で探す
            stname = key.split("|", 1)[1]
            pos = full.find(stname)
            if pos < 0:
                continue
            ranges_by_vol[v].append([pos, len(full), key, cb])
        else:
            ranges_by_vol[v].append([pos, pos + len(cb), key, cb])
    for v, rs in ranges_by_vol.items():
        rs.sort(key=lambda x: x[0])
        # 見つかったブロックが重なる場合は後続を優先して切り詰め
        for i in range(len(rs) - 1):
            rs[i][1] = min(rs[i][1], rs[i + 1][0])

    def state_at(v, pos):
        rs = ranges_by_vol.get(v)
        if not rs:
            return None
        for a, b, key, _ in rs:
            if a <= pos < b:
                return key
        # 巻頭など最初の府州ブロックより前は、その巻に1府州しかなければそれに寄せる
        keys = {r[2] for r in rs}
        if len(keys) == 1 and pos < rs[0][0]:
            return rs[0][2]
        return None

    # エントリ抽出
    entries = []
    for v in sorted(texts):
        full = texts[v]
        seps = list(re.finditer(r"[○:◎◇]", full))
        if not seps:
            continue
        for i, m in enumerate(seps):
            start = m.end()
            end = seps[i + 1].start() if i + 1 < len(seps) else len(full)
            rawseg = full[start:end]
            seg = rawseg.strip(" ：:　\t")
            if not seg:
                continue
            # 先頭の空白を除いた位置
            lead_off = start + (len(rawseg) - len(rawseg.lstrip(" ：:　\t")))
            mm = re.match(r"([^，。：：（(、；\s]{1,16})", seg)
            lead = mm.group(1) if mm else ""
            if lead.startswith("卷") or len(lead) < 2:
                continue
            ents = {
                "vol": v,
                "lead": lead,
                "text": seg,
                "offset": lead_off,
                "state": state_at(v, lead_off),
            }
            ents["cues"] = list(RE_CUE.finditer(seg))
            if not ents["cues"]:
                continue
            ents["direct"] = direct_place(lead, seg)
            entries.append(ents)

    # リード名の巻出現数（同名地名の判定用）
    name_vols = defaultdict(set)
    for e in entries:
        name_vols[e["lead"]].add(e["vol"])

    # 直接言及エントリを地名ごとにまとめる
    direct_by_lead = defaultdict(list)
    for e in entries:
        if e["direct"]:
            direct_by_lead[e["lead"]].append(e)

    # 既存サイトの府州別件数（地域補完スコア用）
    sites_by_state = Counter()
    for s in SITES:
        for part in re.split(r"・|、", s.get("state", "")):
            sites_by_state[part] += 1

    # レビュー上書き
    overrides = {}
    if os.path.exists(REVIEW_PATH):
        rv = json.load(io.open(REVIEW_PATH, encoding="utf-8"))
        overrides = rv.get("overrides", {})

    candidates = []
    skipped_covered = 0
    covered_approved = 0
    for lead, es in direct_by_lead.items():
        cid = stable_id(lead)
        sid = alias_match(lead, aliases)
        if sid:
            skipped_covered += 1
            if overrides.get(cid, {}).get("status") == "approved":
                covered_approved += 1
            continue

        # 代表エントリを選ぶ（直接言及のうち、キュー数・再出・長さが大きいもの）
        es_sorted = sorted(
            es,
            key=lambda e: (-len(e["cues"]), -e["text"].count(lead), -len(e["text"]), e["vol"]),
        )
        e = es_sorted[0]
        text = e["text"]
        v = e["vol"]
        st = e["state"]
        cues = e["cues"]
        cue = find_direct_cue(lead, text)
        n_cues = len(cues)
        lead_count = text.count(lead)
        excerpt = make_excerpt(lead, text, cue)
        cls = detect_class(lead)
        broad_admin = lead in state_names or lead in province_names
        foreign = (v in (38, 112)) or (st is not None and ("朝鮮" in st or "安南" in st))
        ambiguous = len(name_vols[lead]) >= 2
        existing_mentions = []
        for a, xid in aliases.items():
            if len(a) >= 3 and a in text and xid != sid:
                if xid not in existing_mentions:
                    existing_mentions.append(xid)
        no_state = st is None

        # ---- スコア ----
        # 1. 原文の明確さ（25）
        s_clarity = 10
        if RE_STRONG.search(text):
            s_clarity += 4
        if n_cues >= 2:
            s_clarity += 3
        if n_cues >= 4:
            s_clarity += 2
        if lead_count >= 2:
            s_clarity += 3
        if RE_RESULT.search(text):
            s_clarity += 3
        s_clarity = min(25, s_clarity)

        # 2. 歴史的重要性の手がかり（20）※自動ヒューリスティック。最終評価は人手。
        s_importance = 7
        if n_cues >= 2:
            s_importance += 3
        if n_cues >= 4:
            s_importance += 3
        if RE_CLASSICAL.search(text):
            s_importance += 3
        if RE_YEAR.search(text):
            s_importance += 2
        if len(text) >= 160:
            s_importance += 2
        s_importance = min(20, s_importance)

        # 3. 地域補完性（15）: 現在その府州に史跡が少ないほど高い
        cnt = sites_by_state.get(st, 0) if st else 0
        if cnt == 0:
            s_coverage = 15
        elif cnt == 1:
            s_coverage = 12
        elif cnt == 2:
            s_coverage = 9
        elif cnt <= 4:
            s_coverage = 6
        else:
            s_coverage = 3

        # 4. 位置比定の手がかり（15）
        s_location = 6
        if RE_DIST.search(text):
            s_location += 4
        if RE_DIR.search(text):
            s_location += 3
        if re.search(r"(即今|今為|今曰|今名|今之|今縣|今府|今州)", text):
            s_location += 2
        s_location = min(15, s_location)

        # 5. 要衝性（10）
        if cls == "fort_admin":
            s_strategy = 8
        elif cls == "nature":
            s_strategy = 5
        else:
            s_strategy = 4
        if lead.endswith(PASS_SUFFIX) or lead.endswith(("城", "壁", "壘", "寨", "砦", "堡")):
            s_strategy += 2
        if RE_STRATEGY.search(text):
            s_strategy += 2
        s_strategy = min(10, s_strategy)

        # 6. メタ整備のしやすさ（10）
        s_meta = 6
        if st is not None:
            s_meta += 2
        if 30 <= len(excerpt) <= 220:
            s_meta += 1
        if 2 <= len(lead) <= 8:
            s_meta += 1
        s_meta = min(10, s_meta)

        # 7. 独立性（5）
        s_unique = 5
        if existing_mentions:
            s_unique -= 3
        if foreign:
            s_unique -= 3
        if broad_admin:
            s_unique -= 2
        if ambiguous:
            s_unique -= 1
        s_unique = max(0, min(5, s_unique))

        total = s_clarity + s_importance + s_coverage + s_location + s_strategy + s_meta + s_unique

        ov = overrides.get(cid, {})
        adjust = int(ov.get("manual_adjust", 0) or 0)
        total = max(0, min(100, total + adjust))

        flags = []
        if existing_mentions:
            flags.append("existing_mention:" + ",".join(existing_mentions))
        if foreign:
            flags.append("foreign_appendix")
        if broad_admin:
            flags.append("broad_admin")
        if ambiguous:
            flags.append("ambiguous_name")
        if no_state:
            flags.append("no_state")
        if len(lead) == 2:
            flags.append("short_name")
        if ov.get("flags"):
            flags.append(str(ov["flags"]))

        candidate = {
            "candidate_id": cid,
            "rank": 0,
            "tier": "",
            "name": lead,
            "name_class": cls,
            "is_fort_candidate": bool(cls == "fort_admin" and not broad_admin and not foreign),
            "vol": v,
            "vols": sorted({x["vol"] for x in es} | set(name_vols[lead])),
            "state": st,
            "total_score": total,
            "manual_adjust": adjust,
            "scores": {
                "clarity": s_clarity,
                "importance": s_importance,
                "coverage": s_coverage,
                "location": s_location,
                "strategy": s_strategy,
                "meta": s_meta,
                "unique": s_unique,
            },
            "flags": flags,
            "cue": cue.group(0) if cue else "",
            "cue_count": n_cues,
            "era_hint": era_hint(text),
            "excerpt": excerpt,
            "entry_len": len(text),
            "status": ov.get("status", "new"),
            "batch": ov.get("batch", None),
            "linked_site_id": ov.get("linked_site_id", None),
            "note": ov.get("note", ""),
        }
        candidates.append(candidate)

    candidates.sort(
        key=lambda c: (
            -c["total_score"],
            0 if c["is_fort_candidate"] else 1,
            -c["cue_count"],
            -c["scores"]["location"],
            c["name"],
        )
    )
    for i, c in enumerate(candidates, 1):
        c["rank"] = i
        t = c["total_score"]
        c["tier"] = "S" if t >= 80 else "A" if t >= 70 else "B" if t >= 60 else "C" if t >= 50 else "D"

    meta = {
        "generated_by": "scripts/build_strategy_candidates.py",
        "source": "data/wikisource_raw.json / data/readshi_dataset.json",
        "criteria": {
            "direct_in_window": "リード地名が戦闘キュー（大敗・大破・撃破・攻抜・戦於など）の前20字〜後12字に出現",
            "score_total": 100,
            "scores": {
                "clarity": 25, "importance": 20, "coverage": 15, "location": 15,
                "strategy": 10, "meta": 10, "unique": 5,
            },
            "note": "スコアは自動抽出時の目安。最終的な重要度・採用可否は人手でレビューする。",
        },
        "counts": {
            "entries_with_cues": len(entries),
            "direct_entries": sum(1 for e in entries if e["direct"]),
            "direct_leads": len(direct_by_lead),
            "covered_direct_leads": skipped_covered,
            "covered_approved": covered_approved,
            "review_overrides": len(overrides),
            "candidates": len(candidates),
            "fort_candidates": sum(1 for c in candidates if c["is_fort_candidate"]),
            "by_tier": dict(Counter(c["tier"] for c in candidates)),
            "by_status": dict(Counter(c["status"] for c in candidates)),
        },
    }
    out = {"meta": meta, "candidates": candidates}
    with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write("\n")

    csv_cols = [
        "rank", "tier", "candidate_id", "name", "name_class", "is_fort_candidate",
        "vol", "state", "total_score", "manual_adjust",
        "score_clarity", "score_importance", "score_coverage", "score_location",
        "score_strategy", "score_meta", "score_unique",
        "flags", "era_hint", "cue", "cue_count", "excerpt",
        "status", "batch", "linked_site_id", "note",
    ]
    with io.open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=csv_cols)
        w.writeheader()
        for c in candidates:
            row = {k: c.get(k) for k in csv_cols}
            row["flags"] = "; ".join(c["flags"])
            for sk in ("clarity", "importance", "coverage", "location", "strategy", "meta", "unique"):
                row["score_" + sk] = c["scores"][sk]
            w.writerow(row)

    print("entries_with_cues:", meta["counts"]["entries_with_cues"])
    print("direct_entries:", meta["counts"]["direct_entries"],
          "direct_leads:", meta["counts"]["direct_leads"],
          "covered:", meta["counts"]["covered_direct_leads"],
          "candidates:", meta["counts"]["candidates"],
          "fort:", meta["counts"]["fort_candidates"])
    print("by_tier:", meta["counts"]["by_tier"])
    print("wrote:", OUT_JSON, OUT_CSV)
    print("\nTOP 40:")
    for c in candidates[:40]:
        print("%2d %s %3d %-10s %-8s v%-3d %-18s cues=%-2d flags=%s | %s" % (
            c["rank"], c["tier"], c["total_score"], c["name"], c["name_class"],
            c["vol"], (c["state"] or "-")[:18], c["cue_count"],
            ",".join(c["flags"]) or "-", c["excerpt"][:46]))


if __name__ == "__main__":
    main()
