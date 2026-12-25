# 讀史方輿紀要 GIS（明代天下輿図）

清・顧祖禹撰『讀史方輿紀要』（Wikisource 原文）と照合して構築した、明代十五部（北直・南直・山東・山西・河南・陝西・四川・湖廣・江西・浙江・福建・廣東・廣西・雲南・貴州）の府州・屬州・屬縣・衛所・羈縻、四至八到、京師里程を表示する歴史地理 GIS です。

- 公開サイト: https://aki-asahi.com/hobby/史書/読史方輿紀要/
- 史書ポータル: `../史書.html`

## 主な機能

- 十五部・213府州鎮衛・217屬州・1,171屬縣・59衛所・127羈縻土司の表示（選択部のハイライト、検索、パン・ズーム）
- 原文四至ベクトル（方位線・里程）、要考証治所ハイライト、屬県ポイント（拡大時）
- **形勢・戦史タブ**（府州詳細）：顧祖禹の形勢論（Wikisource 原文から自動抽出した該当段落、要語・冒頭・原文全文・注記除去版）と日本語要約（参考）、および主要な古戦場・歴史的事件のタイムライン（地理的要因・勝敗の分かれ目）。従来の「考証（四至・管轄・原文）」タブはそのまま利用可能
- **形勢・戦史レイヤー**（出典レイヤー内、初期表示OFF）：古戦場・関隘・城塞・渡河点の史跡37件を専用アイコンで表示（剣・砦・関・波）、時代6区分（春秋戦国／楚漢／三国／南北朝／唐・五代／宋金・元明）のフィルターで該当府州と戦役ルートをハイライト
- **戦役ルート・戦略ベクトル**：戦役14件（長平・馬陵・井陘・垓下・官渡・赤壁・淝水・玉壁・安史の乱・岳飛の北伐・襄陽・鄱陽湖・崖山・土木）の進軍・防衛ルートを矢印付きで描画し、描画アニメーションと流線で進行方向を表示。史跡カードから該当府州の形勢・戦史タブへ移動可能。戦役を選ぶと右パネルに「年・背景・地理的要因・勝敗の分かれ目」の簡易解説カードが自動で切り替わって表示される。動きを抑える設定（prefers-reduced-motion）では静的表示
- **戦史クイックバッジ**：左上ステータスバーの「⚔ 戦役 14件」をクリックすると形勢・戦史レイヤーがONになり、出典レイヤーパネルの時代別フィルター・戦役選択ブロックが開く（初期状態OFFの機能への入口）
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
| 形勢論（`js/strategy_data.js` の `xingshi`） | 『讀史方輿紀要』Wikisource 原文（パブリックドメイン）から府州ごとの形勢論段落を自動抽出（204府州、OpenCC s2t 正規化）。原文は抽出・注記除去のみで要約・補完せず、日本語要約（参考）は編集部による人手キュレーション。 |
| 史跡・戦役（`js/strategy_data.js` の `sites` / `campaigns`） | 編集部が作成した参考データ（史跡37件・戦役14件・時代6区分）。史跡の緯経度は現代の概略比定地であり、原文の記載や学術的な比定を保証しません。 |

> 両京十三省レイヤーは原図の年代表示（1407–1428年頃）に基づく**概略境界**であり、1600年時点の厳密な境界を示すものではありません。交州・奴兒干都司・遼陽都司・哈密・烏斯藏都司・朵甘都司は含みません。
>
> 形勢・戦史レイヤーの史跡位置・進軍ルート・時代区分・日本語要約は閲覧の補助を目的とした参考表示です。歴史的事実や比定地の学術的根拠としては原典・校勘本・専門研究をご確認ください。

## 構成

```
index.html                 エントリ（ヘッダー・地図・サイドバー・モーダル）
css/style.css              スタイル
js/app.js                  GIS コントローラ（投影・描画・検索・レイヤー制御）
js/readshi_data.js         収録データ本体（ReadshiData）
js/china_geo_data.js       現代省界・明代水系・山川ラベル
js/chgis_ming_layer.js     明代両京十三省 概略境界（CC BY-SA 4.0）
js/county_points_data.js   屬県ポイント
js/strategy_data.js        形勢論（ Wikisource 原文抽出）・史跡・戦役・時代区分（生成物）
assets/                    favicon・地形陰影
data/                      原典取得データ・収録データ・原図 SVG 等
scripts/                   取得・構築・検証・生成・アップロード用スクリプト
```

### 主なスクリプト

- `scripts/fetch_wikisource.py` — Wikisource 原文取得
- `scripts/build_dataset.py` / `scripts/validate_dataset.py` — データセット構築・検証
- `scripts/build_county_layer.py` / `scripts/validate_counties.py` — 屬県レイヤー構築・検証
- `scripts/build_ming_boundary_layer.py` — Wikimedia Commons の SVG から `js/chgis_ming_layer.js` を生成
- `scripts/build_strategy_data.py` — 形勢論の原文抽出＋検証＋`js/strategy_data.js` 生成（`scripts/strategy_gist.py` の日本語要約、`scripts/strategy_curation.py` の史跡・戦役・時代区分を読み込み）
- `scripts/strategy_gist.py` / `scripts/strategy_curation.py` — 形勢論の日本語要約（参考）と史跡・戦役・時代区分のキュレーションデータ
- `scripts/import_chgis.py` — 手元の CHGIS v6 等をローカル上書き用 GeoJSON（`data/chgis_ming_<year>.geojson`）へ変換（再配布不可のため公開版には同梱しない）
- `scripts/upload_ftp.py` — 公開用ファイルを FTPS/FTP でアップロード（認証情報は環境変数 `FTP_USER`, `FTP_PASS`, `FTP_PORT`, `FTP_HOST`）

## 開発・公開手順

```powershell
# 境界レイヤーの再生成（任意）
python -X utf8 scripts/build_ming_boundary_layer.py

# 形勢・戦史データ（js/strategy_data.js）の再生成（任意）
python -X utf8 scripts/build_strategy_data.py

# 公開アップロード（環境変数の認証情報を使用）
python -X utf8 scripts/upload_ftp.py
```

ローカルで確認する場合は `index.html` をブラウザで開くか、簡易 HTTP サーバー（例：`python -m http.server`）を起動してください。

## 注意事項

- 本 GIS は原文の巻構成・屬州屬縣・四至里程を自動解析および照合したものであり、底本の缺字・誤記や未確認項目（四至欠損・座標未確認）は補完せず保持しています。
- 府州の治所座標および境界ポリゴンは現代比定・四至に基づく概略表示です。学術的引用時は必ず原典および校勘本をご確認ください。
