# 讀史方輿紀要 GIS（明代天下輿図）

清・顧祖禹撰『讀史方輿紀要』（Wikisource 原文）と照合して構築した、明代十五部（北直・南直・山東・山西・河南・陝西・四川・湖廣・江西・浙江・福建・廣東・廣西・雲南・貴州）の府州・屬州・屬縣・衛所・羈縻、四至八到、京師里程を表示する歴史地理 GIS です。

- 公開サイト: https://aki-asahi.com/hobby/史書/読史方輿紀要/
- 史書ポータル: `../史書.html`

## 主な機能

- 十五部・213府州鎮衛・217屬州・1,171屬縣・59衛所・127羈縻土司の表示（選択部のハイライト、検索、パン・ズーム）
- 原文四至ベクトル（方位線・里程）、要考証治所ハイライト、屬県ポイント（拡大時）
- **形勢・戦史タブ**（府州詳細）：顧祖禹の形勢論（Wikisource 原文から自動抽出した該当段落、要語・冒頭・原文全文・注記除去版）と日本語要約（参考）、および「この地の戦史年表」（時代・子区分順に全件表示。年・対戦勢力・結果・原典抜粋・位置確度・局地戦バッジ・戦役の段階を表示し、地点名クリックで地図上の史跡へ、戦役名クリックで進軍ルート再生へ移動）。全抽出府州には原文の展開を追った現代語訳（参考）を段落下に表示し、要約の下の「▸ 漢文原文を読む」ボタンで原文を開閉、あわせて Wikisource の当該巻原文への外部リンクを表示。従来の「考証（四至・管轄・原文）」タブはそのまま利用可能
- **形勢・戦史レイヤー**（出典レイヤー内、初期表示OFF）：戦史に関わる史跡69件（古戦場・関隘・城塞・渡河点。うち進軍ルートを持たない局地戦・史跡44件）を専用アイコンで表示（古戦場＝赤系・剣／関隘＝青系・門／城塞＝茶系・城壁／渡河点＝緑青系・波。凡例も種類別に表示）。表示優先順位は「すべて（時代未選択・戦役未選択）＝全史跡を薄く表示しルートなし」「時代選択＝その時代の史跡のみ生成し、該当府州をハイライト＋その時代の全戦役を細い破線で背景表示」「戦役選択＝選択戦役の関連史跡を強調し同時代の他史跡を薄く表示、選択戦役ルートのみ太い実線＋矢印＋番号＋アニメーション、同時代の他戦役は薄い背景、他時代はDOMを生成しない」。時代チップは6区分（春秋戦国／楚漢／三国／南北朝／唐・五代／宋金・元明）の単一選択で、各時代に計17の子区分（安史の乱・五代十国・靖難の役・土木堡の変など）を持つ。「すべて」の薄表示では全体表示付近でアイコンを縮小し主要史跡（`site.priority`）のみに間引き、拡大（2.6×以上）で全69件を表示（凡例に現在の表示件数を表示）。2026年12月の第1回追加として、鄴城・石頭城・鄧城・歷下城・枋頭城・石門鎮・石亭・新亭・戚城・古北口の10件、第2回追加として散關・沙苑・石城・武關・洞渦水・杏城・軹關・水洛城・白水關・甑山城の10件を原文検証のうえ追加。地図の検索は府州・屬州・屬縣・衛所・羈縻に加えて史跡も対象とし、史跡を選ぶと該当時代に切り替えて地点カードを開く
- **戦役ルート・戦略ベクトル**：戦役16件（長平・馬陵・井陘・垓下・官渡・赤壁・淝水・玉壁・安史の乱・高平・岳飛の北伐・襄陽・崖山・鄱陽湖・靖難の役・土木堡の変）を時代→子区分でグループ化したドロップダウンから選択し、進軍・防衛・迂回・退却ルートを矢印付きで描画（ルート色は戦闘性格：攻撃＝赤／防衛＝青／迂回＝黄／退却＝灰、時代色はチップ・光環・バッジ等の補助）。描画アニメーションと流線で進行方向を表示。戦役には時系列の `phases` と紐づく局地戦 `battle_ids` を持たせ、右パネルに段階年表（地点クリックで地図表示）・関連局地戦・ルート根拠（原文記述／地形推定）を表示。史跡カードには年・子区分・対戦勢力・結果・位置確度・原典抜粋（巻・府州キー）・所属戦役のルート根拠を表示。解除はカード下部の「× 戦役表示を解除」または地図上パネルヘッダの「× 解除」から行い、時代選択の概観へ復帰する。選択・再生ボタンによる明示操作時は動きを抑える設定（prefers-reduced-motion）でもアニメーションする
- **戦史クイックバッジ**：左上ステータスバーの「⚔ 戦役 16件」をクリックすると形勢・戦史レイヤーがONになり、出典レイヤーパネルの時代別フィルター・戦役選択ブロックが開く（初期状態OFFの機能への入口）
- **右パネルのクイック絞り込み**：全国ビュー・各部ビューの右パネル上部に「すべて／形勢論あり／⚔ 戦史あり」のタグを表示（全国では形勢論204府州・戦史41府州）。クリックで一覧を該当府州に絞り込み、再クリックまたは「すべて」で解除。各部へ移動して該当が無い場合は自動で解除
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
| 形勢論（`js/strategy_data.js` の `xingshi`） | 『讀史方輿紀要』Wikisource 原文（パブリックドメイン）から府州ごとの形勢論段落を自動抽出（204府州、OpenCC s2t 正規化）。原文は抽出・注記除去のみで要約・補完せず、日本語要約（参考）・現代語訳（参考）は編集部による人手キュレーション（全204府州）。 |
| 史跡・戦役（`js/strategy_data.js` の `sites` / `campaigns`） | 編集部が作成した参考データ（史跡69件・うち局地戦・史跡44件／戦役16件・時代6区分・子区分17）。各項目に年・対戦勢力・結果・位置確度・出典（巻・府州キー・原文抜粋）・ルート根拠（原文記述／地形推定）を付与。原文抜粋は Wikisource 原文（正規化済み）との部分一致をビルド時に検証しています。史跡の緯経度は現代の概略比定地であり、原文の記載や学術的な比定を保証しません。 |

> 両京十三省レイヤーは原図の年代表示（1407–1428年頃）に基づく**概略境界**であり、1600年時点の厳密な境界を示すものではありません。交州・奴兒干都司・遼陽都司・哈密・烏斯藏都司・朵甘都司は含みません。
>
> 形勢・戦史レイヤーの史跡位置・進軍ルート・時代区分・子区分・日本語要約・現代語訳は閲覧の補助を目的とした参考表示です。背景地図・座標は明代基準の比定座標・概略区画であり、時代別レイヤーは戦史・要衝の抽出表示で当時の国境線・勢力範囲を示すものではありません。ルートには原文記述と地形推定が含まれます。歴史的事実や比定地の学術的根拠としては原典・校勘本・専門研究をご確認ください。
>
> 地図上の府州ラベルは「瀾滄衛軍民指揮使司」→「瀾滄衛」のように短縮表示し、右パネルの一覧では正式名称を表示します。北勝州と瀾滄衛は同城（同一座標）のため、地図上では同じ位置に重ねて表示し、ラベルは左右に振り分けます（周囲のラベルと重なる低倍率では片方が省略されますが、拡大すると両方表示されます）。座標未確認の雲南7件（南甸宣撫司・干崖宣撫司・隴川宣撫司・孟定府・耿馬安撫司・孟艮府・孟密宣撫司）と貴州2衛（五開衛・烏撒衛）は地図上に描画せず、一覧では「座標未確認」と表示します（この9件は形勢論も未抽出）。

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
data/strategy_candidates.json          未収録の局地戦・史跡候補バックログ（管理用・非公開データ）
data/strategy_candidates.csv           同レビュー用CSV（BOM付きUTF-8）
data/strategy_candidates_review.json   候補の人手レビュー記録（status / batch / linked_site_id）
scripts/                   取得・構築・検証・生成・アップロード用スクリプト
```

### 主なスクリプト

- `scripts/fetch_wikisource.py` — Wikisource 原文取得
- `scripts/build_dataset.py` / `scripts/validate_dataset.py` — データセット構築・検証
- `scripts/build_county_layer.py` / `scripts/validate_counties.py` — 屬県レイヤー構築・検証
- `scripts/build_ming_boundary_layer.py` — Wikimedia Commons の SVG から `js/chgis_ming_layer.js` を生成
- `scripts/build_strategy_data.py` — 形勢論の原文抽出＋検証＋`js/strategy_data.js` 生成（`scripts/strategy_gist.py` の日本語要約、`scripts/strategy_yaku.py` の現代語訳、`scripts/strategy_curation.py` の史跡・戦役・時代区分・メタ情報を読み込み）。ID形式・重複ID・存在しないID参照・時代／子区分不一致・`battle_ids` と `phases` の整合・座標範囲・ルート座標数・出典府州キーと巻・原文抜粋の部分一致・位置確度・優先度をビルド時に検証
- `scripts/strategy_gist.py` / `scripts/strategy_yaku.py` / `scripts/strategy_curation.py` — 形勢論の日本語要約・現代語訳（参考）と史跡・戦役・時代区分・子区分・メタ情報（`SITE_META` / `CAMPAIGN_META`）のキュレーションデータ
- `scripts/build_strategy_candidates.py` — 既存史跡に未収録の局地戦・史跡候補を `data/wikisource_raw.json` から機械抽出し、100点満点の目安スコア・種別・フラグ・原文抜粋付きの候補バックログ（JSON / CSV）を生成。候補は未検証の参考情報であり、公開データ `js/strategy_data.js` には自動投入しない。人手検証後に `scripts/strategy_curation.py` へ追加する
- `scripts/import_chgis.py` — 手元の CHGIS v6 等をローカル上書き用 GeoJSON（`data/chgis_ming_<year>.geojson`）へ変換（再配布不可のため公開版には同梱しない）
- `scripts/upload_ftp.py` — 公開用ファイルを FTPS/FTP でアップロード（認証情報は環境変数 `FTP_USER`, `FTP_PASS`, `FTP_PORT`, `FTP_HOST`）

## 開発・公開手順

```powershell
# 境界レイヤーの再生成（任意）
python -X utf8 scripts/build_ming_boundary_layer.py

# 形勢・戦史データ（js/strategy_data.js）の再生成（任意）
python -X utf8 scripts/build_strategy_data.py

# 未収録候補バックログ（data/strategy_candidates.json / .csv）の再生成（任意）
# ※ 候補は未検証。公開データとは分離されており、採用時は strategy_curation.py へ人手で追加する
python -X utf8 scripts/build_strategy_candidates.py

# 公開アップロード（環境変数の認証情報を使用）
python -X utf8 scripts/upload_ftp.py
```

### 未収録候補の追加手順

1. `python -X utf8 scripts/build_strategy_candidates.py` で候補バックログを更新する。
2. `data/strategy_candidates.csv` または `.json` をレビューし、上位10件ずつ原文・位置・年代・対戦勢力を確認する。
3. 採用候補を `scripts/strategy_curation.py` の `SITES` と `SITE_META` に追加し、`data/strategy_candidates_review.json` に `status: approved`・`batch`・`linked_site_id` を記録する。
4. `python -X utf8 scripts/build_strategy_data.py` で検証・公開データ生成後、`index.html` と `README.md` の件数・注記を更新する。

ローカルで確認する場合は `index.html` をブラウザで開くか、簡易 HTTP サーバー（例：`python -m http.server`）を起動してください。

## 注意事項

- 本 GIS は原文の巻構成・屬州屬縣・四至里程を自動解析および照合したものであり、底本の缺字・誤記や未確認項目（四至欠損・座標未確認）は補完せず保持しています。
- 府州の治所座標および境界ポリゴンは現代比定・四至に基づく概略表示です。学術的引用時は必ず原典および校勘本をご確認ください。
