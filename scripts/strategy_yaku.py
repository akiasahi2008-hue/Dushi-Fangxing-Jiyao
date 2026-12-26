# -*- coding: utf-8 -*-
"""形勢論 現代語訳（参考）の統合モジュール。

- 省別のパーツ（scripts/yaku/*.py）を読み込んで 1 つの辞書にまとめる。
- scripts/strategy_gist.py の XINGSHI_YAKU（西安府）も取り込む。
- build_strategy_data.py から `from strategy_yaku import XINGSHI_YAKU` で利用する。
"""
from strategy_gist import XINGSHI_YAKU as _BASE_YAKU

from yaku.g1_beizhi_shandong import YAKU as _G1
from yaku.g2_nanzhi import YAKU as _G2
from yaku.g3_henan import YAKU as _G3
from yaku.g4_shanxi_zhejiang import YAKU as _G4
from yaku.g5_shaanxi import YAKU as _G5
from yaku.g6_sichuan_fujian import YAKU as _G6
from yaku.g7_huguang import YAKU as _G7
from yaku.g8_jiangxi_guangdong_guangxi import YAKU as _G8
from yaku.g9_yunnan_guizhou import YAKU as _G9

_PARTS = (
    ("g1_beizhi_shandong", _G1),
    ("g2_nanzhi", _G2),
    ("g3_henan", _G3),
    ("g4_shanxi_zhejiang", _G4),
    ("g5_shaanxi", _G5),
    ("g6_sichuan_fujian", _G6),
    ("g7_huguang", _G7),
    ("g8_jiangxi_guangdong_guangxi", _G8),
    ("g9_yunnan_guizhou", _G9),
)

# パーツ間の重複チェック用（build_strategy_data.py の検証で使う）
YAKU_SOURCES = {}
XINGSHI_YAKU = {}
for _name, _part in _PARTS:
    for _k, _v in _part.items():
        if _k in XINGSHI_YAKU:
            raise ValueError("duplicate yaku key across parts: %s (%s)" % (_k, _name))
        XINGSHI_YAKU[_k] = _v
        YAKU_SOURCES[_k] = _name
for _k, _v in _BASE_YAKU.items():
    XINGSHI_YAKU[_k] = _v
    YAKU_SOURCES[_k] = "strategy_gist.py"
