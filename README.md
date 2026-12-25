# 讀史方輿紀要 GIS（明代天下輿図）

清・顧祖禹撰『讀史方輿紀要』（Wikisource 原文）と照合して構築した、明代十五部（北直・南直・山東・山西・河南・陝西・四川・湖廣・江西・浙江・福建・廣東・廣西・雲南・貴州）の府州・屬州・屬縣・衛所・羈縻、四至八到、京師里程を表示する歴史地理 GIS です。

- 公開サイト: https://aki-asahi.com/hobby/史書/読史方輿紀要/
- 史書ポータル: `../史書.html`

## 主な機能

- 十五部・213府州鎮衛・217屬州・1,171屬縣・59衛所・127羈縻土司の表示（選択部のハイライト、検索、パン・ズーム）
- 原文四至ベクトル（方位線・里程）、要考証治所ハイライト、屬県ポイント（拡大時）
- 背景レイヤー：地形陰影、現代省界（参考）、明代水系・山川ラベル（1600年基準）、**明代両京十三省 概略境界（オープンライセンス・初期表示ON）**
- 「出典・検証」モーダル（収録データの注記・検証サマリー・出典レイヤー）
- ローカル GeoJSON による境界レイヤーの上書き（ブラウザ内のみ、「既定に戻す」で同梱レイヤーへ復帰）

## データとライセンス

| データ | 出典・ライセンス |
| --- | --- |
| 明代両京十三省 概略境界（`js/chgis_ming_layer.js`） | Wikimedia Commons [China Ming-Dynastie zh-Hant.svg](https://commons.wikimedia.org/wiki/File:China_Ming-Dynastie_zh-Hant.svg)（Furfur 作、**CC BY-SA 4.0**）。Jason22 [Ming Dynasty Administrative division.jpg](https://commons.wikimedia.org/wiki/File:Ming_Dynasty_Administrative_division.jpg)（CC BY 2.5）に基づく原図から、両京十三省15面の抽出・30制御点の薄板スプラインによる緯経度へのジオリファレンス・0.025°簡略化を行って作成した派生データです。本派生データも **CC BY-SA 4.0** で提供されます。 |
| 原図 SVG（`data/China_Ming-Dynastie_zh-Hant.svg`） | 上記 Wikimedia Commons ファイル（CC BY-SA 4.0）。`scripts/build_ming_boundary_layer.py` で再生成可能。 |
| 『讀史方輿紀要』原文・収録データ | Wikisource [讀史方輿紀要](https://zh.wikisource.org/wiki/讀史方輿紀要) を底本に自動解析・照合（パブリックドメイン）。 |
| 地形陰影（`assets/terrain_relief.webp`） | 現代標高陰影・概略背景。 |
| 現代省界（`js/china_geo_data.js`） | 現代省級行政区画輪郭（参考用）。 |
| 明代水系・山川ラベル | Natural Earth 水系基盤＋歴史流路補正（基準年1600年：黃河奪淮故道適用）。ラベルは『讀史方輿紀要』準拠・繁體字統一。 |

> 両京十三省レイヤーは原図の年代表示（1407–1428年頃）に基づく**概略境界**であり、1600年時点の厳密な境界を示すものではありません。交州・奴兒干都司・遼陽都司・哈密・烏斯藏都司・朵甘都司は含みません。

## 構成

```
index.html                 エントリ（ヘッダー・地図・サイドバー・モーダル）
css/style.css              スタイル
js/app.js                  GIS コントローラ（投影・描画・検索・レイヤー制御）
js/readshi_data.js         収録データ本体（ReadshiData）
js/china_geo_data.js       現代省界・明代水系・山川ラベル
js/chgis_ming_layer.js     明代両京十三省 概略境界（CC BY-SA 4.0）
js/county_points_data.js   屬県ポイント
assets/                    favicon・地形陰影
data/                      原典取得データ・収録データ・原図 SVG 等
scripts/                   取得・構築・検証・生成・アップロード用スクリプト
```

### 主なスクリプト

- `scripts/fetch_wikisource.py` — Wikisource 原文取得
- `scripts/build_dataset.py` / `scripts/validate_dataset.py` — データセット構築・検証
- `scripts/build_county_layer.py` / `scripts/validate_counties.py` — 屬県レイヤー構築・検証
- `scripts/build_ming_boundary_layer.py` — Wikimedia Commons の SVG から `js/chgis_ming_layer.js` を生成
- `scripts/import_chgis.py` — 手元の CHGIS v6 等をローカル上書き用 GeoJSON（`data/chgis_ming_<year>.geojson`）へ変換（再配布不可のため公開版には同梱しない）
- `scripts/upload_ftp.py` — 公開用ファイルを FTPS/FTP でアップロード（認証情報は環境変数 `FTP_USER`, `FTP_PASS`, `FTP_PORT`, `FTP_HOST`）

## 開発・公開手順

```powershell
# 境界レイヤーの再生成（任意）
python -X utf8 scripts/build_ming_boundary_layer.py

# 公開アップロード（環境変数の認証情報を使用）
python -X utf8 scripts/upload_ftp.py
```

ローカルで確認する場合は `index.html` をブラウザで開くか、簡易 HTTP サーバー（例：`python -m http.server`）を起動してください。

## 注意事項

- 本 GIS は原文の巻構成・屬州屬縣・四至里程を自動解析および照合したものであり、底本の缺字・誤記や未確認項目（四至欠損・座標未確認）は補完せず保持しています。
- 府州の治所座標および境界ポリゴンは現代比定・四至に基づく概略表示です。学術的引用時は必ず原典および校勘本をご確認ください。
