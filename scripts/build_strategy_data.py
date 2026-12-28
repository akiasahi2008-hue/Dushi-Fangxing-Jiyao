# -*- coding: utf-8 -*-
"""
build_strategy_data.py
======================
『讀史方輿紀要』GIS 用の「形勢・戦史」データ（js/strategy_data.js）を生成する。

1. 形勢論（顧祖禹の戦略評）:
   data/wikisource_raw.json の各巻原文から、readshi_dataset.json の全府州・鎮衛に
   対応する冒頭の「形勢論」段落を OpenCC(s2t) 正規化＋Wikitext マークアップ除去で抽出。
   原文に忠実（要約・補完はしない）。日本語要約（gist）は全抽出府州に
   strategy_gist.py で人手付与（原文の語句に基づく参考要約）。
2. 古戦場・関隘（sites）／戦役進軍ルート（campaigns）／時代区分（eras）:
   上記の原文抽出とは別に、strategy_curation.py に人手でキュレーションしたデータ。
   座標は現代比定地（概略）であり、原文や行政境界を証明するものではない。

出力: js/strategy_data.js  (window.StrategyData = {...};)
"""
import json
import os
import re
import io
import sys
from opencc import OpenCC

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
ROOT = os.path.dirname(SCRIPT_DIR)
RAW_PATH = os.path.join(ROOT, "data", "wikisource_raw.json")
DS_PATH = os.path.join(ROOT, "data", "readshi_dataset.json")
OUT_PATH = os.path.join(ROOT, "js", "strategy_data.js")
REPORT_PATH = os.path.join(os.environ.get("TEMP", "."), "strategy_extract_report.txt")

CC = OpenCC("s2t")
VARIANT = str.maketrans("鎭衞眞峯敎牀淸溫鄕兗爲說裏臺", "鎮衛真峰教床清温鄉兖為説里台")


def norm(s):
    return CC.convert(s or "").translate(VARIANT)


# ---------------------------------------------------------------------------
# 1. 形勢論抽出
# ---------------------------------------------------------------------------
SUFFIXES = [
    "衛軍民指揮使司", "軍民指揮使司", "都指揮使司", "行都指揮使司", "軍民府", "軍民衛",
    "指揮使司", "宣慰使司", "宣撫司", "安撫司", "長官司", "府", "州", "衛", "鎮", "司",
]
SUFFIX_VARIANTS = [
    "", "府", "州", "衛", "鎮", "軍民府", "軍民衛", "衛軍民指揮使司", "衛指揮使司",
    "衛指揮使", "軍民指揮使司", "指揮使司", "都指揮使司", "宣撫司", "安撫司", "長官司",
]


def name_candidates(name):
    n = norm(name)
    out = [n]
    for suf in SUFFIXES:
        if n.endswith(suf) and len(n) > len(suf):
            core = n[: -len(suf)]
            for s2 in SUFFIX_VARIANTS:
                c = core + s2
                if c and c not in out:
                    out.append(c)
            break
    return out


def match_heading(vol_text, cands):
    for c in cands:
        m = re.search(r"^=+\s*" + re.escape(c) + r"\s*=+\s*$", vol_text, re.M)
        if m:
            return m.start()
    return None


def find_start(vol_text, name):
    cands = name_candidates(name)
    pos = 0
    for ln in vol_text.split("\n"):
        lead_m = re.match(r"[^\u4e00-\u9fff]+", ln)
        lead = lead_m.end() if lead_m else 0
        stripped = ln[lead:]
        for c in cands:
            if stripped.startswith(c):
                rest = stripped[len(c):]
                if (rest[:1] in "，,、。．：: \t　" or rest == "") and (
                    "至" in ln[:320] or "annotate" in ln[:180] or "經" in ln[:100]
                ):
                    return pos + lead
                # 「鳳陽府東至淮安府…」のように府名の直後に方位が続く簡体字巻の四至行
                if rest[:1] in "東南西北至" and "至" in ln[:320] and len(c) >= 2:
                    return pos + lead
        pos += len(ln) + 1
    # 見出しフォールバック（例: 廬州府は四至段落に府名を冠さない）
    h = match_heading(vol_text, cands)
    return h


def remove_templates(s, keep_annotate=True):
    """ネストした {{...}} を深さで処理。annotate は（…）として残す/除去を選択。"""
    out = []
    i = 0
    n = len(s)
    while i < n:
        if s.startswith("{{", i):
            depth = 0
            j = i
            while j < n - 1:
                if s.startswith("{{", j):
                    depth += 1
                    j += 2
                elif s.startswith("}}", j):
                    depth -= 1
                    j += 2
                    if depth == 0:
                        break
                else:
                    j += 1
            inner = s[i + 2: j - 2]
            parts = inner.split("|")
            tname = parts[0].strip()
            rest = "|".join(parts[1:])
            if tname == "annotate":
                if keep_annotate:
                    inner_clean = remove_templates(rest, keep_annotate)
                    # 注記内の先頭「志雲：」等は残す
                    out.append("（" + inner_clean.strip() + "）")
            elif tname in ("YL", "YL2", "年"):
                out.append(remove_templates(rest, keep_annotate).strip())
            elif tname in ("PUA", "pua"):
                pass
            elif tname in ("ruby", "Ruby"):
                out.append(remove_templates(parts[1] if len(parts) > 1 else "", keep_annotate))
            else:
                # 未知テンプレートは内部テキストが残る場合のみ採用（リンク等）
                if len(parts) >= 2:
                    cand = rest.split("|")[-1]
                    if re.search(r"[\u4e00-\u9fff]", cand) and not re.search(r"[a-zA-Z_]{3,}", cand):
                        out.append(remove_templates(cand, keep_annotate))
            i = j
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def clean_wiki(s, keep_annotate=True):
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"<ref[^>]*/>", "", s)
    s = s.replace("<onlyinclude>", "").replace("</onlyinclude>", "").replace("__NOCC__", "")
    s = s.replace("<small>", "").replace("</small>", "").replace("<big>", "").replace("</big>", "")
    s = s.replace("<br/>", "").replace("<br />", "").replace("<br>", "")
    s = remove_templates(s, keep_annotate)
    s = re.sub(r"-\{(?:[^|}]*\|)?([^}]*)\}-", r"\1", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"'''?", "", s)
    s = re.sub(r"^[:：\s　]+", "", s)
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"（\s*）", "", s)
    return s.strip()


KEY_RE = re.compile(
    r"形勝|形勢|要害|要衝|衝要|咽喉|襟|控|據|險|重地|都會|必爭|根本|肩背|腰膂|門戶|藩屏|屏蔽|樞機|關鍵|雄|鎖鑰|藩籬|奧區|天府|上遊|上游|吭|扼|阻|固|雄鎮|重鎮|要地|四塞|藩翰|保障|上閫|藩垣|襟帶"
)

BAD_START = re.compile(
    r"^(今府城|今州城|今府|今州|今縣|今衛|今司|府城|州城|縣城|衛城|城|○|◎|《禹貢》|古百越|古南粵|古西南|古閩越|周閩越|古夜郎)"
)


def looks_like_xingshi(p):
    if not p or len(p) < 10:
        return False
    if p.startswith("==") or p.startswith("《") or BAD_START.match(p):
        return False
    # 四至段落
    if "至" in p[:20] and p.count("里") >= 2:
        return False
    # 属県・属州などの列挙段落
    if re.match(r"^[^\s，。]{1,8}(縣|州|衛|所)，", p[:12]) and ("附郭" in p[:40] or "編戶" in p):
        return False
    if re.match(r"^[^\s，。]{1,10}(縣|州|衛|所|司|長官司|宣撫司|安撫司)[，\s]", p[:14]) and len(p) < 80:
        return False
    return True


def pick_xingshi(paras):
    """paras: 見出し段落を除いた clean 済み段落リスト。既定は3番目(index 2)。"""
    if len(paras) < 2:
        return None, None
    # 既定: index 2（四至→沿革→形勢論の並び）。形勢論特有の語がなくても
    # 「府/州/司/衛/鎮/所」で始まる評論段落なら採用する。
    if len(paras) > 2 and looks_like_xingshi(paras[2]) and (
        KEY_RE.search(paras[2]) or re.match(r"^[府州司衛鎮所]", paras[2][:1])
    ):
        return 2, paras[2]
    # フォールバック: 1〜7番目を採点
    best = None
    for i in range(1, min(8, len(paras))):
        p = paras[i]
        if not looks_like_xingshi(p):
            continue
        kw = len(KEY_RE.findall(p[:900]))
        score = min(kw, 8) * 2
        if re.match(r"^[府州司衛鎮所]", p[:1]):
            score += 2
        if re.search(r"(春秋|戰國|秦|漢|晉|隋|唐|宋|元|明)(時|初|末|之際|世)", p[:60]):
            score += 1
        if p.startswith("《"):
            score -= 10
        if "附郭" in p[:40]:
            score -= 8
        if score >= 3 and (best is None or score > best[0] or (score == best[0] and i < best[1])):
            best = (score, i, p)
    if best:
        return best[1], best[2]
    return None, None


def split_paragraphs(block):
    raw_paras = [p.strip() for p in re.split(r"\n\s*\n", block) if p.strip()]
    paras = []
    for p in raw_paras:
        # 完全な見出し段落は除去
        if re.match(r"^=+\s*[^=]+\s*=+\s*$", p):
            continue
        c = clean_wiki(p, keep_annotate=True)
        if c:
            paras.append(c)
    return paras


def opening_of(text, limit=110):
    sents = re.split(r"(?<=[。！？])", text)
    out = ""
    for sn in sents:
        if not sn:
            continue
        if out and len(out) + len(sn) > limit:
            break
        out += sn
        if len(out) >= 48:
            break
    return out


def extract_xingshi(raw, ds):
    vols = {int(k): norm(v.get("wikitext", "")) for k, v in raw["volumes"].items()}
    # トップレベル府州に加え、屬州項目へ詳細を保持した單位（例：順寧府の屬州・雲州）も原文から抽出する
    entries = []
    for pv in ds["provinces"]:
        for st in pv["states"]:
            entries.append((pv["name"] + "|" + st["name"], st["name"], st.get("vol")))
        for st in pv["states"]:
            for z in (st.get("sub_prefectures") or []):
                d = z.get("detail")
                if d and d.get("vol") is not None:
                    entries.append((pv["name"] + "|" + z["name"], z["name"], d.get("vol")))
    starts = {}
    missing = []
    for key, nm, vol in entries:
        if vol is None:
            missing.append((key, "volなし（羈縻土司・附録相当）"))
            continue
        s = find_start(vols[vol], nm)
        if s is None:
            missing.append((key, "本文開始位置 未検出 (vol %s)" % vol))
            continue
        starts[key] = (vol, s)
    byvol = {}
    for key, (vol, s) in starts.items():
        byvol.setdefault(vol, []).append((s, key))
    blocks = {}
    for vol, items in byvol.items():
        items.sort()
        t = vols[vol]
        for i, (s, key) in enumerate(items):
            e = items[i + 1][0] if i + 1 < len(items) else len(t)
            blocks[key] = (vol, t[s:e])

    result = {}
    report = []
    for key, nm, vol in entries:
        if key not in blocks:
            continue
        vol, block = blocks[key]
        paras = split_paragraphs(block)
        # 「五開衛，（在府治北。洪武十八年建，隸湖廣都司。）」のような
        # 他府州配下の衛所記事だけのブロックは独立した形勢論を持たない
        if paras and re.match(r"^[^，。]{1,12}，[（(]?在[^）)]{0,30}治", paras[0]):
            report.append("NOTE\tsubordinate\t%s\tvol%s\t%s" % (key, vol, paras[0][:60]))
            continue
        idx, text = pick_xingshi(paras)
        if not text:
            report.append("NONE\t%s\tvol%s\tparas=%d\t%s" % (
                key, vol, len(paras), " / ".join(p[:36] for p in paras[:4])))
            continue
        # annotate を除いた簡潔版は元ブロックからは別途作れないため、段落単位で再抽出する
        result[key] = {
            "vol": vol,
            "idx": idx,
            "text": text,
            "opening": opening_of(text),
            "keywords": sorted(set(KEY_RE.findall(text)), key=lambda k: (-text.count(k), k))[:6],
            "len": len(text),
        }
        report.append("OK\t%s\tvol%s\tidx%s\tlen=%d" % (key, vol, idx, len(text)))
    return result, report, missing, blocks


def extract_xingshi_with_brief(raw, ds):
    """annotate 注記を除いた簡潔版 (brief) も併せて返す。"""
    res, report, missing, blocks = extract_xingshi(raw, ds)
    # 再度 blocks から annotate なし版を作る
    for key, rec in res.items():
        if key not in blocks:
            continue
        vol, block = blocks[key]
        raw_paras = [p.strip() for p in re.split(r"\n\s*\n", block) if p.strip()]
        clean_paras = []
        for p in raw_paras:
            if re.match(r"^=+\s*[^=]+\s*=+\s*$", p):
                continue
            c = clean_wiki(p, keep_annotate=True)
            if c:
                clean_paras.append((p, c))
        if rec["idx"] < len(clean_paras):
            brief = clean_wiki(clean_paras[rec["idx"]][0], keep_annotate=False)
            rec["brief"] = brief if brief else rec["text"]
    return res, report, missing


# ---------------------------------------------------------------------------
# 2. キュレーション・データ（時代・古戦場・関隘・戦役ルート）
# ---------------------------------------------------------------------------
from strategy_gist import XINGSHI_GIST  # noqa: E402
from strategy_yaku import XINGSHI_YAKU  # noqa: E402
from strategy_curation import ERAS, SITES, CAMPAIGNS  # noqa: E402


def build():
    raw = json.load(io.open(RAW_PATH, encoding="utf-8"))
    ds = json.load(io.open(DS_PATH, encoding="utf-8"))
    xingshi, report, missing = extract_xingshi_with_brief(raw, ds)

    # 日本語要約を付与
    for key, gist in XINGSHI_GIST.items():
        if key in xingshi:
            xingshi[key]["gist"] = gist
    # 現代語訳（参考）を付与（全抽出府州）
    for key, yaku in XINGSHI_YAKU.items():
        if key in xingshi:
            xingshi[key]["yaku"] = yaku

    # 府州キーの妥当性検証（屬州詳細として保持した單位キーも含む）
    valid_keys = set()
    top_level_keys = set()
    for pv in ds["provinces"]:
        for st in pv["states"]:
            valid_keys.add(pv["name"] + "|" + st["name"])
            top_level_keys.add(pv["name"] + "|" + st["name"])
            for z in (st.get("sub_prefectures") or []):
                if z.get("detail"):
                    valid_keys.add(pv["name"] + "|" + z["name"])
    bad = []
    for k in XINGSHI_GIST:
        if k not in xingshi:
            bad.append("gist key not extracted -> %s" % k)
    for k in XINGSHI_YAKU:
        if k not in xingshi:
            bad.append("yaku key not extracted -> %s" % k)
    era_ids = [x["id"] for x in ERAS]
    camp_ids = [c["id"] for c in CAMPAIGNS]
    site_ids = [s["id"] for s in SITES]
    ID_RE = re.compile(r"^[a-z0-9_]+$")
    # 子時代 id -> 親時代 id
    sub_era_parent = {}
    for e in ERAS:
        if not ID_RE.match(e.get("id", "")):
            bad.append("era bad id: %s" % e.get("id"))
        for se in e.get("subEras", []):
            sid = se.get("id", "")
            if not ID_RE.match(sid):
                bad.append("subEra bad id: %s" % sid)
            if sid in sub_era_parent:
                bad.append("duplicate subEra id: %s" % sid)
            sub_era_parent[sid] = e["id"]
    if len(set(era_ids)) != len(era_ids):
        bad.append("duplicate era id")
    if len(set(camp_ids)) != len(camp_ids):
        bad.append("duplicate campaign id")
    if len(set(site_ids)) != len(site_ids):
        bad.append("duplicate site id")
    for i in era_ids + camp_ids + site_ids:
        if not ID_RE.match(i):
            bad.append("bad id format: %s" % i)

    # 府州キー -> 収録巻（source.state と source.vol の整合検証用）
    key_vols = {}
    for pv in ds["provinces"]:
        for st in pv["states"]:
            key_vols[pv["name"] + "|" + st["name"]] = set(st.get("vols") or [])
            for z in (st.get("sub_prefectures") or []):
                d = z.get("detail")
                if d:
                    key_vols[pv["name"] + "|" + z["name"]] = set(d.get("vols") or ([d["vol"]] if d.get("vol") else []))
    vol_text_cache = {}

    def norm_vol_text(vol):
        if vol not in vol_text_cache:
            vol_text_cache[vol] = norm(clean_wiki(raw["volumes"][str(vol)]["wikitext"], keep_annotate=True))
        return vol_text_cache[vol]

    def check_bounds(label, lng, lat):
        if not (97.0 <= lng <= 130.0 and 18.0 <= lat <= 46.0):
            bad.append("%s out of bounds (%.2f, %.2f)" % (label, lng, lat))

    VALID_KINDS = ("battlefield", "pass", "fort", "crossing")
    VALID_CONF = ("高", "中", "低")
    VALID_BASIS = ("原文記述", "地形推定", "原文記述・地形推定")
    camp_by_id = {c["id"]: c for c in CAMPAIGNS}
    site_by_id = {s["id"]: s for s in SITES}

    for s in SITES:
        sid = s["id"]
        if s.get("state") and s["state"] not in valid_keys:
            bad.append("site %s state -> %s" % (sid, s["state"]))
        if s.get("kind") not in VALID_KINDS:
            bad.append("site %s bad kind %s" % (sid, s.get("kind")))
        if not s.get("eras"):
            bad.append("site %s has no eras" % sid)
        for e in s.get("eras", []):
            if e not in era_ids:
                bad.append("site %s era %s" % (sid, e))
        se = s.get("subEra")
        if se not in sub_era_parent:
            bad.append("site %s subEra %s" % (sid, se))
        elif sub_era_parent[se] not in s.get("eras", []):
            bad.append("site %s subEra %s parent %s not in eras" % (sid, se, sub_era_parent[se]))
        for cid in s.get("campaigns", []):
            if cid not in camp_ids:
                bad.append("site %s campaign %s" % (sid, cid))
            elif sid not in (camp_by_id[cid].get("battle_ids") or []):
                bad.append("site %s lists campaign %s but campaign.battle_ids lacks it" % (sid, cid))
        if not isinstance(s.get("year"), int):
            bad.append("site %s year not int: %s" % (sid, s.get("year")))
        for k in ("sides", "outcome"):
            if not isinstance(s.get(k), str) or not s.get(k).strip():
                bad.append("site %s missing %s" % (sid, k))
        if s.get("confidence") not in VALID_CONF:
            bad.append("site %s confidence %s" % (sid, s.get("confidence")))
        if not isinstance(s.get("local"), bool):
            bad.append("site %s local not bool" % sid)
        if not isinstance(s.get("priority"), int) or s.get("priority", -1) < 0:
            bad.append("site %s priority invalid: %s" % (sid, s.get("priority")))
        src = s.get("source")
        if not isinstance(src, dict):
            bad.append("site %s missing source" % sid)
        else:
            svol, sstate, sexc = src.get("vol"), src.get("state"), src.get("excerpt")
            if not isinstance(svol, int) or str(svol) not in raw.get("volumes", {}):
                bad.append("site %s source.vol invalid: %s" % (sid, svol))
            else:
                if sstate not in valid_keys:
                    bad.append("site %s source.state -> %s" % (sid, sstate))
                elif svol not in key_vols.get(sstate, set()):
                    bad.append("site %s source.vol %s not in vols of %s %s" % (sid, svol, sstate, sorted(key_vols.get(sstate, set()))))
                if not isinstance(sexc, str) or not sexc.strip():
                    bad.append("site %s source.excerpt empty" % sid)
                elif norm(sexc) not in norm_vol_text(svol):
                    bad.append("site %s source.excerpt not found in vol %s: %s" % (sid, svol, sexc[:30]))
        check_bounds("site %s" % sid, s.get("lng", 0), s.get("lat", 0))

    for c in CAMPAIGNS:
        cid = c["id"]
        if c["era"] not in era_ids:
            bad.append("campaign %s era %s" % (cid, c["era"]))
        cse = c.get("subEra")
        if cse not in sub_era_parent:
            bad.append("campaign %s subEra %s" % (cid, cse))
        elif sub_era_parent[cse] != c["era"]:
            bad.append("campaign %s subEra %s parent %s != era %s" % (cid, cse, sub_era_parent[cse], c["era"]))
        if not isinstance(c.get("startYear"), int) or not isinstance(c.get("endYear"), int):
            bad.append("campaign %s startYear/endYear not int" % cid)
        elif c["startYear"] > c["endYear"]:
            bad.append("campaign %s startYear > endYear" % cid)
        if c.get("routeBasis") not in VALID_BASIS:
            bad.append("campaign %s routeBasis %s" % (cid, c.get("routeBasis")))
        if not isinstance(c.get("routeNote"), str) or not c.get("routeNote").strip():
            bad.append("campaign %s missing routeNote" % cid)
        bids = c.get("battle_ids")
        if not isinstance(bids, list) or not bids:
            bad.append("campaign %s battle_ids empty" % cid)
            bids = []
        if len(set(bids)) != len(bids):
            bad.append("campaign %s duplicate battle_ids" % cid)
        for bid in bids:
            if bid not in site_by_id:
                bad.append("campaign %s battle_id %s not found" % (cid, bid))
            elif cid not in (site_by_id[bid].get("campaigns") or []):
                bad.append("campaign %s battle_ids includes %s but site.campaigns lacks it" % (cid, bid))
            else:
                bs = site_by_id[bid]
                if sub_era_parent.get(bs.get("subEra")) != c["era"] or bs.get("subEra") != cse:
                    bad.append("campaign %s battle_id %s era/subEra mismatch (site %s/%s vs campaign %s/%s)" % (
                        cid, bid, bs.get("subEra"), sub_era_parent.get(bs.get("subEra")), cse, c["era"]))
        phases = c.get("phases")
        used_by_phases = set()
        if not isinstance(phases, list) or not phases:
            bad.append("campaign %s phases empty" % cid)
        else:
            for ph in phases:
                if not isinstance(ph.get("name"), str) or not ph.get("name").strip():
                    bad.append("campaign %s phase missing name" % cid)
                if not isinstance(ph.get("year"), int):
                    bad.append("campaign %s phase %s year not int" % (cid, ph.get("name")))
                pb = ph.get("battle_ids")
                if not isinstance(pb, list) or not pb:
                    bad.append("campaign %s phase %s battle_ids empty" % (cid, ph.get("name")))
                    continue
                for bid in pb:
                    if bid not in bids:
                        bad.append("campaign %s phase %s battle_id %s not in campaign.battle_ids" % (cid, ph.get("name"), bid))
                    else:
                        used_by_phases.add(bid)
                if not isinstance(ph.get("note"), str) or not ph.get("note").strip():
                    bad.append("campaign %s phase %s missing note" % (cid, ph.get("name")))
        missing_phase = [b for b in bids if b not in used_by_phases]
        if missing_phase:
            bad.append("campaign %s battle_ids not listed in any phase: %s" % (cid, ", ".join(missing_phase)))
        for k in c.get("states", []):
            if k not in valid_keys:
                bad.append("campaign %s -> %s" % (cid, k))
        if not c.get("steps"):
            bad.append("campaign %s has no steps" % cid)
        for st in c.get("steps", []):
            if len(st.get("coords", [])) < 2:
                bad.append("campaign %s step %s coords<2" % (cid, st.get("label")))
            if st.get("mode") not in ("attack", "defend", "flank", "retreat"):
                bad.append("campaign %s step %s bad mode %s" % (cid, st.get("label"), st.get("mode")))
            for pt in st.get("coords", []):
                check_bounds("campaign %s step %s point" % (cid, st.get("label")), pt[0], pt[1])
    # 局地戦（local=true）は必ずしも戦役に属さないが、戦役に属する史跡は campaigns と battle_ids が双方向で一致すること
    # （上記ループで両方向を検査済み）
    if bad:
        raise SystemExit("INVALID REFERENCES:\n" + "\n".join(bad))

    data = {
        "meta": {
            "title": "讀史方輿紀要 形勢・戦史レイヤー",
            "generated_by": "scripts/build_strategy_data.py",
            "xingshi_extracted": len(xingshi),
            "xingshi_top_level_count": sum(1 for k in xingshi if k in top_level_keys),
            "xingshi_subordinate_count": sum(1 for k in xingshi if k not in top_level_keys),
            "xingshi_with_gist": sum(1 for v in xingshi.values() if v.get("gist")),
            "xingshi_with_yaku": sum(1 for v in xingshi.values() if v.get("yaku")),
            "sites_count": len(SITES),
            "campaigns_count": len(CAMPAIGNS),
            "note": (
                "形勢論は Wikisource『讀史方輿紀要』原文から各府州の該当段落を自動抽出したもの"
                "（OpenCC s2t による字体正規化・Wikitext 除去済み、要約・補完なし。"
                "日本語要約 gist と現代語訳 yaku は全抽出府州に人手で付与した参考要約・参考訳であり、原典の代替ではない）。"
                "古戦場・関隘・城塞・渡河点および局地戦（local=true）の史跡、戦役ルート（steps）・段階（phases）・"
                "紐づく局地戦（battle_ids）、時代区分・子時代区分（subEras）は scripts/strategy_curation.py に人手キュレーションした参考データである。"
                "座標は明代の府州・関隘を基準にした現代の概略比定地であり、背景地図の比定座標・概略区画も明代基準であって、"
                "各時代の国境線・勢力範囲を示すものではない。時代別レイヤーは戦史・要衝の抽出表示であり、当時の領域界ではない。"
                "原文抜粋（source.excerpt）は Wikisource 原文（正規化済み）との部分一致をビルド時に検証している。"
                "ルートは原文記述と地形からの推定を含み（routeBasis / routeNote）、原文の記述・学術的比定を保証するものではない。"
            ),
        },
        "eras": ERAS,
        "xingshi": xingshi,
        "sites": SITES,
        "campaigns": CAMPAIGNS,
    }

    js = "/* 自動生成: scripts/build_strategy_data.py — 手編集しないでください */\n"
    js += "window.StrategyData = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"
    with io.open(OUT_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(js)

    with io.open(REPORT_PATH, "w", encoding="utf-8") as f:
        f.write("抽出成功: %d / 全%d\n" % (len(xingshi), len(valid_keys)))
        f.write("失敗・対象外: %d\n" % len(missing))
        for key, why in missing:
            f.write("  MISSING %s : %s\n" % (key, why))
        f.write("\n".join(r for r in report if r.startswith("NONE")) + "\n")
        f.write("\n--- 抽出結果一覧 ---\n")
        f.write("\n".join(report) + "\n")
    print("xingshi extracted:", len(xingshi), "sites:", len(SITES), "campaigns:", len(CAMPAIGNS))


if __name__ == "__main__":
    build()
