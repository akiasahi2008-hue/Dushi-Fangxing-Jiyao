/**
 * 讀史方輿紀要 ・ 明代天下輿図 GIS コントローラ（Wikisource再検証版）
 * - 目次・封域巻・各詳細巻の1対1照合済みデータ（window.ReadshiData）を表示
 * - 明代基準年（1600年）水系・山川ラベルフィルタ（繁體字統一・外域名称非表示）
 * - 2D SVG ラベル衝突回避（8方向候補＋引出線）＆ 山川ラベル自動退避
 * - ポップアップ（#fu-card）の反対側スマート配置・カメラ穏やかパン・サイドバー固定切替
 * - 座標信頼度・要考証フラグ・仮ポリゴンメタデータ・管轄区分（縣/屬州/衛所/羈縻）を厳密表示
 */
(function () {
  'use strict';

  const RG = window.ReadshiData;
  const CP = window.CountyPointsData || null;
  const HYDRO = (window.GeoChina && window.GeoChina.hydro) || window.HYDRO_DATA || null;
  const PROVS = (window.GeoChina && window.GeoChina.provinces) || window.PROVINCE_OUTLINES || null;
  const LAYER_META = window.GEO_LAYER_META || {};
  const MING_YEAR = LAYER_META.ming_baseline_year || 1600;
  const COUNTY_MIN_ZOOM = (CP && CP.meta && CP.meta.min_zoom_default) || 2.5;
  const COUNTY_LABEL_ZOOM = (CP && CP.meta && CP.meta.label_zoom_default) || 4.0;
  const ALL_PROV = -1;
  const CHGIS_BUILTIN = (window.CHGIS_MING_LAYER && window.CHGIS_MING_LAYER.meta && window.CHGIS_MING_LAYER.meta.loaded)
    ? window.CHGIS_MING_LAYER
    : null;
  // 形勢・戦史データ（js/strategy_data.js）: 無くても既存機能はそのまま動作する
  const SG = (window.StrategyData && Array.isArray(window.StrategyData.sites) && Array.isArray(window.StrategyData.campaigns))
    ? window.StrategyData
    : null;
  const ALL_ERA = 'all';
  const SG_KIND = {
    battlefield: { label: '古戦場' },
    pass: { label: '関隘' },
    fort: { label: '城塞' },
    crossing: { label: '渡河点・水戦' },
  };
  const SG_MODE = {
    attack: { label: '進撃', color: '#b5452f' },
    defend: { label: '防衛・対陣', color: '#2e5f85' },
    flank: { label: '迂回・奇襲', color: '#b27a12' },
    retreat: { label: '退却・誘引', color: '#6f6258' },
  };
  const SG_REDUCED_MOTION = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  // 低倍率時の史跡アイコン間引き（「すべて」の薄表示時のみ。時代・戦役選択時は該当史跡を全表示）
  const SG_SITE_ALL_ZOOM = 2.6;           // この倍率以上で全史跡を表示
  const SG_SITE_DECLUTTER_GAP_PX = 19;    // 低倍率時に確保するアイコン中心間の画面距離(px)
  const SG_SITE_MIN_SCALE = 0.72;         // 全体表示付近でのアイコン縮小率
  const SG_SITE_FULL_SCALE_ZOOM = 2.0;    // この倍率以上でアイコンを等倍に戻す
  const SG_SITE_KIND_WEIGHT = { pass: 34, crossing: 28, fort: 24, battlefield: 20 };
  // 低倍率時の表示優先度は site.priority（strategy_curation.py の SITE_META）を参照する
  // 古戦場・戦役が紐づく府州（右パネル「戦史あり」絞り込み用）
  const sgHistoryStateKeys = (() => {
    const out = new Set();
    if (!SG) return out;
    SG.sites.forEach((s) => { if (s.state) out.add(s.state); });
    SG.campaigns.forEach((c) => (c.states || []).forEach((k) => out.add(k)));
    return out;
  })();

  if (!RG || !RG.provinces) {
    console.error('ReadshiData is missing!');
    return;
  }

  // 「省|府州名」→ 収録ユニットの索引（戦史データの state キー参照用）
  const unitIndex = new Map();
  RG.provinces.forEach((prov, pi) => {
    prov.states.forEach((fu, fi) => unitIndex.set(`${prov.name}|${fu.name}`, { pi, fi, prov, fu }));
  });

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function isActiveInMing(obj) {
    if (obj.appear != null && obj.appear > MING_YEAR) return false;
    if (obj.vanish != null && obj.vanish <= MING_YEAR) return false;
    if (obj.scope === 'outside_ming') return false;
    return true;
  }

  /* ---------- Mercator projector ---------- */
  const RAD = Math.PI / 180;
  const BOUNDS = { west: 97, east: 130, south: 18, north: 46 };
  const W = 1000, H = 760;
  const _latM = (la) => Math.log(Math.tan(Math.PI * 0.25 + Math.max(-80, Math.min(80, la)) * RAD * 0.5));
  function projector() {
    const spanLng = BOUNDS.east - BOUNDS.west;
    const northM = _latM(BOUNDS.north), southM = _latM(BOUNDS.south);
    const spanLat = (northM - southM) * (180 / Math.PI);
    const scale = Math.min(W / spanLng, H / spanLat);
    const padX = (W - spanLng * scale) * 0.5, padY = (H - spanLat * scale) * 0.5;
    return {
      toXY(lng, lat) {
        return [(lng - BOUNDS.west) * scale + padX, (northM - _latM(lat)) * (180 / Math.PI) * scale + padY];
      },
      ringPath(ring) {
        let o = '';
        ring.forEach((p, i) => {
          const [x, y] = this.toXY(p[0], p[1]);
          o += (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1);
        });
        return o + 'Z';
      },
      linePath(line) {
        let o = '';
        line.forEach((p, i) => {
          const [x, y] = this.toXY(p[0], p[1]);
          o += (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1);
        });
        return o;
      },
    };
  }

  /* ---------- State ---------- */
  const state = {
    activeProv: ALL_PROV,
    selectedFu: null, // { pi, fi } | null
    selectedCounty: null,
    proj: projector(),
    fontScale: 0.9,
    dockInSidebar: false,
    sideFilter: null, // null=すべて / 'xingshi' / 'history'（右パネル一覧の絞り込み）
    chgisData: CHGIS_BUILTIN,
    layers: {
      terrain: true,
      modern: true,
      hydro: true,
      sizhiVec: true,
      chgis: true,
      fangyu: false,
      sizhi: false,
      verif: true,
      counties: false,
      battleSites: false,
    },
    detailTab: null, // null=自動（形勢論があれば形勢・戦史タブ）/ 'xingshi' / 'kaozheng'
    strategy: {
      era: ALL_ERA,          // ALL_ERA | era id
      prevEra: null,         // 戦役選択前の時代フィルター（解除時に復帰）
      campaignId: null,      // 選択中の戦役 id
      focusSiteId: null,     // 選択中の史跡 id
      siteCardPos: null,     // 史跡カードをドラッグ移動した位置（#viewport-frame 基準の left/top）
      panelCollapsed: false,
      autoCollapsed: false,  // 史跡カード等との重なりを避けるため自動で折りたたんだか
      userOverride: false,   // 自動折りたたみ中にユーザーが手動で展開したか
      timers: [],            // ルート描画アニメーションの後処理タイマー
    },
  };

  function isAllProv() {
    return state.activeProv === ALL_PROV;
  }

  function getSelectedEntry() {
    if (!state.selectedFu) return null;
    const prov = RG.provinces[state.selectedFu.pi];
    if (!prov) return null;
    const fu = prov.states[state.selectedFu.fi];
    if (!fu) return null;
    return { pi: state.selectedFu.pi, fi: state.selectedFu.fi, prov, fu };
  }

  function isSelected(pi, fi) {
    return Boolean(state.selectedFu && state.selectedFu.pi === pi && state.selectedFu.fi === fi);
  }

  function getActiveEntries() {
    const out = [];
    if (isAllProv()) {
      RG.provinces.forEach((prov, pi) => {
        prov.states.forEach((fu, fi) => out.push({ pi, fi, prov, fu }));
      });
    } else {
      const prov = RG.provinces[state.activeProv];
      if (prov) {
        prov.states.forEach((fu, fi) => out.push({ pi: state.activeProv, fi, prov, fu }));
      }
    }
    return out;
  }

  /* ---------- DOM ---------- */
  const $ = (id) => document.getElementById(id);
  const svg = $('atlas-svg');
  const NS = 'http://www.w3.org/2000/svg';
  const grpTerrain = $('grp-terrain');
  const grpMod = $('grp-modern');
  const grpChgis = $('grp-chgis');
  const grpRiv = $('grp-rivers');
  const grpLake = $('grp-lakes');
  const grpFangyu = $('grp-fangyu');
  const grpSizhi = $('grp-sizhi-poly');
  const grpSizhiVec = $('grp-sizhi-vec');
  const grpHyd = $('grp-hydro-labels');
  const grpCounties = $('grp-counties');
  const grpFus = $('grp-fus');
  const grpSgRoutes = $('grp-strategy-routes');
  const grpSgSites = $('grp-strategy-sites');

  function el(name, attrs, parent) {
    const e = document.createElementNS(NS, name);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }

  function shortUnitLabel(name) {
    return name
      // 「瀾滄衛軍民指揮使司」のように衛を既に冠する名称で「衛衛」と重複しないよう、衛ごと置換する
      .replace(/衛?軍民指揮使司$/, '衛')
      .replace(/行都指揮使司$/, '行都司')
      .replace(/都指揮使司$/, '都司')
      .replace(/軍民府$/, '')
      .replace(/宣慰使司$/, '·司')
      .replace(/宣撫司$/, '·撫')
      .replace(/安撫司$/, '·安')
      .replace(/府$/, '');
  }

  function formatVolTag(fu) {
    if (fu.is_appendix_vol && fu.appendix_vol) return `附卷${fu.appendix_vol}`;
    if (!fu.vols || !fu.vols.length) return fu.vol ? `卷${fu.vol}` : '卷未確認';
    if (fu.vols.length === 1) return `卷${fu.vols[0]}`;
    return `卷${fu.vols[0]}–${fu.vols[fu.vols.length - 1]}`;
  }

  function isNarrow() {
    return window.innerWidth < 860;
  }

  function shouldDockInSidebar() {
    return state.dockInSidebar || isNarrow();
  }

  /* ---------- Dynamic summary chips ---------- */
  function renderHeaderChips() {
    const t = (RG.meta && RG.meta.totals) || {};
    $('chip-total-parts').textContent = `方輿紀要十五部（${t.provinces || RG.provinces.length}部）`;
    $('chip-total-units').textContent = `${t.units || 0}府州・鎮衛`;
    $('chip-total-xian').textContent = `${t.sub_prefectures || 0}屬州・${t.counties || 0}屬縣`;
    $('chip-total-verif').textContent = `要考証 ${t.needs_verification_coords || 0}／未確認座標 ${t.unverified_coords || 0}`;

    const notice = $('public-notice-bar');
    if (notice) {
      notice.textContent =
        `出典：顧祖禹『讀史方輿紀要』（底本：Wikisource 等、明代十五部・全${t.units || 0}ユニット構成）。` +
        `本GISは原文の巻構成・属州属県・四至里程を自動解析および照合したものであり、` +
        `底本の缺字・誤記や未確認項目（四至欠損${t.sizhi_missing || 0}件、座標未確認${t.unverified_coords || 0}件）は補完せず保持しています。` +
        `府州の治所座標および境界ポリゴンは現代比定・四至に基づく概略表示であり、学術的引用時は必ず原典および校勘本をご確認ください。`;
    }
  }

  /* ---------- Base layers (Modern outlines + Ming 1600 Hydrology) ---------- */
  const hydroLabelItems = [];

  function renderBase() {
    const P = state.proj;
    grpMod.innerHTML = '';
    grpRiv.innerHTML = '';
    grpLake.innerHTML = '';
    grpHyd.innerHTML = '';
    hydroLabelItems.length = 0;

    if (PROVS) {
      PROVS.forEach((pv) => {
        if (pv.code === '100000_JD') return;
        // pv.rings is a list of polygons, each polygon a list of rings
        // ([[[lng, lat], ...], ...]).  Accept a flat ring list as fallback.
        (pv.rings || []).forEach((poly) => {
          const isRing = Array.isArray(poly) && poly.length && Array.isArray(poly[0]) && typeof poly[0][0] === 'number';
          const rings = isRing ? [poly] : poly;
          (rings || []).forEach((ring) => {
            if (Array.isArray(ring) && ring.length >= 3) {
              el('path', { d: P.ringPath(ring), class: 'modern-province' }, grpMod);
            }
          });
        });
      });
    }

    if (HYDRO) {
      (HYDRO.rivers || []).forEach((r) => {
        if (!isActiveInMing(r)) return;
        r.lines.forEach((line) => {
          el('path', { d: P.linePath(line), class: 'river-path river-rank-' + (r.rank || 3) }, grpRiv);
        });
      });
      (HYDRO.lakes || []).forEach((l) => {
        if (!isActiveInMing(l)) return;
        l.rings.forEach((ring) => {
          el('path', { d: P.ringPath(ring), class: 'lake-path' }, grpLake);
        });
      });
      (HYDRO.labels || []).forEach((lb) => {
        if (!isActiveInMing(lb)) return;
        const [x, y] = P.toXY(lb.coord[0], lb.coord[1]);
        const g = el('g', { transform: `translate(${x.toFixed(1)},${y.toFixed(1)}) rotate(${lb.rot || 0})` }, grpHyd);
        const inv = el('g', { class: 'inv-scale' }, g);
        const cls = 'hydro-label' + (lb.kind === 'range' ? ' is-range' : '');
        const txtEl = el('text', { x: 0, y: 0, class: cls, 'text-anchor': 'middle', 'dominant-baseline': 'central' }, inv);
        txtEl.textContent = lb.zh;
        hydroLabelItems.push({ x, y, text: lb.zh, kind: lb.kind, el: txtEl });
      });
    }

    // Populate layer metadata sources in panel
    if (LAYER_META.terrain) $('lsrc-terrain').textContent = LAYER_META.terrain.source;
    if (LAYER_META.modern_provinces) $('lsrc-modern').textContent = LAYER_META.modern_provinces.source;
    if (LAYER_META.hydro_geometry) $('lsrc-hydro').textContent = `${LAYER_META.hydro_labels ? LAYER_META.hydro_labels.baseline : '明代1600年基準'}・繁體字統一（外域非表示）`;
    applyLayerVisibility();
  }

  function applyLayerVisibility() {
    grpTerrain.classList.toggle('is-hidden', !state.layers.terrain);
    grpMod.classList.toggle('is-hidden', !state.layers.modern);
    grpChgis.classList.toggle('is-hidden', !state.layers.chgis || !state.chgisData);
    grpRiv.classList.toggle('is-hidden', !state.layers.hydro);
    grpLake.classList.toggle('is-hidden', !state.layers.hydro);
    grpHyd.classList.toggle('is-hidden', !state.layers.hydro);
    grpFangyu.classList.toggle('is-hidden', !state.layers.fangyu);
    grpSizhi.classList.toggle('is-hidden', !state.layers.sizhi);
    grpSizhiVec.classList.toggle('is-hidden', !state.layers.sizhiVec);
    if (grpCounties) grpCounties.classList.toggle('is-hidden', !state.layers.counties || camera.k < COUNTY_MIN_ZOOM);
    // 形勢・戦史レイヤー
    if (grpSgSites) grpSgSites.classList.toggle('is-hidden', !state.layers.battleSites || !SG);
    if (grpSgRoutes) grpSgRoutes.classList.toggle('is-hidden', !state.layers.battleSites || !SG);
    const sgKeyItem = $('key-sg-item');
    if (sgKeyItem) sgKeyItem.classList.toggle('is-hidden', !state.layers.battleSites || !SG);
    updateStrategyPanelVisibility();
  }

  /* ---------- Dedicated zoom-gated 1,171 County Points layer ---------- */
  const countiesByProv = new Map();
  if (CP && Array.isArray(CP.counties)) {
    CP.counties.forEach((c) => {
      if (!countiesByProv.has(c.province)) countiesByProv.set(c.province, []);
      countiesByProv.get(c.province).push(c);
    });
  }

  function countyClickToFu(c) {
    const pi = RG.provinces.findIndex((pr) => pr.name === c.province);
    const fi = pi !== -1 ? RG.provinces[pi].states.findIndex((s) => s.name === c.fu) : -1;
    state.selectedCounty = c;
    if (pi !== -1 && fi !== -1) {
      selectFu(pi, fi, true);
    }
  }

  function updateCountyStatusLabel(shownCount) {
    const srcEl = $('lsrc-counties');
    const keyItem = $('key-county-item');
    if (!CP || !CP.meta) {
      if (srcEl) srcEl.textContent = 'データ未読込';
      if (keyItem) keyItem.classList.add('is-hidden');
      return;
    }
    const zTxt = camera.k.toFixed(1);
    if (!state.layers.counties) {
      const nvPlaced = CP.meta.needs_verification - CP.meta.unverified_null;
      if (srcEl) srcEl.textContent = `OFF・ON時に拡大${COUNTY_MIN_ZOOM}×以上で表示（配置${CP.meta.placed_count.toLocaleString()}/${CP.meta.total.toLocaleString()}：照合済${CP.meta.coords_verified}・要考証${nvPlaced}・未配置${CP.meta.unverified_null}非表示・州配下${CP.meta.under_zhou_count}県含む）`;
      if (keyItem) keyItem.classList.add('is-hidden');
    } else if (camera.k < COUNTY_MIN_ZOOM) {
      if (srcEl) srcEl.textContent = `ON・拡大${COUNTY_MIN_ZOOM}×以上で表示（現在 ${zTxt}×）`;
      if (keyItem) keyItem.classList.add('is-hidden');
    } else {
      const scopeName = isAllProv() ? '全国' : (RG.provinces[state.activeProv] ? RG.provinces[state.activeProv].name : '');
      if (srcEl) srcEl.textContent = `表示中：${scopeName} ${shownCount}県／配置${CP.meta.placed_count.toLocaleString()}/${CP.meta.total.toLocaleString()}（現在 ${zTxt}×／県名${COUNTY_LABEL_ZOOM}×以上）`;
      if (keyItem) keyItem.classList.remove('is-hidden');
    }
  }

  function renderCounties() {
    if (!grpCounties) return;
    grpCounties.innerHTML = '';
    if (!state.layers.counties || !CP || camera.k < COUNTY_MIN_ZOOM) {
      updateCountyStatusLabel(0);
      applyLayerVisibility();
      return;
    }
    const allMode = isAllProv();
    const p = allMode ? null : RG.provinces[state.activeProv];
    if (!allMode && !p) { updateCountyStatusLabel(0); return; }
    const sel = getSelectedEntry();
    const rawList = allMode ? CP.counties : (countiesByProv.get(p.name) || []);
    const P = state.proj;

    // Viewport culling in ALL_PROV mode for crisp pan/zoom across 1,018 counties
    let minX = -Infinity, maxX = Infinity, minY = -Infinity, maxY = Infinity;
    if (allMode) {
      const safeK = Math.max(camera.k, 1);
      const pad = 150 / safeK;
      minX = -camera.x / camera.k - pad;
      maxX = (1000 - camera.x) / camera.k + pad;
      minY = -camera.y / camera.k - pad;
      maxY = (760 - camera.y) / camera.k + pad;
    }

    const list = [];
    rawList.forEach((c) => {
      if (c.lng == null || c.lat == null) return; // Never fabricate unverified coordinates
      const [bx, by] = P.toXY(c.lng, c.lat);
      if (allMode && (bx < minX || bx > maxX || by < minY || by > maxY)) return;
      list.push({ c, bx, by });
    });

    // Slight radial offset for co-located 附郭 counties so both markers stay visible
    const coLocCounts = {};
    const coLocSeen = {};
    list.forEach(({ c }) => {
      const key = `${c.lng.toFixed(3)},${c.lat.toFixed(3)}`;
      coLocCounts[key] = (coLocCounts[key] || 0) + 1;
    });

    let shown = 0;
    const showAllLabels = camera.k >= COUNTY_LABEL_ZOOM;

    list.forEach(({ c, bx, by }) => {
      const ck = `${c.lng.toFixed(3)},${c.lat.toFixed(3)}`;
      const tot = coLocCounts[ck] || 1;
      const idx = coLocSeen[ck] || 0;
      coLocSeen[ck] = idx + 1;

      let ox = bx, oy = by;
      if (tot > 1) {
        const ang = (idx / tot) * Math.PI * 2;
        const off = 5 / Math.max(camera.k, 1);
        ox += Math.cos(ang) * off;
        oy += Math.sin(ang) * off;
      }

      const isParentSel = Boolean(sel && sel.prov.name === c.province && sel.fu.name === c.fu);
      const isUnderZhou = Boolean(c.parent_zhou);
      const cls = 'county-point' +
        (isParentSel ? ' is-parent-selected' : '') +
        (c.needs_verification ? ' is-needs-verif' : '');

      const g = el('g', {
        class: cls,
        transform: `translate(${ox.toFixed(2)},${oy.toFixed(2)})`,
      }, grpCounties);
      const invGeom = el('g', { class: 'inv-scale-geom' }, g);

      if (isUnderZhou) {
        el('circle', { r: 4.8, class: 'county-ring-zhou' }, invGeom);
      }
      if (c.needs_verification) {
        const sz = isParentSel ? 3.8 : 3.0;
        el('polygon', {
          points: `0,${-sz} ${sz},0 0,${sz} ${-sz},0`,
          class: 'county-dot is-needs-verif',
        }, invGeom);
      } else {
        el('circle', {
          r: isParentSel ? 3.4 : 2.7,
          class: 'county-dot is-verified',
        }, invGeom);
      }

      if (showAllLabels || isParentSel) {
        const invTxt = el('g', { class: 'inv-scale' }, g);
        const lbl = el('text', {
          x: 5, y: 0, class: 'county-label', 'dominant-baseline': 'central',
        }, invTxt);
        lbl.textContent = c.name.replace(/縣$/, '');
      }

      const tt = el('title', {}, g);
      tt.textContent = `${c.name}（${c.fu}${c.parent_zhou ? '・' + c.parent_zhou : ''}）— ${c.coords_verified ? '照合済' : '要考証'}${c.rel_raw ? '／' + c.rel_raw : ''}`;

      g.addEventListener('click', (ev) => {
        ev.stopPropagation();
        countyClickToFu(c);
      });

      shown++;
    });

    updateCountyStatusLabel(shown);
    applyLayerVisibility();
  }

  /* ---------- Geo helpers & Unit lookup for sizhi vectors ---------- */
  const DIR_ANGLES = { '北': 0, '東北': 45, '東': 90, '東南': 135, '南': 180, '西南': 225, '西': 270, '西北': 315 };
  const LI_TO_KM = (RG.meta && RG.meta.li_to_km_approx) || 0.576;

  function haversineKm(lng1, lat1, lng2, lat2) {
    const r = 6371, p1 = lat1 * RAD, p2 = lat2 * RAD;
    const dp = (lat2 - lat1) * RAD, dl = (lng2 - lng1) * RAD;
    const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
    return 2 * r * Math.asin(Math.sqrt(a));
  }

  function projectOffset(lng, lat, km, brgDeg) {
    const rad = brgDeg * RAD;
    const dlat = (km * Math.cos(rad)) / 111.32;
    const dlng = (km * Math.sin(rad)) / (111.32 * Math.max(0.15, Math.cos(lat * RAD)));
    return [lng + dlng, lat + dlat];
  }

  const unitLookup = new Map();
  RG.provinces.forEach((p) => {
    p.states.forEach((u) => {
      if (u.lng == null || u.lat == null) return;
      if (!unitLookup.has(u.name)) unitLookup.set(u.name, []);
      unitLookup.get(u.name).push({ prov: p.name, unit: u });
    });
  });

  function resolveSizhiTarget(dest, fromProv, fromUnit) {
    if (!dest) return null;
    const clean = dest.replace(/^.*?(?:省|布政司)/, '').replace(/界$/, '').trim();
    const candidates = [dest.trim(), clean];
    for (const c of candidates) {
      const list = unitLookup.get(c) || unitLookup.get(c.replace(/府$/, '軍民府'));
      if (!list || !list.length) continue;
      const valid = list.filter((it) => it.unit.name !== fromUnit.name);
      if (!valid.length) continue;
      const same = valid.filter((it) => it.prov === fromProv);
      const pool = same.length ? same : valid;
      pool.sort((a, b) =>
        haversineKm(fromUnit.lng, fromUnit.lat, a.unit.lng, a.unit.lat) -
        haversineKm(fromUnit.lng, fromUnit.lat, b.unit.lng, b.unit.lat)
      );
      const best = pool[0];
      const km = haversineKm(fromUnit.lng, fromUnit.lat, best.unit.lng, best.unit.lat);
      if (km >= 10 && km <= 1200) return best.unit;
    }
    return null;
  }

  /* ---------- Primary: Original sizhi direction vectors ---------- */
  function renderSizhiVectors(fu, provName) {
    grpSizhiVec.innerHTML = '';
    if (!fu || fu.lng == null || fu.lat == null || !fu.sizhi || !fu.sizhi.length) return;
    const P = state.proj;
    const [ox, oy] = P.toXY(fu.lng, fu.lat);

    // Count items per direction for slight fan-out to prevent overlapping labels
    const dirSeen = {};
    const dirTotal = {};
    fu.sizhi.forEach((s) => { dirTotal[s.direction] = (dirTotal[s.direction] || 0) + 1; });

    fu.sizhi.forEach((s) => {
      if (!(s.direction in DIR_ANGLES)) return;
      const target = resolveSizhiTarget(s.destination, provName, fu);
      let tx, ty, isLinked = false;

      if (target) {
        const [rx, ry] = P.toXY(target.lng, target.lat);
        const dx = rx - ox, dy = ry - oy;
        const len = Math.hypot(dx, dy);
        // Stop arrow at a constant screen distance (~10px) before the destination marker dot
        const trim = Math.min(len * 0.25, 10 / Math.max(camera.k, 0.5));
        tx = len > trim ? rx - (dx / len) * trim : rx;
        ty = len > trim ? ry - (dy / len) * trim : ry;
        isLinked = true;
      } else {
        const tot = dirTotal[s.direction] || 1;
        const idx = dirSeen[s.direction] || 0;
        dirSeen[s.direction] = idx + 1;
        const spread = tot > 1 ? (idx - (tot - 1) / 2) * 14 : 0;
        const brg = DIR_ANGLES[s.direction] + spread;
        const km = s.distance_value ? Math.min(s.distance_value * LI_TO_KM, 420) : 130;
        const [plng, plat] = projectOffset(fu.lng, fu.lat, km, brg);
        [tx, ty] = P.toXY(plng, plat);
      }

      const angleDeg = Math.atan2(ty - oy, tx - ox) * (180 / Math.PI);

      const lineEl = el('line', {
        x1: ox.toFixed(2),
        y1: oy.toFixed(2),
        x2: tx.toFixed(2),
        y2: ty.toFixed(2),
        class: 'sizhi-vec-line ' + (isLinked ? 'is-linked' : 'is-projected'),
      }, grpSizhiVec);
      const tt = el('title', {}, lineEl);
      tt.textContent = `${s.raw_clause}（${isLinked ? '収録治所へ連結' : '方位角投影'}）`;

      // Inverse-scaled arrowhead (stays a crisp ~8px regardless of zoom level 0.55x..24x)
      const headWrap = el('g', {
        transform: `translate(${tx.toFixed(2)},${ty.toFixed(2)}) rotate(${angleDeg.toFixed(2)})`,
      }, grpSizhiVec);
      const headInv = el('g', { class: 'inv-scale-geom' }, headWrap);
      el('polygon', {
        points: '0,0 -8,-3.2 -6.2,0 -8,3.2',
        class: 'sizhi-arrow-head ' + (isLinked ? 'is-linked' : 'is-projected'),
      }, headInv);

      const mx = ox + (tx - ox) * 0.58;
      const my = oy + (ty - oy) * 0.58;
      const destShort = (s.destination || '').replace(/^(?:山東|山西|河南|陝西|四川|湖廣|江西|浙江|福建|廣東|廣西|雲南|貴州|北直|南直|直隸|江南)/, '').slice(0, 8);
      const distShort = s.distance_value != null ? `${s.distance_value}${s.unit || '里'}` : '';
      const lblTxt = [s.direction + '：' + (destShort || '—'), distShort].filter(Boolean).join(' ');

      const g = el('g', { transform: `translate(${mx.toFixed(1)},${my.toFixed(1)})` }, grpSizhiVec);
      const inv = el('g', { class: 'inv-scale' }, g);
      const tEl = el('text', {
        x: 0, y: 0,
        class: 'sizhi-vec-label' + (isLinked ? '' : ' is-projected'),
        'text-anchor': 'middle',
        'dominant-baseline': 'central',
      }, inv);
      tEl.textContent = lblTxt;
    });
  }

  /* ---------- Open-licensed Ming Province Boundary Layer (CC BY-SA 4.0) ----------
   * Built-in data comes from window.CHGIS_MING_LAYER (js/chgis_ming_layer.js):
   * 15 province polygons georeferenced from Wikimedia Commons
   * "China Ming-Dynastie zh-Hant.svg" by Furfur (CC BY-SA 4.0).
   * A local GeoJSON file can override the built-in layer at runtime. */
  function normChgisName(s) {
    return (s || '').replace(/鎮/g, '镇').replace(/衛/g, '卫').replace(/縣/g, '县')
      .replace(/廣/g, '广').replace(/東/g, '东').replace(/雲/g, '云').replace(/貴/g, '贵')
      .replace(/臨/g, '临').replace(/寧/g, '宁').replace(/開/g, '开').replace(/順/g, '顺')
      .replace(/慶/g, '庆').replace(/鳳/g, '凤').replace(/陽/g, '阳').replace(/懷/g, '怀')
      .replace(/澤/g, '泽').replace(/遼/g, '辽').replace(/兗/g, '兖').replace(/黃/g, '黄')
      .replace(/萬/g, '万').replace(/眞/g, '真').replace(/軍民府$/g, '府');
  }

  function renderChgisLayer() {
    grpChgis.innerHTML = '';
    const srcEl = $('lsrc-chgis');
    const clearBtn = $('btn-clear-chgis');
    const keyItem = $('key-chgis-item');

    const data = state.chgisData;
    if (!data || !data.features || !data.features.length) {
      if (srcEl) srcEl.textContent = '未読込（「ローカルGeoJSONで上書き」から任意のGeoJSONを重ね表示できます）';
      if (clearBtn) clearBtn.classList.add('is-hidden');
      if (keyItem) keyItem.classList.add('is-hidden');
      applyLayerVisibility();
      return;
    }

    const P = state.proj;
    const sel = getSelectedEntry();
    const selProvKey = sel ? sel.prov.name : null;
    const selKey = sel ? `${sel.prov.name}|${sel.fu.name}` : null;
    const selNorm = sel ? normChgisName(sel.fu.name) : null;

    let renderedCount = 0;
    data.features.forEach((feat) => {
      const geom = feat.geometry || {};
      const props = feat.properties || {};
      const fname = props.name || props.NAME_FT || props.NAME_ZH || props.NAME_CH || props.NAME || '未詳';
      const mkey = props.matched_unit_key || null;
      const pkey = props.province_key || props.matched_province || props.matched_province_key || null;
      const isMatch = sel && (
        (pkey && pkey === selProvKey) ||
        (mkey && mkey === selKey) ||
        (!pkey && !mkey && normChgisName(fname) === selNorm)
      );

      const polys = geom.type === 'Polygon' ? [geom.coordinates]
        : geom.type === 'MultiPolygon' ? geom.coordinates
        : [];
      if (!polys.length) return;

      let dAll = '';
      polys.forEach((poly) => {
        if (!poly || !poly.length) return;
        poly.forEach((ring) => {
          if (ring && ring.length >= 3) dAll += P.ringPath(ring);
        });
      });
      if (!dAll) return;

      const pathEl = el('path', {
        d: dAll,
        'fill-rule': 'evenodd',
        class: 'chgis-poly' + (isMatch ? ' is-matched-selected' : ''),
        'data-chgis-name': fname,
        'data-boundary-kind': props.boundary_kind || (props.kind === 'ming_province' ? 'open_license_ming_province' : 'external_chgis'),
      }, grpChgis);
      const tt = el('title', {}, pathEl);
      if (props.kind === 'ming_province') {
        tt.textContent = `${fname}（明代両京十三省 概略境界／${props.license || 'CC BY-SA 4.0'}・原図1407–1428年頃）`;
      } else {
        const yrTxt = (props.beg_yr || props.BEG_YR || '?') + '–' + (props.end_yr || props.END_YR || '?');
        tt.textContent = `${fname}（外部GeoJSON史料／${yrTxt}）`;
      }
      renderedCount++;
    });

    const m = data.meta || {};
    if (srcEl) {
      const srcLabel = m.source_short || m.source || 'ローカルGeoJSON';
      const period = m.period_label ? `${m.period_label}・` : (m.baseline_year ? `${m.baseline_year}年基準・` : '');
      srcEl.textContent = `読込済：${renderedCount}件（${period}${srcLabel}）`;
    }
    if (clearBtn) clearBtn.classList.toggle('is-hidden', data === CHGIS_BUILTIN);
    if (keyItem) keyItem.classList.remove('is-hidden');
    applyLayerVisibility();
  }

  /* ---------- Province provisional convex-hull region ---------- */
  function cross(o, a, b) { return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]); }
  function convexHull(pts) {
    const p = pts.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    if (p.length < 3) return p;
    const lo = [], hi = [];
    for (const pt of p) { while (lo.length >= 2 && cross(lo[lo.length - 2], lo[lo.length - 1], pt) <= 0) lo.pop(); lo.push(pt); }
    for (const pt of p.reverse()) { while (hi.length >= 2 && cross(hi[hi.length - 2], hi[hi.length - 1], pt) <= 0) hi.push(pt); hi.pop(); lo.pop(); }
    return lo.concat(hi);
  }
  // Safe convex hull without mutating lo/hi inside loop
  function safeConvexHull(pts) {
    const p = pts.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    if (p.length < 3) return p;
    const lo = [], hi = [];
    for (const pt of p) {
      while (lo.length >= 2 && cross(lo[lo.length - 2], lo[lo.length - 1], pt) <= 0) lo.pop();
      lo.push(pt);
    }
    for (let i = p.length - 1; i >= 0; i--) {
      const pt = p[i];
      while (hi.length >= 2 && cross(hi[hi.length - 2], hi[hi.length - 1], pt) <= 0) hi.pop();
      hi.push(pt);
    }
    lo.pop(); hi.pop();
    return lo.concat(hi);
  }

  function renderAllProvinceRegions() {
    grpFangyu.innerHTML = '';
    const P = state.proj;
    RG.provinces.forEach((p, idx) => {
      const validPts = p.states
        .filter((s) => s.lng != null && s.lat != null)
        .map((s) => P.toXY(s.lng, s.lat));
      const hull = safeConvexHull(validPts);
      if (hull.length < 3) return;
      let d = '';
      hull.forEach((pt, i) => { d += (i ? 'L' : 'M') + pt[0].toFixed(1) + ' ' + pt[1].toFixed(1); });
      const bkind = (p.boundary_meta && p.boundary_meta.kind) || 'auto_convex_hull_seats';
      const pathEl = el('path', {
        d: d + 'Z',
        class: 'fangyu-poly' + (idx === state.activeProv ? ' is-active-prov' : ''),
        'data-prov': p.name,
        'data-prov-idx': idx,
        'data-boundary-kind': bkind,
      }, grpFangyu);
      const titleEl = el('title', {}, pathEl);
      titleEl.textContent = `${p.name}方輿紀要 — ${(p.boundary_meta && p.boundary_meta.label) || '仮領域（治所凸包）'}`;
    });
  }

  function highlightActiveProvinceRegion() {
    const sel = getSelectedEntry();
    const allMode = isAllProv();
    const polys = grpFangyu.querySelectorAll('.fangyu-poly');
    polys.forEach((poly) => {
      const idx = parseInt(poly.getAttribute('data-prov-idx'), 10);
      const active = allMode ? Boolean(sel && idx === sel.pi) : idx === state.activeProv;
      poly.classList.toggle('is-active-prov', active);
    });
  }

  /* ---------- Selected unit provisional sizhi polygon ---------- */
  function renderSizhiPolygon(fu) {
    grpSizhi.innerHTML = '';
    if (!fu || !fu.sizhi_polygon || fu.sizhi_polygon.length < 3 || fu.lng == null || fu.lat == null) return;
    const P = state.proj;
    const [ox, oy] = P.toXY(fu.lng, fu.lat);
    const polyPts = fu.sizhi_polygon.map((c) => P.toXY(c[0], c[1]));
    let d = '';
    polyPts.forEach(([x, y], i) => { d += (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1); });
    const polyEl = el('path', {
      d: d + 'Z',
      class: 'sizhi-poly',
      'data-boundary-kind': (fu.sizhi_polygon_meta && fu.sizhi_polygon_meta.kind) || 'auto_from_sizhi',
    }, grpSizhi);
    const tEl = el('title', {}, polyEl);
    tEl.textContent = (fu.sizhi_polygon_meta && fu.sizhi_polygon_meta.label) || '原文四至里程からの自動生成仮ポリゴン';

    const dirs = (fu.sizhi_polygon_meta && fu.sizhi_polygon_meta.directions_used) || [];
    polyPts.forEach(([vx, vy], i) => {
      el('line', { x1: ox.toFixed(1), y1: oy.toFixed(1), x2: vx.toFixed(1), y2: vy.toFixed(1), class: 'sizhi-ray' }, grpSizhi);
      if (dirs[i]) {
        const g = el('g', { transform: `translate(${vx.toFixed(1)},${vy.toFixed(1)})` }, grpSizhi);
        const inv = el('g', { class: 'inv-scale' }, g);
        const lb = el('text', { x: 0, y: 0, class: 'sizhi-dir-badge', 'text-anchor': 'middle', 'dominant-baseline': 'central' }, inv);
        lb.textContent = dirs[i];
      }
    });
  }

  /* ---------- Units (府州・鎮衛) markers + 2D collision avoidance ---------- */
  const fuRenderItems = [];

  function renderFus() {
    grpFus.innerHTML = '';
    fuRenderItems.length = 0;

    const sgHiKeys = (SG && state.layers.battleSites) ? getStrategyHighlightKeys() : null;
    const isAll = isAllProv();
    const entries = getActiveEntries();
    // Render non-selected first, selected on top
    const ordered = [];
    let selEntry = null;
    entries.forEach((e) => {
      if (isSelected(e.pi, e.fi)) selEntry = e;
      else ordered.push(e);
    });
    if (selEntry) ordered.push(selEntry);

    ordered.forEach(({ pi, fi, prov, fu }) => {
      if (fu.lng == null || fu.lat == null) return; // Never fabricate coordinates!
      const [x, y] = state.proj.toXY(fu.lng, fu.lat);
      const isSel = isSelected(pi, fi);
      const needsVerif = fu.coord_meta && fu.coord_meta.needs_verification;
      const showVerifStyle = needsVerif && state.layers.verif;
      const key = `${pi}:${fi}`;
      const isSgHi = Boolean(sgHiKeys && sgHiKeys.has(`${prov.name}|${fu.name}`));

      const g = el('g', {
        class: 'fu-point' + (isSel ? ' is-selected' : '') + (showVerifStyle ? ' is-needs-verif' : '') + (isSgHi ? ' is-sg-match' : ''),
        'data-pi': pi,
        'data-idx': fi,
        transform: `translate(${x.toFixed(2)},${y.toFixed(2)})`,
      }, grpFus);

      const inv = el('g', { class: 'inv-scale' }, g);

      // 形勢・戦史フィルターで該当する府州には光環を付ける
      if (isSgHi) el('circle', { r: isSel ? 12.5 : (isAll ? 8.4 : 9.6), class: 'sg-halo' }, inv);

      // Marker shape: Diamond for needs_verification, Circle for modern_approx
      if (showVerifStyle) {
        const sz = isSel ? 7.5 : (isAll ? 4.6 : 5.5);
        el('polygon', {
          points: `0,${-sz} ${sz},0 0,${sz} ${-sz},0`,
          fill: isSel ? '#b5452f' : '#d2951e',
          stroke: '#fff',
          'stroke-width': isSel ? 1.8 : 1.2,
          class: 'dot',
        }, inv);
      } else {
        el('circle', {
          r: isSel ? 6.8 : (isAll ? 3.9 : 4.8),
          fill: isSel ? '#b5452f' : '#7a3b2a',
          stroke: '#fff',
          'stroke-width': isSel ? 1.8 : 1.1,
          class: 'dot',
        }, inv);
      }

      const leader = el('line', { x1: 0, y1: 0, x2: 0, y2: 0, class: 'leader-line', visibility: 'hidden' }, inv);
      const lblText = shortUnitLabel(fu.name);
      const txtEl = el('text', { x: 8, y: 0, class: 'fu-label', 'dominant-baseline': 'central' }, inv);
      txtEl.textContent = lblText;

      const tt = el('title', {}, g);
      tt.textContent = `${isAll ? prov.name + '・' : ''}${fu.name}（${formatVolTag(fu)}）— ${fu.coord_meta ? fu.coord_meta.modern_place : '未確認'}${needsVerif ? '【要考証】' : ''}`;

      g.addEventListener('click', (ev) => {
        ev.stopPropagation();
        selectFu(pi, fi);
      });

      fuRenderItems.push({ key, pi, idx: fi, fu, x, y, text: lblText, isSel, g, txtEl, leader });
    });

    resolveLabelCollisions();
  }

  /* 8-direction label placement & collision check in screen pixel space */
  function estimateTextWidthPx(str, pxSize) {
    let w = 0;
    for (const ch of str) {
      w += ch.charCodeAt(0) > 127 ? pxSize * 1.02 : pxSize * 0.58;
    }
    return w;
  }

  function boxesOverlap(a, b, pad) {
    return !(a.x2 + pad < b.x1 || b.x2 + pad < a.x1 || a.y2 + pad < b.y1 || b.y2 + pad < a.y1);
  }

  const LABEL_CANDIDATES = [
    { dx: 9, dy: 0, anchor: 'start', lead: false },
    { dx: 8, dy: -13, anchor: 'start', lead: true },
    { dx: 8, dy: 13, anchor: 'start', lead: true },
    { dx: -9, dy: 0, anchor: 'end', lead: false },
    { dx: 0, dy: -16, anchor: 'middle', lead: true },
    { dx: 0, dy: 16, anchor: 'middle', lead: true },
    { dx: -8, dy: -13, anchor: 'end', lead: true },
    { dx: -8, dy: 13, anchor: 'end', lead: true },
  ];

  function resolveLabelCollisions() {
    const fs = state.fontScale || 0.9;
    const placed = []; // array of screen-space boxes {x1,y1,x2,y2}

    function toScreen(vx, vy) {
      return [vx * camera.k + camera.x, vy * camera.k + camera.y];
    }

    // 同一座標（同城）の府州・衛所は、マーカー点を共有しているものとして扱い、
    // 互いのラベル配置を点で塞がないようにする（例：北勝州と瀾滄衛）
    const screenPos = fuRenderItems.map((it) => { const [sx, sy] = toScreen(it.x, it.y); return { sx, sy }; });
    const samePlaceGroup = new Map();
    fuRenderItems.forEach((it, i) => {
      for (let j = 0; j < i; j++) {
        if (Math.abs(screenPos[i].sx - screenPos[j].sx) < 0.75 && Math.abs(screenPos[i].sy - screenPos[j].sy) < 0.75) {
          samePlaceGroup.set(it.key, samePlaceGroup.get(fuRenderItems[j].key));
          return;
        }
      }
      samePlaceGroup.set(it.key, it.key);
    });

    // Reserve marker dots first so labels never sit on dots
    fuRenderItems.forEach((it, i) => {
      const { sx, sy } = screenPos[i];
      const r = (it.isSel ? 8 : 6) * fs;
      placed.push({ x1: sx - r, y1: sy - r, x2: sx + r, y2: sy + r, kind: 'dot', key: it.key, group: samePlaceGroup.get(it.key) });
    });

    // Sort priority: selected first, then regular units
    const sorted = fuRenderItems.slice().sort((a, b) => (b.isSel ? 1 : 0) - (a.isSel ? 1 : 0));

    sorted.forEach((it) => {
      const [sx, sy] = toScreen(it.x, it.y);
      const px = (it.isSel ? 16.5 : 15) * fs;
      const w = estimateTextWidthPx(it.text, px);
      const h = px * 1.15;

      let chosen = null;
      let chosenBox = null;

      for (const c of LABEL_CANDIDATES) {
        const dx = c.dx * fs;
        const dy = c.dy * fs;
        let x1, x2;
        if (c.anchor === 'start') { x1 = sx + dx; x2 = x1 + w; }
        else if (c.anchor === 'end') { x2 = sx + dx; x1 = x2 - w; }
        else { x1 = sx + dx - w * 0.5; x2 = x1 + w; }
        const y1 = sy + dy - h * 0.5;
        const y2 = y1 + h;
        const box = { x1, y1, x2, y2 };

        const myGroup = samePlaceGroup.get(it.key);
        const hit = placed.some((b) => !(b.kind === 'dot' && (b.key === it.key || b.group === myGroup)) && boxesOverlap(box, b, 2));
        if (!hit) {
          chosen = c;
          chosenBox = box;
          break;
        }
      }

      if (chosen) {
        it.g.classList.remove('is-hidden-label');
        it.txtEl.setAttribute('x', chosen.dx);
        it.txtEl.setAttribute('y', chosen.dy);
        it.txtEl.setAttribute('text-anchor', chosen.anchor);
        if (chosen.lead) {
          it.leader.setAttribute('x2', (chosen.dx * 0.72).toFixed(1));
          it.leader.setAttribute('y2', (chosen.dy * 0.72).toFixed(1));
          it.leader.setAttribute('visibility', 'visible');
        } else {
          it.leader.setAttribute('visibility', 'hidden');
        }
        placed.push({ ...chosenBox, kind: 'fu' });
      } else if (it.isSel) {
        // Always keep selected unit label visible
        const c = LABEL_CANDIDATES[0];
        it.g.classList.remove('is-hidden-label');
        it.txtEl.setAttribute('x', c.dx);
        it.txtEl.setAttribute('y', c.dy);
        it.txtEl.setAttribute('text-anchor', c.anchor);
        it.leader.setAttribute('visibility', 'hidden');
      } else {
        // Still allow visibility with slight shift if zoomed in tightly
        it.g.classList.add('is-hidden-label');
      }
    });

    // Dim / hide hydro labels that collide with placed unit labels
    hydroLabelItems.forEach((hl) => {
      const [sx, sy] = toScreen(hl.x, hl.y);
      const px = (hl.kind === 'range' ? 12 : 13) * fs;
      const w = estimateTextWidthPx(hl.text, px);
      const h = px * 1.1;
      const box = { x1: sx - w * 0.5, y1: sy - h * 0.5, x2: sx + w * 0.5, y2: sy + h * 0.5 };
      const collides = placed.some((b) => b.kind === 'fu' && boxesOverlap(box, b, 3));
      hl.el.classList.toggle('is-dimmed', collides);
    });
  }

  /* ---------- Sidebar ---------- */
  function createFuListItem(pi, fi, fu) {
    const it = document.createElement('div');
    it.className = 'fu-list-item' + (isSelected(pi, fi) ? ' is-selected' : '');

    const zCount = (fu.sub_prefectures || []).length;
    const cCount = (fu.counties || []).length;
    const gs = fu.garrisons || [];
    const wWei = gs.filter((g) => g.kind === '衛').length;
    const wSuo = gs.filter((g) => g.kind === '千戶所').length;
    const wOther = gs.length - wWei - wSuo;
    const jwCount = (fu.jimi_wei || []).length;
    const tCount = (fu.jimi_tusi || []).length;

    const countParts = [];
    if (zCount) countParts.push(`${zCount}州`);
    if (cCount) countParts.push(`${cCount}縣`);
    if (wWei) countParts.push(`${wWei}衛`);
    if (wSuo) countParts.push(`${wSuo}所`);
    if (wOther) countParts.push(`${wOther}衛所`);
    if (jwCount) countParts.push(`${jwCount}羈縻衛`);
    if (tCount) countParts.push(`${tCount}土司`);
    let countText = '';
    let countTitle = '';
    if (countParts.length) {
      countText = countParts.join('・');
    } else if (fu.count_verification && ['封域注記に州縣数の明記なし', '封域注記に州縣・衛所・土司数の明記なし'].includes(fu.count_verification.note)) {
      countText = '（封域注記なし）';
      countTitle = '封域巻の注記に州縣・衛所・土司数等の記載がありません（缺落・省略の可能性あり）';
    } else if (['衛', '鎮', '宣撫司', '安撫司', '招討司', '長官司', '都指揮使司', '行都指揮使司'].includes(fu.unit_type || '')) {
      countText = '（屬下なし）';
    } else {
      countText = '（屬下記載なし）';
      const declRaw = fu.declared_counts && fu.declared_counts.raw;
      if (declRaw) countTitle = `封域注記「${declRaw}」`;
    }

    const flags = [];
    if (fu.lng == null || fu.lat == null) flags.push('<span class="badge-unverif">座標未確認</span>');
    else if (fu.coord_meta && fu.coord_meta.needs_verification) flags.push('<span class="badge-warn">要考証</span>');
    if (fu.count_verification && fu.count_verification.status === 'mismatch') flags.push('<span class="badge-warn">数差異</span>');
    if (fu.sizhi_status === 'partial_no_distance') flags.push('<span class="badge-warn">里数なし</span>');
    else if (fu.sizhi_status === '未確認') flags.push('<span class="badge-unverif">四至未確認</span>');

    it.innerHTML =
      `<div class="fu-list-left">` +
        `<span class="fu-list-name">${esc(fu.name)}</span>` +
        `<span class="unit-type-badge">${esc(fu.unit_type || '府')}</span>` +
        flags.join('') +
      `</div>` +
      `<div class="fu-list-right">` +
        `<span class="fu-list-n"${countTitle ? ` title="${esc(countTitle)}"` : ''}>${esc(countText)}</span>` +
        `<span class="fu-list-vol">${esc(formatVolTag(fu))}</span>` +
      `</div>`;

    it.addEventListener('click', () => selectFu(pi, fi));
    return it;
  }

  function sgHasXingshi(key) {
    return Boolean(SG && SG.xingshi && SG.xingshi[key]);
  }

  function sideFilterMatches(provName, fu) {
    if (!state.sideFilter || !SG) return true;
    const key = `${provName}|${fu.name}`;
    if (state.sideFilter === 'xingshi') return sgHasXingshi(key);
    if (state.sideFilter === 'history') return sgHistoryStateKeys.has(key);
    return true;
  }

  function sideFilterLabel() {
    if (state.sideFilter === 'xingshi') return '形勢論あり';
    if (state.sideFilter === 'history') return '⚔ 戦史あり';
    return '';
  }

  function updateSideQuickFilters(entries) {
    const box = $('side-quick-filters');
    if (!box) return;
    if (!SG || !SG.xingshi) {
      box.classList.add('is-hidden');
      box.innerHTML = '';
      return;
    }
    const total = entries.length;
    const xCount = entries.filter(({ prov, fu }) => sgHasXingshi(`${prov.name}|${fu.name}`)).length;
    const hCount = entries.filter(({ prov, fu }) => sgHistoryStateKeys.has(`${prov.name}|${fu.name}`)).length;
    const defs = [
      { id: '', label: 'すべて', count: total, cls: 'is-all', title: 'すべての府州を表示' },
      { id: 'xingshi', label: '形勢論あり', count: xCount, cls: '', title: '顧祖禹の形勢論（原文抜粋＋参考要約）があるトップレベル府州に絞り込み（全国203件。ほかに順寧府の屬州・雲州に1件、合計204件）' },
      { id: 'history', label: '⚔ 戦史あり', count: hCount, cls: 'is-history', title: '古戦場・戦役ルートが紐づく府州に絞り込み' },
    ];
    box.innerHTML = `<span class="side-quick-label">読み物から探す</span>` + defs.map((d) => {
      const active = (state.sideFilter || '') === d.id;
      const disabled = Boolean(d.id) && d.count === 0 && !active;
      return `<button type="button" class="side-quick-tag ${d.cls}${active ? ' is-active' : ''}" data-side-filter="${d.id}" ` +
        `aria-pressed="${active}"${disabled ? ' disabled' : ''} title="${esc(d.title)}">${esc(d.label)} <b>${d.count}</b></button>`;
    }).join('');
    box.classList.remove('is-hidden');
  }

  function updateSideListHeading(shown, total) {
    const h = $('fu-list-heading');
    if (!h) return;
    if (!state.sideFilter) {
      h.textContent = '所屬府州・直隸州・鎮衛一覧';
      return;
    }
    h.textContent = `所屬府州・直隸州・鎮衛一覧（${sideFilterLabel()}：${shown}件／全${total}件）`;
  }

  function renderSidebar() {
    const box = $('fu-list-container');
    box.innerHTML = '';
    const entries = getActiveEntries();
    const filterOn = Boolean(state.sideFilter);
    updateSideQuickFilters(entries);

    if (isAllProv()) {
      const t = (RG.meta && RG.meta.totals) || {};
      $('dynasty-title').textContent = '全国（方輿紀要十五部）';
      $('dynasty-span').textContent = '卷10–123';
      $('dynasty-seat').textContent =
        `${t.provinces || RG.provinces.length}部・${t.units || 0}ユニット・${t.sub_prefectures || 0}屬州・${(t.counties || 0).toLocaleString()}屬縣` +
        (t.garrisons ? `・${t.garrisons}衛所` : '') +
        (t.jimi_wei ? `・${t.jimi_wei}羈縻衛` : '');
      $('dynasty-summary').textContent =
        '明代十五部（北直〜貴州）の全ユニットを表示しています。下部の各部ボタン、一覧の見出し、または検索から個別の部・府州へ絞り込めます。';

      let shownTotal = 0;
      RG.provinces.forEach((p, pi) => {
        const matched = [];
        p.states.forEach((fu, fi) => { if (sideFilterMatches(p.name, fu)) matched.push({ fu, fi }); });
        if (!matched.length) return;
        shownTotal += matched.length;
        const hdr = document.createElement('div');
        hdr.className = 'fu-list-prov-header';
        const titleSpan = document.createElement('span');
        titleSpan.textContent = `${p.name}方輿紀要（封域卷${p.overview_vol || '—'}・${matched.length}件${filterOn ? `／全${p.states.length}件` : ''}）`;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'fu-list-prov-filter';
        btn.textContent = '絞り込み';
        btn.addEventListener('click', () => setProvince(pi));
        hdr.appendChild(titleSpan);
        hdr.appendChild(btn);
        box.appendChild(hdr);
        matched.forEach(({ fu, fi }) => box.appendChild(createFuListItem(pi, fi, fu)));
      });

      if (!box.children.length) {
        const empty = document.createElement('p');
        empty.className = 'muted-note';
        empty.textContent = `「${sideFilterLabel()}」に該当する府州はありません。「すべて」で全件表示できます。`;
        box.appendChild(empty);
      }
      updateSideListHeading(shownTotal, entries.length);
      $('lbl-active-prov').textContent = '全国';
      return;
    }

    const pi = state.activeProv;
    const p = RG.provinces[pi];
    const nU = p.states.length;
    const nZ = p.states.reduce((a, s) => a + (s.sub_prefectures ? s.sub_prefectures.length : 0), 0);
    const nC = p.states.reduce((a, s) => a + (s.counties ? s.counties.length : 0), 0);
    const nW = p.states.reduce((a, s) => a + (s.garrisons ? s.garrisons.length : 0), 0);
    const nJW = p.states.reduce((a, s) => a + (s.jimi_wei ? s.jimi_wei.length : 0), 0);

    $('dynasty-title').textContent = p.name + '方輿紀要';
    $('dynasty-span').textContent = `封域卷${p.overview_vol || '—'}`;
    $('dynasty-seat').textContent = `${nU}ユニット・${nZ}屬州・${nC}屬縣` + (nW ? `・${nW}衛所` : '') + (nJW ? `・${nJW}羈縻衛` : '');

    $('dynasty-summary').textContent =
      `${p.ja || ''} 網目ポリゴン種別：${(p.boundary_meta && p.boundary_meta.label) || '仮領域（治所凸包）'}。`;

    const matched = [];
    p.states.forEach((fu, fi) => { if (sideFilterMatches(p.name, fu)) matched.push({ fu, fi }); });
    matched.forEach(({ fu, fi }) => box.appendChild(createFuListItem(pi, fi, fu)));
    if (!matched.length) {
      const empty = document.createElement('p');
      empty.className = 'muted-note';
      empty.textContent = `この部に「${sideFilterLabel()}」に該当する府州はありません。「すべて」で全件表示できます。`;
      box.appendChild(empty);
    }
    updateSideListHeading(matched.length, p.states.length);
    $('lbl-active-prov').textContent = p.name;
  }

  /* ---------- Build structured detail HTML (shared by floating card & sidebar slot) ---------- */
  function buildDetailContent(p, fu) {
    const frag = document.createDocumentFragment();

    // 0. Selected county highlight card (when clicked from county points layer)
    if (state.selectedCounty && state.selectedCounty.fu === fu.name && state.selectedCounty.province === p.name) {
      const sc = state.selectedCounty;
      const box = document.createElement('div');
      box.className = 'county-highlight-box' + (sc.needs_verification ? ' is-warn' : '');
      const statusBadge = sc.coords_verified
        ? '<span class="badge-ok">coords_verified</span>'
        : '<span class="badge-warn">needs_verification</span>';
      box.innerHTML =
        `<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:2px;">` +
          `<strong>属県：${esc(sc.name)}${sc.parent_zhou ? `（${esc(sc.parent_zhou)}配下）` : '（府直轄）'}</strong>` +
          statusBadge +
        `</div>` +
        `<div>現代比定：${esc(sc.modern_label || '未確認')}${sc.wikidata_qid ? ` (<code>${esc(sc.wikidata_qid)}</code>)` : ''}</div>` +
        `<div>根拠：${esc(sc.coord_basis)}${sc.rel_raw ? ` ／ 原文：${esc(sc.rel_raw)}` : ''}</div>` +
        (sc.verification_note ? `<div>⚠ ${esc(sc.verification_note)}</div>` : '');
      frag.appendChild(box);
    }

    // 0.2 座標未登録ユニットの明示バナー（地図上非表示であることを分かりやすく表示）
    if (fu.lng == null || fu.lat == null) {
      const uv = document.createElement('div');
      uv.className = 'coord-unverif-banner';
      uv.innerHTML = '<strong>座標未登録（地図上は非表示）</strong>：明代治所の比定座標が未確定のため推測配置を行わず、一覧・検索からのみ参照可能としています。';
      frag.appendChild(uv);
    }

    // 0.5 タブ切替：形勢・戦史 ／ 考証（四至・管轄・Wikisource原文）
    const sgKey = `${p.name}|${fu.name}`;
    const xsh = (SG && SG.xingshi) ? SG.xingshi[sgKey] : null;
    const curTab = state.detailTab || (xsh ? 'xingshi' : 'kaozheng');
    const tabBar = document.createElement('div');
    tabBar.className = 'detail-tabs';
    tabBar.setAttribute('role', 'tablist');
    [
      { id: 'xingshi', label: xsh ? '形勢・戦史' : '形勢・戦史（形勢論なし）' },
      { id: 'kaozheng', label: '考証（四至・管轄・原文）' },
    ].forEach((t) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'detail-tab' + (curTab === t.id ? ' is-active' : '') + (t.id === 'xingshi' && !xsh ? ' is-no-xingshi' : '');
      b.textContent = t.label;
      b.setAttribute('role', 'tab');
      b.setAttribute('aria-selected', String(curTab === t.id));
      b.addEventListener('click', () => {
        if (curTab === t.id) return;
        state.detailTab = t.id;
        renderFuCard();
      });
      tabBar.appendChild(b);
    });
    frag.appendChild(tabBar);

    if (curTab === 'xingshi') {
      frag.appendChild(buildStrategyDetail(p, fu, xsh, sgKey));
      return frag;
    }

    // 1. Capital distances (京師・南京・布政司)
    const capTitle = document.createElement('div');
    capTitle.className = 'fu-sec-title';
    capTitle.innerHTML = '<span>京師・南京・布政司里程（原文照合）</span>';
    frag.appendChild(capTitle);

    const capGrid = document.createElement('div');
    capGrid.className = 'cap-grid';
    const cd = fu.capital_distances || {};
    [
      { key: 'to_jingshi', label: '至京師（北京）', full: false },
      { key: 'to_nanjing', label: '至南京（應天府）', full: false },
      { key: 'to_buzhengsi', label: '至布政司', full: true },
    ].forEach(({ key, label, full }) => {
      const rec = cd[key];
      const cell = document.createElement('div');
      cell.className = 'cap-card' + (full ? ' is-full' : '');
      let valHtml = '';
      if (!rec || rec.status === '未確認') {
        valHtml = '<span class="muted-note">未確認（原文未記載）</span>';
      } else if (rec.status === 'self_capital') {
        valHtml = `<strong>都城所在地</strong>`;
      } else if (rec.distance_value != null) {
        valHtml = `${rec.distance_value.toLocaleString()} ${esc(rec.unit || '里')}${rec.is_approx ? '（餘）' : ''}`;
      } else {
        valHtml = `<span class="badge-unverif">${esc(rec.flag || rec.status || '未確認')}</span>`;
      }
      let extra = '';
      if (rec && rec.raw_clause) {
        extra += `<div class="cap-card-raw">原文：${esc(rec.raw_clause)}</div>`;
      }
      if (rec && rec.flag && rec.flag !== '原文未記載') {
        extra += `<div class="cap-card-flag">⚠ ${esc(rec.flag)}${rec.flag_note ? '：' + esc(rec.flag_note) : ''}</div>`;
      }
      if (rec && rec.status === 'self_capital' && rec.flag_note) {
        extra += `<div class="cap-card-raw">${esc(rec.flag_note)}</div>`;
      }
      cell.innerHTML = `<div class="cap-card-label">${esc(label)}</div><div class="cap-card-val">${valHtml}</div>${extra}`;
      capGrid.appendChild(cell);
    });
    frag.appendChild(capGrid);

    // 2. 四至・隅角 table
    const szTitle = document.createElement('div');
    szTitle.className = 'fu-sec-title';
    const szBadge =
      fu.sizhi_status === 'verified' ? `<span class="badge-ok">照合済 ${fu.sizhi.length}方位</span>` :
      fu.sizhi_status === 'partial_no_distance' ? `<span class="badge-warn">至先のみ（里数なし）</span>` :
      fu.sizhi_status === 'partial' ? `<span class="badge-warn">一部未確認</span>` :
      `<span class="badge-unverif">未確認</span>`;
    szTitle.innerHTML = `<span>四至・隅角</span>${szBadge}`;
    frag.appendChild(szTitle);

    if (fu.sizhi && fu.sizhi.length) {
      const tbl = document.createElement('table');
      tbl.className = 'sizhi-table';
      tbl.innerHTML = '<thead><tr><th>方角</th><th>至先</th><th>正規化里程</th><th>原文表記</th></tr></thead>';
      const tb = document.createElement('tbody');
      fu.sizhi.forEach((s) => {
        const tr = document.createElement('tr');
        const distTxt = s.distance_value != null
          ? `${s.distance_value.toLocaleString()} ${s.unit || '里'}${s.is_approx ? '餘' : ''}`
          : `<span class="badge-unverif">${esc(s.parse_status || '未確認')}</span>`;
        const destTxt = (s.destination || '—') + (s.route_note ? `（${s.route_note}）` : '');
        const mutHtml = s.mutual_note ? `<div class="sizhi-mutual-note">※ ${esc(s.mutual_note)}</div>` : '';
        tr.innerHTML =
          `<td class="sizhi-dir">${esc(s.direction)}</td>` +
          `<td>${esc(destTxt)}</td>` +
          `<td class="sizhi-dist">${distTxt}</td>` +
          `<td class="sizhi-raw-cell">${esc(s.raw_clause)}${mutHtml}</td>`;
        tb.appendChild(tr);
      });
      tbl.appendChild(tb);
      frag.appendChild(tbl);
    } else {
      const pEmpty = document.createElement('p');
      pEmpty.className = 'muted-note';
      pEmpty.textContent = '四至八到：未確認（Wikisource該当巻に独立した四至記述を確認できず）。';
      frag.appendChild(pEmpty);
    }

    // 3. Subdivisions strictly separated
    // 3a) 所屬縣
    const cv = fu.count_verification || {};
    const cvBadge =
      cv.status === 'matched' ? '<span class="badge-ok">封域注記と一致</span>' :
      cv.status === 'mismatch' ? `<span class="badge-warn" title="${esc(cv.note || '')}">記載差あり</span>` :
      '<span class="badge-unverif">記載数未確認</span>';

    const cTitle = document.createElement('div');
    cTitle.className = 'fu-sec-title';
    cTitle.innerHTML = `<span>所屬縣（${(fu.counties || []).length}）</span>${cvBadge}`;
    frag.appendChild(cTitle);

    if (cv.status === 'mismatch' && cv.note) {
      const noteP = document.createElement('p');
      noteP.className = 'cap-card-flag';
      noteP.style.margin = '2px 0 4px';
      noteP.textContent = `⚠ 封域注記（${(fu.declared_counts && fu.declared_counts.raw) || ''}）との差異：${cv.note}`;
      frag.appendChild(noteP);
    }
    if (fu.counties && fu.counties.length) {
      const wrap = document.createElement('div');
      wrap.className = 'fu-tag-list';
      fu.counties.forEach((c) => {
        const tag = document.createElement('span');
        tag.className = 'tag-county' + (c.is_fuguo ? ' is-fuguo' : '');
        let sub = '';
        if (c.is_fuguo) sub += '附郭';
        if (c.parent_zhou) sub += (sub ? '・' : '') + c.parent_zhou;
        tag.innerHTML = esc(c.name) + (sub ? `<span class="tag-subnote">(${esc(sub)})</span>` : '');
        if (c.note) tag.title = c.note;
        wrap.appendChild(tag);
      });
      frag.appendChild(wrap);
    } else {
      const m = document.createElement('p');
      m.className = 'muted-note';
      const cv = fu.count_verification || {};
      const declRaw = fu.declared_counts && fu.declared_counts.raw;
      if (cv.note === '封域注記に州縣数の明記なし' || cv.note === '封域注記に州縣・衛所・土司数の明記なし') {
        m.textContent = '（屬縣なし／封域注記に州縣・衛所・土司數の明記なし。缺落・省略の可能性あり）';
      } else if (declRaw) {
        m.textContent = `（屬縣なし／封域注記「${declRaw}」）`;
      } else {
        m.textContent = '（屬縣なし）';
      }
      frag.appendChild(m);
    }

    // 3b) 屬州
    if (fu.sub_prefectures && fu.sub_prefectures.length) {
      const zTitle = document.createElement('div');
      zTitle.className = 'fu-sec-title';
      zTitle.innerHTML = `<span>屬州（${fu.sub_prefectures.length}）※屬縣とは別集計</span>`;
      frag.appendChild(zTitle);
      const wrap = document.createElement('div');
      wrap.className = 'fu-tag-list';
      fu.sub_prefectures.forEach((z) => {
        const tag = document.createElement('span');
        tag.className = 'tag-zhou';
        const sub = z.counties && z.counties.length ? `領縣${z.counties.length}` : (z.jimi_tusi && z.jimi_tusi.length ? `土司${z.jimi_tusi.length}` : (z.detail ? '原典四至あり' : ''));
        tag.innerHTML = esc(z.name) + (sub ? `<span class="tag-subnote">(${esc(sub)})</span>` : '');
        if (z.note) tag.title = z.note;
        wrap.appendChild(tag);
      });
      frag.appendChild(wrap);
      fu.sub_prefectures.forEach((z) => {
        const d = z.detail;
        if (!d) return;
        const dp = document.createElement('p');
        dp.className = 'muted-note';
        const parts = [];
        if (d.sizhi_raw) parts.push(`四至原文（卷${d.vol || d.sizhi_source_vol || '—'}）：「${d.sizhi_raw}」`);
        if (d.coord_meta && d.coord_meta.modern_place) parts.push(`比定地：${d.coord_meta.modern_place}`);
        if (d.sizhi_status) parts.push(`四至照合：${d.sizhi_status === 'verified' ? '照合済' : d.sizhi_status}`);
        dp.textContent = `${z.name}：${parts.join('／')}`;
        frag.appendChild(dp);
        if (z.note) {
          const np = document.createElement('p');
          np.className = 'muted-note';
          np.textContent = `（${z.note}）`;
          frag.appendChild(np);
        }
      });
    }

    // 3c) 衛所
    if (fu.garrisons && fu.garrisons.length) {
      const wTitle = document.createElement('div');
      wTitle.className = 'fu-sec-title';
      wTitle.innerHTML = `<span>衛所（${fu.garrisons.length}）※屬縣とは別集計</span>`;
      frag.appendChild(wTitle);
      const wrap = document.createElement('div');
      wrap.className = 'fu-tag-list';
      fu.garrisons.forEach((w) => {
        const tag = document.createElement('span');
        tag.className = 'tag-wei';
        tag.textContent = w.name;
        if (w.note) tag.title = w.note;
        wrap.appendChild(tag);
      });
      frag.appendChild(wrap);
      if (fu.garrison_source_note) {
        const sn = document.createElement('p');
        sn.className = 'muted-note';
        sn.textContent = `（${fu.garrison_source_note}）`;
        frag.appendChild(sn);
      }
    }

    // 3c-2) 舊衛・廢所（現役集計外）
    if (fu.former_garrisons && fu.former_garrisons.length) {
      const fTitle = document.createElement('div');
      fTitle.className = 'fu-sec-title';
      fTitle.innerHTML = `<span>舊・廢衛所（${fu.former_garrisons.length}）※現役集計外</span>`;
      frag.appendChild(fTitle);
      const fWrap = document.createElement('div');
      fWrap.className = 'fu-tag-list';
      fu.former_garrisons.forEach((w) => {
        const tag = document.createElement('span');
        tag.className = 'tag-wei';
        tag.style.opacity = '0.68';
        tag.textContent = w.name;
        if (w.note) tag.title = w.note;
        fWrap.appendChild(tag);
      });
      frag.appendChild(fWrap);
    }

    // 3d) 羈縻衛（行都司の羈縻衛。土司とは別集計）
    if (fu.jimi_wei && fu.jimi_wei.length) {
      const jwTitle = document.createElement('div');
      jwTitle.className = 'fu-sec-title';
      jwTitle.innerHTML = `<span>羈縻衛（${fu.jimi_wei.length}）※屬縣・土司とは別集計</span>`;
      frag.appendChild(jwTitle);
      const jwWrap = document.createElement('div');
      jwWrap.className = 'fu-tag-list';
      fu.jimi_wei.forEach((w) => {
        const tag = document.createElement('span');
        tag.className = 'tag-tusi';
        tag.textContent = w.name;
        if (w.note) tag.title = w.note;
        jwWrap.appendChild(tag);
      });
      frag.appendChild(jwWrap);
    }

    // 3e) 羈縻・土司
    if (fu.jimi_tusi && fu.jimi_tusi.length) {
      const tTitle = document.createElement('div');
      tTitle.className = 'fu-sec-title';
      tTitle.innerHTML = `<span>羈縻・土司（${fu.jimi_tusi.length}）※屬縣とは別集計</span>`;
      frag.appendChild(tTitle);
      const wrap = document.createElement('div');
      wrap.className = 'fu-tag-list';
      fu.jimi_tusi.forEach((t) => {
        const tag = document.createElement('span');
        tag.className = 'tag-tusi';
        tag.textContent = t.name;
        if (t.note) tag.title = t.note;
        wrap.appendChild(tag);
      });
      frag.appendChild(wrap);
    }

    // 4. Coordinate & boundary metadata
    const cm = fu.coord_meta || {};
    const mTitle = document.createElement('div');
    mTitle.className = 'fu-sec-title';
    mTitle.innerHTML = `<span>座標・境界ポリゴン信頼度</span>` +
      (cm.confidence === 'unverified' ? '<span class="badge-unverif">座標未確認</span>' :
       cm.needs_verification ? '<span class="badge-warn">要考証</span>' :
       '<span class="badge-ok">現代比定地（概略）</span>');
    frag.appendChild(mTitle);

    const mBox = document.createElement('div');
    mBox.className = 'meta-box' + (cm.needs_verification ? ' is-warn' : '');
    const coordStr = (fu.lng != null && fu.lat != null)
      ? `${fu.lat.toFixed(2)}°N, ${fu.lng.toFixed(2)}°E（${esc(cm.basis || '現代比定地（概略）')}）`
      : '未確認（推測配置なし）';
    const polyStr = fu.sizhi_polygon_meta
      ? esc(fu.sizhi_polygon_meta.label)
      : '未生成（検証済み四至里程が3方位未満または座標未確認）';
    mBox.innerHTML =
      `<div class="meta-row"><span class="meta-key">現代比定地</span><span class="meta-val">${esc(cm.modern_place || '未確認')}</span></div>` +
      `<div class="meta-row"><span class="meta-key">経緯度</span><span class="meta-val">${coordStr}</span></div>` +
      (cm.shift_note ? `<div class="meta-row"><span class="meta-key">乖離・考証</span><span class="meta-val">${esc(cm.shift_note)}</span></div>` : '') +
      `<div class="meta-row"><span class="meta-key">部網目</span><span class="meta-val">${esc((p.boundary_meta && p.boundary_meta.label) || '仮領域（自動生成・非外部史料）')}</span></div>` +
      `<div class="meta-row"><span class="meta-key">四至ポリゴン</span><span class="meta-val">${polyStr}</span></div>`;
    frag.appendChild(mBox);

    // 5. Wikisource raw text (collapsible)
    if (fu.sizhi_raw) {
      const oTitle = document.createElement('div');
      oTitle.className = 'fu-sec-title';
      oTitle.innerHTML = `<span>Wikisource 漢文原文（卷${esc(fu.sizhi_source_vol || fu.vol || '—')}）</span>`;
      frag.appendChild(oTitle);
      const det = document.createElement('details');
      det.className = 'fu-orig';
      det.open = false;
      const sum = document.createElement('summary');
      sum.textContent = '冒頭四至・里程の原文を表示';
      const pre = document.createElement('p');
      pre.className = 'fu-orig-text';
      pre.textContent = fu.sizhi_raw;
      det.appendChild(sum);
      det.appendChild(pre);
      frag.appendChild(det);
    }

    // 6. Verified Wikisource link (uses exact URL from TOC, never guessed numToZh!)
    if (fu.wikisource_url) {
      const a = document.createElement('a');
      a.className = 'fu-vol-link';
      a.href = fu.wikisource_url;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      a.textContent = `→ Wikisource ${fu.wikisource_page || ('卷' + (fu.vol_zh || fu.vol))} を開く ↗`;
      frag.appendChild(a);
    }

    return frag;
  }

  /* ---------- Smart popup placement (never hides selected seat or search bar) ---------- */
  function positionFloatingCard(fu) {
    const card = $('fu-card');
    if (!fu || shouldDockInSidebar()) return;

    const frame = $('viewport-frame');
    const rect = frame.getBoundingClientRect();
    let side = 'right';

    if (fu.lng != null && fu.lat != null && rect.width > 0) {
      const [vx, vy] = state.proj.toXY(fu.lng, fu.lat);
      const sx = vx * camera.k + camera.x;
      // Place popup on the OPPOSITE horizontal side from the selected point
      side = sx > 500 ? 'left' : 'right';

      // Gently pan camera if selected point would sit behind the popup
      const cardSvgW = Math.min(375, rect.width - 24) * (1000 / Math.max(rect.width, 1));
      const safeMin = side === 'left' ? cardSvgW + 45 : 40;
      const safeMax = side === 'right' ? 1000 - cardSvgW - 45 : 960;
      let dx = 0;
      if (sx < safeMin) dx = safeMin - sx;
      else if (sx > safeMax) dx = safeMax - sx;
      if (Math.abs(dx) > 4) {
        camera.x += dx;
        applyCamera();
      }
      // Check vertical bounds softly
      const sy = vy * camera.k + camera.y;
      if (sy < 90) {
        camera.y += (90 - sy);
        applyCamera();
      } else if (sy > 650) {
        camera.y += (650 - sy);
        applyCamera();
      }
    }

    card.classList.toggle('dock-left', side === 'left');
    card.classList.toggle('dock-right', side === 'right');
  }

  function renderFuCard() {
    const card = $('fu-card');
    const slot = $('sidebar-fu-slot');
    const sel = getSelectedEntry();

    if (!sel) {
      card.classList.add('is-hidden');
      slot.classList.add('is-hidden');
      slot.innerHTML = '';
      renderSizhiPolygon(null);
      renderSizhiVectors(null, null);
      if (state.chgisData) renderChgisLayer();
      layoutStrategyOverlays();
      return;
    }

    const p = sel.prov;
    const fu = sel.fu;

    renderSizhiPolygon(fu);
    renderSizhiVectors(fu, p.name);
    if (state.chgisData) renderChgisLayer();

    const kickerTxt = `${p.name}方輿紀要 · ${formatVolTag(fu)} · 府治考証`;
    const bodyFrag = buildDetailContent(p, fu);

    if (shouldDockInSidebar()) {
      card.classList.add('is-hidden');
      slot.classList.remove('is-hidden');
      slot.innerHTML = '';

      const hdr = document.createElement('div');
      hdr.className = 'fu-card-header';
      hdr.innerHTML =
        `<div class="fu-card-head-text">` +
          `<div class="fu-card-kicker">${esc(kickerTxt)}</div>` +
          `<div class="fu-card-title-row">` +
            `<span class="fu-card-title">${esc(fu.name)}</span>` +
            `<span class="unit-type-badge">${esc(fu.unit_type || '府')}</span>` +
          `</div>` +
        `</div>` +
        `<div class="fu-card-actions">` +
          (!isNarrow() ? '<button id="act-undock-card" class="card-dock-btn" type="button">地図上に戻す</button>' : '') +
          '<button id="act-close-slot" class="icon-close" type="button" title="閉じる">✕</button>' +
        `</div>`;
      slot.appendChild(hdr);
      const bodyWrap = document.createElement('div');
      bodyWrap.className = 'fu-card-body';
      bodyWrap.appendChild(bodyFrag);
      slot.appendChild(bodyWrap);

      const ubtn = $('act-undock-card');
      if (ubtn) ubtn.addEventListener('click', () => { state.dockInSidebar = false; renderFuCard(); });
      $('act-close-slot').addEventListener('click', () => {
        state.selectedFu = null;
        state.selectedCounty = null;
        highlightActiveProvinceRegion();
        renderFus();
        renderCounties();
        renderSidebar();
        renderFuCard();
      });
      slot.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    } else {
      slot.classList.add('is-hidden');
      slot.innerHTML = '';
      card.classList.remove('is-hidden');
      $('fu-card-kicker').textContent = kickerTxt;
      $('fu-card-title').textContent = fu.name;
      $('fu-card-type').textContent = fu.unit_type || '府';
      const body = $('fu-card-body');
      body.innerHTML = '';
      body.appendChild(bodyFrag);
      positionFloatingCard(fu);
    }
    layoutStrategyOverlays();
  }

  function selectFu(pi, fi, keepCounty) {
    if (!keepCounty) state.selectedCounty = null;
    state.selectedFu = { pi, fi };
    highlightActiveProvinceRegion();
    renderFus();
    renderCounties();
    renderSidebar();
    renderFuCard();
  }

  /* ================================================================
   * 形勢・戦史（顧祖禹の形勢論・古戦場／関隘マーカー・戦役ルート）
   * ================================================================ */
  function sgEraById(id) {
    return (SG && SG.eras) ? SG.eras.find((e) => e.id === id) : null;
  }
  function sgEraColor(id) {
    const e = sgEraById(id);
    return (e && e.color) || '#7a3b2a';
  }
  function sgSubEraById(id) {
    if (!SG || !SG.eras || !id) return null;
    for (let i = 0; i < SG.eras.length; i++) {
      const e = SG.eras[i];
      const se = (e.subEras || []).find((x) => x.id === id);
      if (se) return { id: se.id, label: se.label, span: se.span, eraId: e.id };
    }
    return null;
  }
  function sgSiteEraId(site) {
    if (!site) return null;
    const sub = site.subEra ? sgSubEraById(site.subEra) : null;
    if (sub) return sub.eraId;
    return (site.eras && site.eras[0]) || null;
  }
  function sgCampaignById(id) {
    return (SG && SG.campaigns) ? SG.campaigns.find((c) => c.id === id) : null;
  }
  function sgSiteById(id) {
    return (SG && SG.sites) ? SG.sites.find((s) => s.id === id) : null;
  }
  function sgStateLabel(key) {
    const parts = String(key || '').split('|');
    return parts.length === 2 ? `${parts[0]}・${parts[1]}` : String(key || '');
  }
  function sgYearLabel(y) {
    if (y == null || !isFinite(y)) return '—';
    return y < 0 ? `前${Math.abs(y)}年` : `${y}年`;
  }
  function sgCampaignSpanLabel(camp) {
    if (!camp) return '—';
    const a = camp.startYear, b = camp.endYear;
    if (a == null || b == null || !isFinite(a) || !isFinite(b)) return camp.years || '—';
    return a === b ? sgYearLabel(a) : `${sgYearLabel(a)}–${sgYearLabel(b)}`;
  }
  function sgEraBadgeHtml(era, withSpan) {
    if (!era) return '';
    return `<span class="sg-era-badge" style="--era-color:${esc(era.color || '#7a3b2a')}">${esc(era.label)}${withSpan && era.span ? `（${esc(era.span)}）` : ''}</span>`;
  }
  function sgSubEraBadgeHtml(id) {
    const se = sgSubEraById(id);
    if (!se) return '';
    const e = sgEraById(se.eraId);
    return `<span class="sg-sub-badge" style="--era-color:${esc((e && e.color) || '#7a3b2a')}" title="子区分：${esc(se.label)}${se.span ? `（${esc(se.span)}）` : ''}">${esc(se.label)}</span>`;
  }
  function sgSiteFactsHtml(site) {
    const sub = sgSubEraById(site.subEra);
    const yearTxt = esc(sgYearLabel(site.year)) +
      (sub ? ` <span class="sg-fact-sub">（${esc(sub.label)}${sub.span ? ' ' + esc(sub.span) : ''}）</span>` : '');
    const rows = [
      ['年', yearTxt],
      ['対戦勢力', esc(site.sides || '—')],
      ['結果', esc(site.outcome || '—')],
      ['位置確度', esc(site.confidence || '—') + (site.local ? ' <span class="sg-local-badge">局地戦・史跡</span>' : ' <span class="sg-major-badge">戦役構成地点</span>')],
    ];
    return `<dl class="sg-facts">` + rows.map((r) => `<div class="sg-fact"><dt>${r[0]}</dt><dd>${r[1]}</dd></div>`).join('') + `</dl>`;
  }
  function sgSiteSourceHtml(site) {
    const src = site.source || {};
    const volTxt = src.vol != null ? `卷${src.vol}` : '卷不明';
    const stateTxt = src.state ? `・${sgStateLabel(src.state)}` : '';
    return `<div class="sg-source">` +
      `<span class="sg-note-label">原典抜粋（『讀史方輿紀要』${esc(volTxt)}${esc(stateTxt)}）</span>` +
      (src.excerpt ? `<blockquote class="sg-source-quote">${esc(src.excerpt)}</blockquote>` : '') +
      `<span class="sg-source-note">※ 史跡は紀要に記載がある地点のみを収録し、原典抜粋は『讀史方輿紀要』本文（Wikisource 原文と部分一致を検証）。年・対戦勢力・結果・位置には正史等による補完を含みます。</span>` +
    `</div>`;
  }
  function sgBattleLinksHtml(ids) {
    return (ids || []).map((id) => {
      const s = sgSiteById(id);
      if (!s) return '';
      const k = SG_KIND[s.kind] || { label: s.kind };
      return `<button type="button" class="sg-battle-link sg-bl-${esc(s.kind)}" data-sg-site="${esc(s.id)}" title="${esc(sgYearLabel(s.year))}・${esc(s.sides || '')}・${esc(s.outcome || '')}">` +
        `<span class="sg-bl-name">${esc(s.name)}</span>` +
        `<span class="sg-bl-meta">${esc(sgYearLabel(s.year))}・${s.local ? '局地戦' : esc(k.label)}</span>` +
      `</button>`;
    }).join('');
  }
  function sgCampaignRouteNoteHtml(camp) {
    if (!camp) return '';
    return `<div class="sg-note sg-note-basis"><span class="sg-note-label">ルート根拠：${esc(camp.routeBasis || '未設定')}</span><p>${esc(camp.routeNote || '')}</p></div>`;
  }
  function sgCampaignPhasesHtml(camp) {
    const phases = camp.phases || [];
    if (!phases.length) return '';
    return `<ol class="sg-phase-list">` + phases.map((ph) =>
      `<li class="sg-phase-item">` +
        `<div class="sg-phase-head"><span class="sg-phase-dot"></span><strong class="sg-phase-name">${esc(ph.name || '')}</strong><span class="sg-phase-year">${esc(sgYearLabel(ph.year))}</span></div>` +
        `<p class="sg-phase-note">${esc(ph.note || '')}</p>` +
        `<div class="sg-phase-battles">${sgBattleLinksHtml(ph.battle_ids)}</div>` +
      `</li>`).join('') + `</ol>`;
  }
  function sgKindLabel(site) {
    const k = SG_KIND[site.kind] || { label: site.kind };
    return site.local ? `局地戦・${k.label}` : `戦役構成地点・${k.label}`;
  }

  /* 時代フィルター・選択中戦役から「該当府州」キー集合を作る */
  function getStrategyHighlightKeys() {
    const out = new Set();
    if (!SG) return out;
    const era = state.strategy.era;
    const camp = sgCampaignById(state.strategy.campaignId);
    if (camp) {
      // 戦役選択時は、選択戦役の関連府州のみをハイライトする
      (camp.states || []).forEach((k) => out.add(k));
    } else if (era !== ALL_ERA) {
      SG.sites.forEach((s) => { if ((s.eras || []).indexOf(era) !== -1) out.add(s.state); });
      SG.campaigns.forEach((c) => { if (c.era === era) (c.states || []).forEach((k) => out.add(k)); });
    }
    // 選択中の史跡が属する府州もハイライト対象に含める
    const fs = sgSiteById(state.strategy.focusSiteId);
    if (fs) out.add(fs.state);
    return out;
  }

  function updateStrategyPanelVisibility() {
    const panel = $('sg-campaign-panel');
    if (panel) {
      const show = Boolean(SG && state.layers.battleSites &&
        (state.strategy.campaignId || state.strategy.era !== ALL_ERA));
      panel.classList.toggle('is-hidden', !show);
    }
    const card = $('sg-site-card');
    if (card) card.classList.toggle('is-hidden', !(SG && state.layers.battleSites && state.strategy.focusSiteId));
    layoutStrategyOverlays();
  }

  /* ---------- 右パネル：戦役選択時に自動で切り替わる簡易解説カード ---------- */
  function renderStrategyBrief() {
    const el = $('sg-side-brief');
    if (!el) return;
    const camp = (SG && state.layers.battleSites) ? sgCampaignById(state.strategy.campaignId) : null;
    if (!camp) {
      el.classList.add('is-hidden');
      el.classList.remove('is-enter');
      el.innerHTML = '';
      el.removeAttribute('data-campaign-id');
      delete el.dataset.renderedCampaign;
      return;
    }
    const era = sgEraById(camp.era);
    el.innerHTML =
      `<div class="sg-brief-head">` +
        `<div class="sg-brief-head-main">` +
          `<span class="sg-brief-kicker"><span class="sg-brief-now">現在選択中</span>戦役の簡易解説</span>` +
          `<strong class="sg-brief-title">${esc(camp.name)}</strong>` +
        `</div>` +
        `<span class="sg-brief-badges">${sgEraBadgeHtml(era, false)}${sgSubEraBadgeHtml(camp.subEra)}</span>` +
      `</div>` +
      `<dl class="sg-brief-list">` +
        `<div class="sg-brief-row"><dt>年</dt><dd><strong>${esc(camp.years || '—')}</strong>${era ? `<span class="sg-brief-era-span">（${esc(era.span)}）</span>` : ''}</dd></div>` +
        `<div class="sg-brief-row"><dt>背景</dt><dd>${esc(camp.summary || '')}</dd></div>` +
        `<div class="sg-brief-row sg-brief-water"><dt>地理的要因</dt><dd>${esc(camp.water || '')}</dd></div>` +
        `<div class="sg-brief-row sg-brief-lesson"><dt>勝敗の分かれ目</dt><dd>${esc(camp.lesson || '')}</dd></div>` +
        `<div class="sg-brief-row sg-brief-basis"><dt>ルート根拠</dt><dd>${esc(camp.routeBasis || '—')}</dd></div>` +
      `</dl>` +
      `<div class="sg-brief-foot">` +
        `<span>地図に選択戦役のルートと関連史跡を表示中（同時代の他戦役は薄い背景）</span>` +
        `<button type="button" class="sg-brief-clear" data-sg-clear-campaign="1" title="戦役の選択と進軍ルートを解除">× 戦役表示を解除</button>` +
      `</div>`;
    el.classList.remove('is-hidden');
    el.setAttribute('data-campaign-id', camp.id);
    // 戦役が切り替わったときだけ軽いフェードインを再生
    if (el.dataset.renderedCampaign !== camp.id) {
      el.dataset.renderedCampaign = camp.id;
      el.classList.remove('is-enter');
      void el.offsetWidth;
      el.classList.add('is-enter');
    }
  }

  /* 右パネル内で簡易解説カードが見えない位置にあるとき、自動でそこまでスクロールする */
  function revealStrategyBrief() {
    const aside = $('chronicle-pane');
    const brief = $('sg-side-brief');
    if (!aside || !brief || brief.classList.contains('is-hidden')) return;
    const ar = aside.getBoundingClientRect();
    const br = brief.getBoundingClientRect();
    if (ar.height <= 0 || br.height <= 0) return;
    if (br.top >= ar.top + 4 && br.bottom <= ar.bottom - 4) return;
    const target = Math.max(0, aside.scrollTop + (br.top - ar.top) - 8);
    try {
      aside.scrollTo({ top: target, behavior: SG_REDUCED_MOTION ? 'auto' : 'smooth' });
    } catch (e) {
      aside.scrollTop = target;
    }
  }

  /* 解説パネルの折りたたみ状態を DOM に反映 */
  function applyPanelCollapsedUI() {
    const panel = $('sg-campaign-panel');
    if (!panel) return;
    const collapsed = Boolean(state.strategy.panelCollapsed);
    panel.classList.toggle('is-collapsed', collapsed);
    const btn = $('act-sg-collapse');
    if (btn) {
      btn.textContent = collapsed ? '▾' : '▴';
      btn.setAttribute('aria-expanded', String(!collapsed));
      btn.title = collapsed ? '解説を展開' : '解説を折りたたむ';
    }
  }

  /* 史跡カードのドラッグ位置を #viewport-frame 内に収める */
  function clampSiteCardPosition(left, top) {
    const frame = $('viewport-frame');
    const card = $('sg-site-card');
    if (!frame || !card) return { left: Math.max(0, left), top: Math.max(0, top) };
    const fr = frame.getBoundingClientRect();
    const maxLeft = Math.max(0, fr.width - card.offsetWidth);
    const maxTop = Math.max(0, fr.height - card.offsetHeight);
    return {
      left: Math.max(0, Math.min(maxLeft, left)),
      top: Math.max(0, Math.min(maxTop, top)),
    };
  }

  /* ユーザーがドラッグした位置があれば、自動レイアウトより優先して適用する */
  function applyDraggedSiteCardPosition() {
    const card = $('sg-site-card');
    const pos = state.strategy.siteCardPos;
    if (!card || !pos) return false;
    const c = clampSiteCardPosition(pos.left, pos.top);
    card.style.left = c.left + 'px';
    card.style.top = c.top + 'px';
    card.style.right = 'auto';
    card.style.bottom = 'auto';
    card.style.transform = 'none';
    state.strategy.siteCardPos = c;
    return true;
  }

  /* 地図上のフローティング要素（府州カード・戦役パネル・史跡カード）の重なりを避けて配置する */
  function layoutStrategyOverlays() {
    const frame = $('viewport-frame');
    const panel = $('sg-campaign-panel');
    const siteCard = $('sg-site-card');
    if (!frame || !panel || !siteCard) return;
    const fr = frame.getBoundingClientRect();
    if (fr.width <= 0 || fr.height <= 0) return;
    const FW = fr.width, FH = fr.height;
    const GAP = 10;

    // フローティング中の府州詳細カード（#fu-card）の位置
    const fuCard = $('fu-card');
    let cardRect = null;
    if (fuCard && !fuCard.classList.contains('is-hidden')) {
      const r = fuCard.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        cardRect = { l: r.left - fr.left, t: r.top - fr.top, r: r.right - fr.left, b: r.bottom - fr.top };
      }
    }

    // 上部チップ帯・下部ドック（凡例・操作ヒント・ズーム）を避ける
    let topLimit = 46;
    const chips = frame.querySelector('.cfg-dock');
    if (chips) {
      const cr = chips.getBoundingClientRect();
      if (cr.width > 0 && cr.height > 0) topLimit = Math.max(topLimit, cr.bottom - fr.top + 8);
    }
    let bottomLimit = FH - 12;
    ['canvas-bl-dock', 'canvas-br-dock'].forEach((id) => {
      const d = $(id);
      if (!d) return;
      const r = d.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) bottomLimit = Math.min(bottomLimit, r.top - fr.top - 8);
    });
    if (bottomLimit < FH * 0.45) bottomLimit = FH - 12;

    const panelVisible = !panel.classList.contains('is-hidden');
    const siteVisible = !siteCard.classList.contains('is-hidden');

    // 府州カードを除いた「空きバンド」
    let bandL = 12, bandR = FW - 12;
    if (cardRect) {
      if (cardRect.l <= FW * 0.5) bandL = Math.max(bandL, cardRect.r + GAP);
      else bandR = Math.min(bandR, cardRect.l - GAP);
    }
    const bandW = Math.max(0, bandR - bandL);

    // 狭いバンドで史跡カードや府州カードと重なるときは、解説パネルを自動で折りたたむ
    let collapsedChanged = false;
    const narrowForPanel = Boolean(siteVisible || (cardRect && bandW < 470));
    if (panelVisible && narrowForPanel) {
      if (!state.strategy.panelCollapsed && !state.strategy.autoCollapsed && !state.strategy.userOverride) {
        state.strategy.panelCollapsed = true;
        state.strategy.autoCollapsed = true;
        collapsedChanged = true;
      }
    } else if (!narrowForPanel && (state.strategy.autoCollapsed || state.strategy.userOverride)) {
      if (state.strategy.autoCollapsed) {
        state.strategy.panelCollapsed = false;
        collapsedChanged = true;
      }
      state.strategy.autoCollapsed = false;
      state.strategy.userOverride = false;
    }
    if (collapsedChanged) applyPanelCollapsedUI();

    // 解説パネル
    let panelW = 0, panelExpanded = false;
    if (panelVisible) {
      panelW = Math.max(200, Math.min(312, bandW || 312));
      panelExpanded = !state.strategy.panelCollapsed;
      panel.style.top = topLimit + 'px';
      panel.style.right = 'auto';
      panel.style.left = (bandW > 0 ? bandL : 12) + 'px';
      panel.style.width = panelW + 'px';
      panel.style.maxHeight = Math.max(110, bottomLimit - topLimit) + 'px';
    } else {
      panel.style.top = ''; panel.style.left = ''; panel.style.right = ''; panel.style.width = ''; panel.style.maxHeight = '';
    }

    // 史跡カード（空きバンドの中央・下部ドックの上。パネル展開中はその右側の残り領域へ）
    if (siteVisible) {
      let sbL = bandL, sbR = bandR;
      if (panelExpanded) {
        const nL = bandL + panelW + 10;
        if (bandR - nL >= 220) sbL = nL;
      }
      const sbW = Math.max(0, sbR - sbL);
      const sw = Math.max(200, Math.min(430, sbW || 430));
      const sl = sbW > 0 ? sbL + (sbW - sw) / 2 : (FW - sw) / 2;
      const headerReserve = panelVisible ? 56 : 0;
      siteCard.style.width = sw + 'px';
      siteCard.style.maxHeight = Math.max(130, Math.min(FH * 0.52, bottomLimit - topLimit - headerReserve)) + 'px';
      if (!applyDraggedSiteCardPosition()) {
        siteCard.style.left = sl + 'px';
        siteCard.style.right = 'auto';
        siteCard.style.top = 'auto';
        siteCard.style.transform = 'none';
        siteCard.style.bottom = Math.max(12, FH - bottomLimit) + 'px';
      }
    } else {
      siteCard.style.left = ''; siteCard.style.right = ''; siteCard.style.top = '';
      siteCard.style.transform = ''; siteCard.style.width = ''; siteCard.style.bottom = '';
      siteCard.style.maxHeight = '';
    }
  }

  /* 戦役ドロップダウンを「時代 → 子区分（subEra）」でグループ化し、選択中の時代で絞り込む */
  function populateSgCampaignSelect() {
    const sel = $('sg-campaign-select');
    if (!sel || !SG) return;
    const eraFilter = state.strategy.era;
    const era = eraFilter !== ALL_ERA ? sgEraById(eraFilter) : null;
    sel.innerHTML = '';
    const none = document.createElement('option');
    none.value = '';
    none.textContent = era ? `（${era.label}の戦役を選択）` : '（戦役を選択）';
    sel.appendChild(none);
    SG.eras.forEach((e) => {
      if (eraFilter !== ALL_ERA && e.id !== eraFilter) return;
      const used = new Set();
      (e.subEras || []).forEach((se) => {
        const list = SG.campaigns.filter((c) => c.era === e.id && c.subEra === se.id);
        if (!list.length) return;
        used.add(se.id);
        const og = document.createElement('optgroup');
        og.label = (eraFilter === ALL_ERA ? `${e.label}｜` : '') + `${se.label}（${se.span || ''}）`;
        list.forEach((c) => {
          const op = document.createElement('option');
          op.value = c.id;
          op.textContent = `${c.name}（${c.years || ''}）`;
          og.appendChild(op);
        });
        sel.appendChild(og);
      });
      // 子区分未設定の戦役（将来追加分の保険）
      const rest = SG.campaigns.filter((c) => c.era === e.id && !used.has(c.subEra));
      if (rest.length) {
        const og = document.createElement('optgroup');
        og.label = (eraFilter === ALL_ERA ? `${e.label}｜` : '') + 'その他';
        rest.forEach((c) => {
          const op = document.createElement('option');
          op.value = c.id;
          op.textContent = `${c.name}（${c.years || ''}）`;
          og.appendChild(op);
        });
        sel.appendChild(og);
      }
    });
    sel.value = state.strategy.campaignId || '';
  }

  function syncStrategyControls() {
    const chk = $('chk-layer-strategy');
    if (chk) chk.checked = Boolean(state.layers.battleSites);
    const chips = $('sg-era-chips');
    if (chips) {
      chips.querySelectorAll('.sg-era-chip').forEach((b) => {
        const on = b.getAttribute('data-era') === state.strategy.era;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-pressed', String(on));
      });
    }
    populateSgCampaignSelect();
    // 左上ステータスバーの戦史クイックバッジ
    const quick = $('chip-strategy-toggle');
    if (quick && SG) {
      const on = Boolean(state.layers.battleSites);
      quick.classList.toggle('is-active', on);
      quick.setAttribute('aria-pressed', String(on));
      quick.textContent = `⚔ 戦役 ${SG.campaigns.length}件`;
      quick.title = on
        ? `形勢・戦史レイヤー ON（史跡${SG.sites.length}件・戦役${SG.campaigns.length}件）— クリックでOFF`
        : `形勢・戦史レイヤーをON（史跡${SG.sites.length}件・戦役${SG.campaigns.length}件）— 時代別フィルターと戦役ルートの選択も開きます`;
    }
  }

  function refreshStrategy(opts) {
    if (!SG) return;
    const o = opts || {};
    syncStrategyControls();
    renderStrategySites();
    renderStrategyRoutes(Boolean(o.animate));
    renderStrategyPanel();
    renderStrategySiteCard();
    renderFus();            // 該当府州の光環を更新
    applyLayerVisibility(); // パネル・サイトカードの表示も同期
  }

  /* ---------- 史跡マーカー（古戦場＝剣／関隘＝門／城塞＝城壁／渡河点＝波） ---------- */
  function sgSiteGlyph(parent, kind) {
    const add = (d, extra) => el('path', Object.assign({ d: d, class: 'sg-glyph' }, extra || {}), parent);
    if (kind === 'battlefield') {
      // 交差する二振りの剣
      add('M-5.4 5.6 L5.4 -5.6 M5.4 5.6 L-5.4 -5.6');
      add('M-5.7 2.3 L-2.3 5.7 M5.7 2.3 L2.3 5.7');
    } else if (kind === 'pass') {
      // 関の門（屋根・柱・扉）
      add('M-6.6 -3.0 L0 -6.6 L6.6 -3.0');
      add('M-5.0 -2.2 V5.6 M5.0 -2.2 V5.6');
      add('M-5.0 -0.2 H5.0');
      add('M-1.7 5.6 V2.0 H1.7 V5.6');
    } else if (kind === 'fort') {
      // 城壁（鋸歯状の胸壁）
      add('M-6.0 5.2 V-2.8 H-3.4 V-0.9 H-1.1 V-2.8 H1.1 V-0.9 H3.4 V-2.8 H6.0 V5.2 Z');
    } else if (kind === 'crossing') {
      // 波と渡河の矢印
      add('M-6.2 2.2 Q-3.1 -0.8 0 2.2 T6.2 2.2');
      add('M-6.2 5.2 Q-3.1 2.2 0 5.2 T6.2 5.2');
      add('M0 -6.2 V-1.6 M-2.1 -3.6 L0 -1.4 L2.1 -3.6');
    }
  }

  /* 低倍率時の表示優先度：選択中史跡 ＞ 選択中戦役の関連史跡 ＞ 時代フィルター該当 ＞ 主要史跡（site.priority） ＞ 戦役数・種類・時代数
     （選択中史跡は最優先で描画＝DOM 順で最前面に置き、強調表示が他のマーカーに隠れないようにする） */
  function sgSitePriority(site, camp, era) {
    if (state.strategy.focusSiteId === site.id) return 2000000;
    if (camp && (site.campaigns || []).indexOf(camp.id) !== -1) return 1000000;
    let score = (site.priority || 0) * 1000;
    if (!score) {
      score = (site.campaigns || []).length * 100 + (SG_SITE_KIND_WEIGHT[site.kind] || 10) + (site.eras || []).length * 3;
    }
    if (era !== ALL_ERA && (site.eras || []).indexOf(era) !== -1) score += 200000;
    return score;
  }

  /* 現在の表示モード：all=史跡のみ薄表示 / era=該当時代の史跡＋時代の全戦役を背景破線 / campaign=選択戦役＋同時代を背景 */
  function sgStrategyViewMode() {
    const camp = sgCampaignById(state.strategy.campaignId);
    if (camp) return { mode: 'campaign', camp: camp, era: camp.era, overview: false };
    if (state.strategy.era !== ALL_ERA) return { mode: 'era', camp: null, era: state.strategy.era, overview: false };
    return { mode: 'all', camp: null, era: ALL_ERA, overview: true };
  }

  /* 現在の倍率に応じて、史跡アイコンの縮小と低倍率時の間引きを行う
     （間引きは「すべて」の薄表示時のみ。時代・戦役選択時は該当史跡を全件表示） */
  let sgSiteItems = [];
  function updateStrategySiteVisibility() {
    if (!grpSgSites || !SG) return null;
    const view = sgStrategyViewMode();
    const k = camera.k;
    const rect = svg.getBoundingClientRect();
    const pxPerUnit = ((rect.width > 0 ? rect.width : W) / W) * k;
    const showAll = !view.overview || k >= SG_SITE_ALL_ZOOM;
    const camp = view.camp;
    const showScale = k >= SG_SITE_FULL_SCALE_ZOOM
      ? 1
      : Math.max(SG_SITE_MIN_SCALE, SG_SITE_MIN_SCALE + (k - 0.55) * ((1 - SG_SITE_MIN_SCALE) / (SG_SITE_FULL_SCALE_ZOOM - 0.55)));
    const scaleTxt = showScale.toFixed(3);

    // 優先度の高い史跡から配置し、既に表示したアイコンと近すぎるものは低倍率では間引く
    const ranked = sgSiteItems.slice().sort((a, b) => (b.score - a.score) || (a.id < b.id ? -1 : 1));
    const shown = [];
    const shownIds = new Set();
    ranked.forEach((it) => {
      let visible = showAll || it.id === state.strategy.focusSiteId;
      if (!visible) {
        visible = true;
        for (let i = 0; i < shown.length; i++) {
          const o = shown[i];
          const distPx = Math.hypot(it.x - o.x, it.y - o.y) * pxPerUnit;
          if (distPx < SG_SITE_DECLUTTER_GAP_PX) {
            // 同じ選択中戦役に属する史跡同士は、低倍率でも両方残す（進軍ルートの要点を欠かさない）
            const bothCamp = Boolean(camp && it.inCamp && o.inCamp);
            if (!bothCamp) { visible = false; break; }
          }
        }
      }
      it.el.classList.toggle('is-declutter-hidden', !visible);
      it.el.style.setProperty('--sg-site-scale', scaleTxt);
      if (visible) { shown.push(it); shownIds.add(it.id); }
    });

    const hint = $('key-sg-hint');
    if (hint) {
      const shownN = shownIds.size;
      if (view.mode === 'campaign') {
        const rel = SG.sites.filter((s) => (s.campaigns || []).indexOf(camp.id) !== -1).length;
        const eraN = SG.sites.filter((s) => (s.eras || []).indexOf(camp.era) !== -1).length;
        hint.textContent = `選択戦役：関連史跡${rel}件／同時代${eraN}件（他時代は非表示）`;
        hint.title = `選択中「${camp.name}」の関連史跡 ${rel}件を強調し、同時代の他史跡 ${Math.max(0, eraN - rel)}件を薄く表示。他時代の史跡・ルートは生成しません。`;
      } else if (view.mode === 'era') {
        const e = sgEraById(view.era);
        const eraSites = SG.sites.filter((s) => (s.eras || []).indexOf(view.era) !== -1).length;
        const eraCamps = SG.campaigns.filter((c) => c.era === view.era).length;
        hint.textContent = `${e ? e.label : '選択時代'}：史跡${eraSites}件＋戦役${eraCamps}件（背景破線）`;
        hint.title = `選択中の時代に該当する史跡 ${eraSites}件を表示し、この時代の戦役 ${eraCamps}件を細い破線で背景表示。他時代は生成しません。`;
      } else {
        const total = SG.sites.length;
        hint.textContent = shownN >= total
          ? `すべて：全${total}件を薄く表示（ルートなし）`
          : `すべて：全${total}件中 主要${shownN}件を薄く表示（拡大で全件）`;
        hint.title = '時代・戦役を選ぶと、該当史跡と戦役ルートを表示します。';
      }
    }
    return shownIds;
  }

  function renderStrategySites() {
    if (!grpSgSites || !SG) return;
    grpSgSites.innerHTML = '';
    sgSiteItems = [];
    const view = sgStrategyViewMode();
    const camp = view.camp;
    const era = view.era;
    const focusId = state.strategy.focusSiteId;
    // 非表示の時代に属する史跡は DOM を生成しない
    const visibleSites = SG.sites.filter((site) => view.mode === 'all' || (site.eras || []).indexOf(era) !== -1);
    const scored = visibleSites.map((site) => ({
      site: site,
      inCamp: Boolean(camp && (site.campaigns || []).indexOf(camp.id) !== -1),
      focus: focusId === site.id,
      score: sgSitePriority(site, camp, era),
    }));
    // 優先度の低い順に描画し、重要な史跡を DOM 上でも前面（クリックしやすい位置）に置く
    scored.sort((a, b) => (a.score - b.score) || (a.site.id < b.site.id ? -1 : 1));
    scored.forEach(({ site, inCamp, focus, score }) => {
      const [x, y] = state.proj.toXY(site.lng, site.lat);
      const cls = ['sg-site', 'sg-mk-' + site.kind];
      if (view.overview) cls.push('is-overview');
      else if (camp && !inCamp && !focus) cls.push('is-dim');
      if (inCamp) cls.push('is-campaign');
      if (focus) cls.push('is-focus');
      const kindLabel = sgKindLabel(site);
      const g = el('g', {
        class: cls.join(' '),
        transform: `translate(${x.toFixed(2)},${y.toFixed(2)})`,
        'data-site-id': site.id,
        role: 'button',
        tabindex: '0',
        'aria-label': `${site.name}（${kindLabel}）`,
      }, grpSgSites);
      const geom = el('g', { class: 'inv-scale-geom' }, g);
      if (focus) {
        // 選択中史跡：レーダー状の波紋＋点滅リング＋跳ねる矢印で、多数のマーカーの中でも一目で分かるようにする
        el('circle', { r: 14.5, class: 'sg-focus-ping sg-focus-ping-b' }, geom);
        el('circle', { r: 14.5, class: 'sg-focus-ping sg-focus-ping-a' }, geom);
        el('circle', { r: 14.5, class: 'sg-site-ring' }, geom);
        el('circle', { r: 10.2, class: 'sg-site-bg' }, geom);
        sgSiteGlyph(geom, site.kind);
        const callout = el('g', { class: 'sg-focus-callout', 'aria-hidden': 'true' }, geom);
        const arrow = el('g', { class: 'sg-focus-arrow' }, callout);
        const arrowD = 'M0 -19.5 L10.5 -35 L3.7 -35 L3.7 -50 L-3.7 -50 L-3.7 -35 L-10.5 -35 Z';
        el('path', { class: 'sg-focus-arrow-halo', d: arrowD }, arrow);
        el('path', { class: 'sg-focus-arrow-body', d: arrowD }, arrow);
      } else {
        el('circle', { r: 14.5, class: 'sg-site-ring' }, geom);
        el('circle', { r: 10.2, class: 'sg-site-bg' }, geom);
        sgSiteGlyph(geom, site.kind);
      }
      const tt = el('title', {}, g);
      const eraTxt = (site.eras || []).map((id) => { const e = sgEraById(id); return e ? e.label : id; }).join('・');
      tt.textContent = `${site.name}（${kindLabel}・${sgYearLabel(site.year)}・${eraTxt}）\n${site.title || ''}`;
      g.addEventListener('click', (ev) => { ev.stopPropagation(); openStrategySite(site.id); });
      g.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); ev.stopPropagation(); openStrategySite(site.id); }
      });
      sgSiteItems.push({ id: site.id, x: x, y: y, el: g, score: score, inCamp: inCamp });
    });
    updateStrategySiteVisibility();
  }

  /* ---------- 史跡ポップアップ ---------- */
  function renderStrategySiteCard() {
    const card = $('sg-site-card');
    const site = sgSiteById(state.strategy.focusSiteId);
    if (!card || !site || !SG) {
      if (card) card.classList.add('is-hidden');
      return;
    }
    const kindEl = $('sg-site-kind');
    kindEl.textContent = sgKindLabel(site);
    kindEl.className = 'sg-kind-tag sg-kt-' + site.kind + (site.local ? ' is-local' : '');
    kindEl.title = site.local ? '進軍ルートを持たない局地戦・史跡として登録' : '進軍ルートに関連する史跡';
    $('sg-site-name').textContent = site.name;
    const eraBadges = (site.eras || []).map((id) => sgEraBadgeHtml(sgEraById(id), true)).join('');
    const campBtns = (site.campaigns || []).map((cid) => {
      const c = sgCampaignById(cid);
      if (!c) return '';
      return `<div class="sg-site-camp-row">` +
        `<button type="button" class="sg-link-btn" data-sg-campaign="${esc(c.id)}">▶ ${esc(c.name)} の進軍ルートを再生</button>` +
        `<span class="sg-site-camp-basis">ルート根拠：${esc(c.routeBasis || '—')}（${esc(sgCampaignSpanLabel(c))}）</span>` +
        `<details class="sg-basis-details"><summary>ルート根拠の説明を見る</summary><p>${esc(c.routeNote || '')}</p></details>` +
      `</div>`;
    }).join('');
    const localNote = (!site.campaigns || !site.campaigns.length) && site.local
      ? `<div class="sg-local-note">進軍ルートを持たない局地戦・史跡として登録されています（地点・年・対戦勢力・結果・原典抜粋を表示）。</div>`
      : '';
    const u = unitIndex.get(site.state);
    const body = $('sg-site-card-body');
    body.innerHTML =
      `<div class="sg-site-meta">${eraBadges}${sgSubEraBadgeHtml(site.subEra)}${site.local ? `<span class="sg-local-badge">局地戦・史跡</span>` : `<span class="sg-major-badge">戦役構成地点</span>`}<span class="sg-coord-note">概略比定 ${site.lat.toFixed(2)}°N, ${site.lng.toFixed(2)}°E</span></div>` +
      sgSiteFactsHtml(site) +
      (site.title ? `<div class="sg-site-title">${esc(site.title)}</div>` : '') +
      (site.summary ? `<p class="sg-site-summary">${esc(site.summary)}</p>` : '') +
      `<div class="sg-note sg-note-geo"><span class="sg-note-label">なぜ狙われたか（地理的要因）</span><p>${esc(site.geo || '')}</p></div>` +
      `<div class="sg-note sg-note-result"><span class="sg-note-label">勝敗の分かれ目</span><p>${esc(site.result || '')}</p></div>` +
      sgSiteSourceHtml(site) +
      localNote +
      `<div class="sg-site-foot">` +
        (u ? `<div class="sg-site-state-row"><span class="sg-state-ref">該当府州：${esc(u.prov.name)}・${esc(u.fu.name)}</span>` +
          `<button type="button" class="sg-link-btn sg-link-btn-sub" data-sg-open-state="1">府州の形勢・戦史を見る →</button></div>` : '') +
        (campBtns ? `<div class="sg-btn-row sg-site-camp-list">${campBtns}</div>` : '') +
      `</div>`;
    card.classList.remove('is-hidden');
  }

  function openStrategySite(siteId) {
    const site = sgSiteById(siteId);
    if (!site) return;
    state.strategy.focusSiteId = site.id;
    renderStrategySites();
    renderStrategySiteCard();
    renderFus(); // 該当府州の光環を更新
    updateStrategyPanelVisibility(); // レイアウト確定（狭い地図では解説パネルを自動折りたたみ）
    // 史跡の位置へカメラを寄せる（府州詳細カードは「府州の形勢・戦史を見る」から開く）
    focusPoint(site.lng, site.lat, Math.max(1.8, Math.min(camera.k, 3.0)));
  }

  /* 府州の戦史年表や戦役パネルから史跡へ飛ぶ：レイヤーON・該当時代へ切替・戦役選択は解除して地点を開く */
  function activateStrategySite(siteId) {
    const site = sgSiteById(siteId);
    if (!site || !SG) return;
    const wasOn = Boolean(state.layers.battleSites);
    state.layers.battleSites = true;
    const eraId = sgSiteEraId(site);
    const needEra = Boolean(eraId && state.strategy.era !== eraId);
    if (needEra) {
      state.strategy.era = eraId;
      state.strategy.campaignId = null;
      state.strategy.prevEra = null;
    }
    if (needEra || !wasOn) refreshStrategy({ animate: false });
    openStrategySite(site.id);
  }

  /* 府州の戦史年表から戦役へ飛ぶ：レイヤーONで戦役ルートを再生 */
  function activateStrategyCampaign(campId) {
    if (!sgCampaignById(campId)) return;
    state.layers.battleSites = true;
    setCampaign(campId);
  }

  function closeStrategySiteCard() {
    state.strategy.focusSiteId = null;
    renderStrategySites();
    renderStrategySiteCard();
    renderFus();
    updateStrategyPanelVisibility();
  }

  function selectStateKey(key, lng, lat, targetK) {
    const u = unitIndex.get(key);
    if (!u) return;
    selectFu(u.pi, u.fi);
    const px = lng != null ? lng : u.fu.lng;
    const py = lat != null ? lat : u.fu.lat;
    if (px != null && py != null) focusPoint(px, py, targetK == null ? Math.max(camera.k, 1.9) : targetK);
  }

  /* ---------- 戦役ルート描画（矢印・順次描画アニメーション） ---------- */
  function clearStrategyTimers() {
    state.strategy.timers.forEach((t) => clearTimeout(t));
    state.strategy.timers = [];
  }

  function appendSgArrow(parent, ex, ey, angle, mode, opts) {
    const o = opts || {};
    const g = el('g', {
      class: 'sg-arrow sg-mode-' + mode + (o.static ? ' is-static' : '') + (o.dim ? ' is-dimmed' : ''),
      transform: `translate(${ex.toFixed(2)},${ey.toFixed(2)}) rotate(${angle.toFixed(2)})`,
    }, parent);
    if (!o.static) g.setAttribute('style', `--sg-arrow-delay:${(o.delay || 0).toFixed(2)}s`);
    const geom = el('g', { class: 'inv-scale-geom' }, g);
    el('path', { d: 'M0.5,0 L-9.5,-5 L-6.8,0 L-9.5,5 Z' }, geom);
    return g;
  }

  function appendSgStepBadge(parent, x, y, n, mode, delay, isStatic) {
    const g = el('g', {
      class: 'sg-step-badge' + (isStatic ? ' is-static' : ''),
      transform: `translate(${x.toFixed(2)},${y.toFixed(2)})`,
    }, parent);
    if (!isStatic) g.setAttribute('style', `--sg-delay:${(delay || 0).toFixed(2)}s`);
    const geom = el('g', { class: 'inv-scale-geom' }, g);
    el('circle', { r: 8.2, fill: (SG_MODE[mode] || {}).color || '#7a3b2a', stroke: '#fff', 'stroke-width': 1.5 }, geom);
    const t = el('text', { x: 0, y: 0.4, class: 'sg-step-badge-txt', 'text-anchor': 'middle', 'dominant-baseline': 'central' }, geom);
    t.textContent = String(n);
    return g;
  }

  /* 背景用：時代の戦役（または同時代の他戦役）を細い破線＋薄い矢印で表示 */
  function appendSgBackgroundCampaignRoutes(c, P, isContext) {
    (c.steps || []).forEach((st) => {
      const coords = st.coords || [];
      if (coords.length < 2) return;
      const mode = SG_MODE[st.mode] ? st.mode : 'attack';
      const pathEl = el('path', {
        d: P.linePath(coords),
        class: 'sg-route is-era sg-mode-' + mode + (isContext ? ' is-context' : ''),
        'data-campaign-id': c.id,
      }, grpSgRoutes);
      const ttl = el('title', {}, pathEl);
      ttl.textContent = `${c.name}（${c.years}）：${st.side} ${st.label}`;
      const last = coords[coords.length - 1], prev = coords[coords.length - 2];
      const [ex, ey] = P.toXY(last[0], last[1]);
      const [px, py] = P.toXY(prev[0], prev[1]);
      const angle = Math.atan2(ey - py, ex - px) * 180 / Math.PI;
      appendSgArrow(grpSgRoutes, ex, ey, angle, mode, { static: true, dim: true });
    });
  }

  function renderStrategyRoutes(animate) {
    if (!grpSgRoutes || !SG) return;
    clearStrategyTimers();
    grpSgRoutes.innerHTML = '';
    const P = state.proj;
    const camp = sgCampaignById(state.strategy.campaignId);
    // 戦役ルートの描画は選択・再生ボタンによる明示操作時のみ行うため、
    // 動きを抑える設定（prefers-reduced-motion）でも再生ボタンではアニメーションする
    const doAnim = Boolean(animate);

    // 背景ルート：選択戦役があるときは同時代の他戦役、時代フィルターのみのときはその時代の全戦役。
    // 非表示の時代のルートは DOM を生成しない。
    let bgCamps = [];
    if (camp) bgCamps = SG.campaigns.filter((c) => c.era === camp.era && c.id !== camp.id);
    else if (state.strategy.era !== ALL_ERA) bgCamps = SG.campaigns.filter((c) => c.era === state.strategy.era);
    bgCamps.forEach((c) => appendSgBackgroundCampaignRoutes(c, P, Boolean(camp)));
    if (!camp) return;

    // 選択された戦役：進軍・防衛・迂回・退却の各ルートを順に描画する
    let acc = 0;
    (camp.steps || []).forEach((st, i) => {
      const coords = st.coords || [];
      if (coords.length < 2) return;
      const mode = SG_MODE[st.mode] ? st.mode : 'attack';
      const d = P.linePath(coords);
      let len = 0;
      for (let j = 1; j < coords.length; j++) {
        const a = P.toXY(coords[j - 1][0], coords[j - 1][1]);
        const b = P.toXY(coords[j][0], coords[j][1]);
        len += Math.hypot(b[0] - a[0], b[1] - a[1]);
      }
      const dur = Math.max(0.55, Math.min(2.1, len / 300));
      const delay = doAnim ? acc : 0;
      const pathCls = ['sg-route', 'is-campaign', 'sg-mode-' + mode];
      if (st.mode === 'retreat') pathCls.push('is-retreat');
      if (doAnim) pathCls.push('is-anim', 'is-drawing');
      const pathEl = el('path', {
        d: d, class: pathCls.join(' '), pathLength: '100', 'data-step-mode': mode,
      }, grpSgRoutes);
      if (doAnim) pathEl.setAttribute('style', `--sg-delay:${delay.toFixed(2)}s;--sg-dur:${dur.toFixed(2)}s`);
      const ttl = el('title', {}, pathEl);
      ttl.textContent = `${st.side}：${st.label}（${SG_MODE[mode].label}）`;

      // 流れる破線オーバーレイ（退却は本体が破線なので省略）
      if (st.mode !== 'retreat') {
        const flow = el('path', {
          d: d, class: 'sg-route-flow' + (doAnim ? '' : ' is-static'), pathLength: '100', 'aria-hidden': 'true',
        }, grpSgRoutes);
        if (doAnim) flow.setAttribute('style', `--sg-flow-delay:${(delay + dur).toFixed(2)}s`);
      }

      // 終点の矢印（画面サイズ一定のベクター図形）
      const last = coords[coords.length - 1], prev = coords[coords.length - 2];
      const [ex, ey] = P.toXY(last[0], last[1]);
      const [px, py] = P.toXY(prev[0], prev[1]);
      const angle = Math.atan2(ey - py, ex - px) * 180 / Math.PI;
      appendSgArrow(grpSgRoutes, ex, ey, angle, mode, { delay: doAnim ? delay + dur : 0, static: !doAnim });

      // 起点の番号バッジ
      const [sx, sy] = P.toXY(coords[0][0], coords[0][1]);
      appendSgStepBadge(grpSgRoutes, sx, sy, i + 1, mode, delay, !doAnim);

      if (doAnim) {
        // 描画完了後に破線状態へ切り替える（退却ルート用）
        const timer = setTimeout(() => { pathEl.classList.remove('is-drawing'); }, (delay + dur) * 1000 + 60);
        state.strategy.timers.push(timer);
        acc = delay + dur * 0.82; // 次のルートを少し重ねて開始
      }
    });
  }

  /* ---------- 戦役・時代の解説パネル ---------- */
  function renderStrategyPanel() {
    const panel = $('sg-campaign-panel');
    if (!panel) return;
    const body = $('sg-campaign-body');
    const kicker = $('sg-campaign-kicker');
    const title = $('sg-campaign-title');
    const replayBtn = $('act-sg-replay');
    if (!SG) { panel.classList.add('is-hidden'); renderStrategyBrief(); return; }
    applyPanelCollapsedUI();

    const camp = sgCampaignById(state.strategy.campaignId);
    if (camp) {
      const era = sgEraById(camp.era);
      kicker.textContent = '現在選択中：戦役ルート';
      title.textContent = camp.name;
      if (replayBtn) replayBtn.classList.remove('is-hidden');
      const stateChips = (camp.states || []).map((k) => {
        const u = unitIndex.get(k);
        return `<button type="button" class="sg-state-chip" data-sg-state="${esc(k)}"${u ? '' : ' disabled'}>${esc(sgStateLabel(k))}</button>`;
      }).join('');
      const stepsHtml = (camp.steps || []).map((st, i) => {
        const md = SG_MODE[st.mode] || { label: st.mode, color: '#7a3b2a' };
        return `<li class="sg-step-item">` +
          `<span class="sg-step-num" style="background:${esc(md.color)}">${i + 1}</span>` +
          `<div class="sg-step-main"><div class="sg-step-head"><span class="sg-mode-tag" style="--mode-color:${esc(md.color)}">${esc(md.label)}</span><strong>${esc(st.side || '')}</strong><span class="sg-step-route">${esc(st.label || '')}</span></div>` +
          `<p class="sg-step-note">${esc(st.note || '')}</p></div></li>`;
      }).join('');
      const modeLegend = Object.keys(SG_MODE).map((k) => `<span class="sg-mode-key"><i style="background:${SG_MODE[k].color}"></i>${SG_MODE[k].label}</span>`).join('');
      const battleIds = camp.battle_ids || [];
      body.innerHTML =
        `<div class="sg-panel-meta">` +
          sgEraBadgeHtml(era, true) + sgSubEraBadgeHtml(camp.subEra) +
          `<span class="sg-years">${esc(camp.years || '')}</span>` +
        `</div>` +
        `<p class="sg-summary">${esc(camp.summary || '')}</p>` +
        `<div class="sg-note sg-note-water"><span class="sg-note-label">水運・地形の役割</span><p>${esc(camp.water || '')}</p></div>` +
        `<div class="sg-note sg-note-lesson"><span class="sg-note-label">勝敗の分かれ目</span><p>${esc(camp.lesson || '')}</p></div>` +
        `<div class="sg-subhead">時系列の段階と局地戦 <span class="sg-muted">（地点をクリックで地図表示）</span></div>` +
        sgCampaignPhasesHtml(camp) +
        `<div class="sg-subhead">関連する局地戦・史跡 <span class="sg-muted">${battleIds.length}件</span></div>` +
        `<div class="sg-battle-links">${sgBattleLinksHtml(battleIds) || '<span class="muted-note">なし</span>'}</div>` +
        sgCampaignRouteNoteHtml(camp) +
        `<div class="sg-subhead">進軍・防衛ルート <span class="sg-mode-legend">${modeLegend}</span></div>` +
        `<ol class="sg-step-list">${stepsHtml}</ol>` +
        `<div class="sg-subhead">関連する府州</div>` +
        `<div class="sg-state-chips">${stateChips}</div>` +
        `<div class="sg-panel-disclaimer">背景地図・座標は明代基準の比定。時代別レイヤーは戦史・要衝の抽出表示で、当時の国境線・勢力範囲を示しません。</div>`;
    } else if (state.strategy.era !== ALL_ERA) {
      const era = sgEraById(state.strategy.era);
      kicker.textContent = '時代別フィルター（戦役未選択）';
      title.textContent = era ? `${era.label}（${era.span}）` : state.strategy.era;
      if (replayBtn) replayBtn.classList.add('is-hidden');
      const camps = SG.campaigns.filter((c) => c.era === state.strategy.era);
      const siteCount = SG.sites.filter((s) => (s.eras || []).indexOf(state.strategy.era) !== -1).length;
      const keys = Array.from(getStrategyHighlightKeys());
      const stateChips = keys.map((k) => {
        const u = unitIndex.get(k);
        return `<button type="button" class="sg-state-chip" data-sg-state="${esc(k)}"${u ? '' : ' disabled'}>${esc(sgStateLabel(k))}</button>`;
      }).join('');
      const renderCampItem = (c) =>
        `<button type="button" class="sg-camp-item" data-sg-campaign="${esc(c.id)}">` +
          `<span class="sg-camp-play">▶</span><span class="sg-camp-name">${esc(c.name)}</span><span class="sg-camp-years">${esc(c.years || '')}</span>` +
        `</button>`;
      const subEras = era ? (era.subEras || []) : [];
      const grouped = subEras.map((se) => {
        const list = camps.filter((c) => c.subEra === se.id);
        if (!list.length) return '';
        return `<div class="sg-sub-group">` +
          `<div class="sg-sub-group-head"><span class="sg-sub-label">${esc(se.label)}</span><span class="sg-sub-span">${esc(se.span || '')}</span></div>` +
          list.map(renderCampItem).join('') +
        `</div>`;
      }).join('');
      const rest = camps.filter((c) => !subEras.some((se) => se.id === c.subEra));
      const campBtns = grouped + (rest.length
        ? `<div class="sg-sub-group"><div class="sg-sub-group-head"><span class="sg-sub-label">その他</span></div>${rest.map(renderCampItem).join('')}</div>`
        : '');
      body.innerHTML =
        (era ? `<p class="sg-summary">${esc(era.note || '')}</p>` : '') +
        `<p class="sg-summary sg-muted">該当史跡 <strong>${siteCount}件</strong>／該当戦役 <strong>${camps.length}件</strong>。地図上ではこの時代の史跡のみを表示し、この時代の戦役ルートを細い破線で背景表示しています（他時代の史跡・ルートは生成しません）。戦役を選ぶと進軍アニメーションと水運・地形の解説を表示します。</p>` +
        `<div class="sg-subhead">この時代の戦役 <span class="sg-muted">（子区分ごと・選んでルート再生）</span></div>` +
        `<div class="sg-camp-list">${campBtns || '<p class="muted-note">該当する戦役はありません。</p>'}</div>` +
        `<div class="sg-subhead">この時代に該当する府州</div>` +
        `<div class="sg-state-chips">${stateChips || '<span class="muted-note">なし</span>'}</div>` +
        `<div class="sg-panel-disclaimer">背景地図・座標は明代基準の比定。時代別レイヤーは戦史・要衝の抽出表示で、当時の国境線・勢力範囲を示しません。局地戦・史跡は進軍ルートを持たない地点として登録しています。</div>`;
    } else {
      if (replayBtn) replayBtn.classList.add('is-hidden');
      body.innerHTML = '';
    }
    body.scrollTop = 0;
    renderStrategyBrief();
    updateStrategyPanelVisibility();
  }

  /* ---------- 選択操作（時代フィルター／戦役）＋カメラ ---------- */
  function setEra(eraId) {
    if (!SG) return;
    if (eraId !== ALL_ERA && !sgEraById(eraId)) return;
    state.strategy.prevEra = null; // 時代チップの明示操作を優先
    state.strategy.era = eraId;
    // 時代チップは単一選択。時代を選んだら戦役選択は解除し、時代の概観（該当史跡＋時代の戦役を背景破線）へ
    state.strategy.campaignId = null;
    if (eraId !== ALL_ERA) state.layers.battleSites = true;
    const fs = sgSiteById(state.strategy.focusSiteId);
    if (fs && eraId !== ALL_ERA && (fs.eras || []).indexOf(eraId) === -1) state.strategy.focusSiteId = null;
    refreshStrategy({ animate: false });
    if (eraId !== ALL_ERA) fitEra(eraId);
  }

  /* 戦役再生時、地図に重なるフローティング府州カードは閉じて地図を広く見せる（サイドバー固定時はそのまま） */
  function sgCloseFloatingFuCard() {
    if (state.selectedFu == null || shouldDockInSidebar()) return;
    state.selectedFu = null;
    state.selectedCounty = null;
    highlightActiveProvinceRegion();
    renderFus();
    renderCounties();
    renderSidebar();
    renderFuCard();
  }

  function setCampaign(id) {
    if (!SG) return;
    if (!id) {
      state.strategy.campaignId = null;
      // 戦役選択前の時代フィルターへ戻す（通常は「すべて」＝全史跡を薄く表示しない状態）
      if (state.strategy.prevEra != null) {
        state.strategy.era = state.strategy.prevEra;
        state.strategy.prevEra = null;
      }
      refreshStrategy({ animate: false });
      return;
    }
    const camp = sgCampaignById(id);
    if (!camp) return;
    if (!state.strategy.campaignId) state.strategy.prevEra = state.strategy.era;
    state.strategy.campaignId = camp.id;
    state.strategy.era = camp.era || ALL_ERA;
    state.layers.battleSites = true;
    state.strategy.focusSiteId = null;
    sgCloseFloatingFuCard();
    refreshStrategy({ animate: true });
    fitCampaign(camp);
    // 右パネルの簡易解説カードが画面外なら、表示後に自動でスクロールして見せる
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(revealStrategyBrief);
    else revealStrategyBrief();
  }

  /* 地図 SVG と viewBox の対応（meet のレターボックスを含む） */
  function sgMapBox() {
    const rect = svg.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    const scale = Math.min(rect.width / W, rect.height / H);
    return { rect, scale, offX: (rect.width - W * scale) / 2, offY: (rect.height - H * scale) / 2 };
  }

  /* 府州カード・解説パネル・下部ドックを避けた「地図の見える領域」（viewBox 座標） */
  function sgSafeArea() {
    const box = sgMapBox();
    if (!box) return { left: 10, right: W - 10, top: 56, bottom: H - 64, cx: W / 2, cy: H / 2 };
    const rect = box.rect, fw = rect.width, fh = rect.height;
    let bandL = 12, bandR = fw - 12;
    const card = $('fu-card');
    if (card && !card.classList.contains('is-hidden')) {
      const cr = card.getBoundingClientRect();
      if (cr.width > 0) {
        const cl = cr.left - rect.left, crr = cr.right - rect.left;
        if (cl <= fw * 0.5) bandL = Math.max(bandL, crr + 10);
        else bandR = Math.min(bandR, cl - 10);
      }
    }
    let topPx = 46;
    const chips = $('viewport-frame') ? $('viewport-frame').querySelector('.cfg-dock') : null;
    if (chips) {
      const cr = chips.getBoundingClientRect();
      if (cr.width > 0 && cr.height > 0) topPx = Math.max(topPx, cr.bottom - rect.top + 8);
    }
    const panel = $('sg-campaign-panel');
    if (panel && !panel.classList.contains('is-hidden')) {
      const pr = panel.getBoundingClientRect();
      if (pr.width > 0) {
        // パネルはバンド左端に配置される → 右側の残りを空き領域にする
        const nL = bandL + (pr.right - rect.left) + 10;
        if (bandR - nL >= 170) bandL = nL;
        if (panel.classList.contains('is-collapsed')) topPx = Math.max(topPx, pr.bottom - rect.top + 8);
      }
    }
    let bottomPx = fh - 12;
    ['canvas-bl-dock', 'canvas-br-dock'].forEach((id) => {
      const d = $(id);
      if (!d) return;
      const r = d.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) bottomPx = Math.min(bottomPx, r.top - rect.top - 6);
    });
    if (bottomPx < fh * 0.5) bottomPx = fh - 12;
    // 史跡カードが開いているときは、そのカードを避けた領域を空き領域にする
    // （上に十分な高さがあればカードの上、なければカードの左右で広い側の帯を使い、選択中マーカーがカードに隠れないようにする）
    const siteCard = $('sg-site-card');
    if (siteCard && !siteCard.classList.contains('is-hidden')) {
      const sr = siteCard.getBoundingClientRect();
      if (sr.width > 0 && sr.height > 0) {
        const sL = sr.left - rect.left, sR = sr.right - rect.left;
        const sTop = sr.top - rect.top - 8;
        const rightRoom = bandR - (sR + 12);
        const leftRoom = (sL - 12) - bandL;
        // カード上の領域は、選択中マーカーの跳ねる矢印（上方向に約50px）も収まる高さがあるときだけ使う
        if (sTop - topPx >= 170) {
          bottomPx = Math.min(bottomPx, sTop);
        } else if (rightRoom >= 170 && rightRoom >= leftRoom) {
          bandL = Math.max(bandL, sR + 12);
        } else if (leftRoom >= 170) {
          bandR = Math.min(bandR, sL - 12);
        } else if (sTop - topPx >= 90) {
          bottomPx = Math.min(bottomPx, sTop);
        }
      }
    }

    let left = Math.max(0, Math.min(W - 120, (bandL - box.offX) / box.scale));
    let right = Math.max(left + 120, Math.min(W, (bandR - box.offX) / box.scale));
    let top = Math.max(0, Math.min(H - 120, (topPx - box.offY) / box.scale));
    let bottom = Math.max(top + 120, Math.min(H, (bottomPx - box.offY) / box.scale));
    if (right - left < 120) { left = 10; right = W - 10; }
    return { left, right, top, bottom, cx: (left + right) / 2, cy: (top + bottom) / 2 };
  }

  function fitEra(eraId) {
    const pts = [];
    SG.campaigns.forEach((c) => {
      if (c.era !== eraId) return;
      (c.steps || []).forEach((st) => (st.coords || []).forEach((cd) => pts.push(state.proj.toXY(cd[0], cd[1]))));
    });
    SG.sites.forEach((s) => {
      if ((s.eras || []).indexOf(eraId) !== -1) pts.push(state.proj.toXY(s.lng, s.lat));
    });
    const area = sgSafeArea();
    fitPoints(pts, { maxK: 1.8, padL: area.left + 8, padR: W - area.right + 8, padT: area.top + 10, padB: H - area.bottom + 10, ms: 650 });
  }

  function fitCampaign(camp) {
    const pts = [];
    (camp.steps || []).forEach((st) => (st.coords || []).forEach((cd) => pts.push(state.proj.toXY(cd[0], cd[1]))));
    const area = sgSafeArea();
    fitPoints(pts, { maxK: 3.2, padL: area.left + 12, padR: W - area.right + 12, padT: area.top + 14, padB: H - area.bottom + 10, ms: 650 });
  }

  function fitPoints(pts, opts) {
    if (!pts.length) return;
    const o = opts || {};
    const padL = o.padL == null ? (o.padX == null ? 110 : o.padX) : o.padL;
    const padR = o.padR == null ? (o.padX == null ? 110 : o.padX) : o.padR;
    const padT = o.padT == null ? (o.padY == null ? 120 : o.padY) : o.padT;
    const padB = o.padB == null ? (o.padY == null ? 120 : o.padY) : o.padB;
    const maxK = o.maxK == null ? 2.6 : o.maxK;
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    pts.forEach(([x, y]) => {
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
    });
    const w = Math.max(maxX - minX, 30), h = Math.max(maxY - minY, 30);
    const availW = Math.max(W - padL - padR, 120);
    const availH = Math.max(H - padT - padB, 120);
    const k = Math.max(0.55, Math.min(maxK, availW / w, availH / h));
    const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
    flyToCamera(k, padL + availW / 2 - cx * k, padT + availH / 2 - cy * k, o.ms == null ? 620 : o.ms);
  }

  function focusPoint(lng, lat, targetK) {
    if (lng == null || lat == null) return;
    const [x, y] = state.proj.toXY(lng, lat);
    let tk = targetK == null ? Math.max(camera.k, 1.7) : targetK;
    tk = Math.max(0.55, Math.min(24, tk));
    const area = sgSafeArea();
    flyToCamera(tk, area.cx - x * tk, area.cy - y * tk, 520);
  }

  /* ---------- 詳細カード「形勢・戦史」タブの中身 ---------- */
  let sgOrigUid = 0;
  function buildStrategyDetail(p, fu, xsh, sgKey) {
    const wrap = document.createElement('div');
    wrap.className = 'sg-detail';
    const eraOrder = (SG && SG.eras) ? SG.eras.map((e) => e.id) : [];
    const eraIdx = (id) => { const i = eraOrder.indexOf(id); return i < 0 ? 999 : i; };

    // 1. 顧祖禹の形勢論（原文抜粋＋参考要約）
    const h1 = document.createElement('div');
    h1.className = 'fu-sec-title';
    h1.innerHTML = `<span>顧祖禹の形勢論（形勢・戦略評）</span>` +
      (xsh && xsh.vol ? `<span class="badge-vol">卷${esc(xsh.vol)}</span>` : '');
    wrap.appendChild(h1);

    if (xsh) {
      const hasYaku = Boolean(xsh.yaku);
      const briefTxt = xsh.brief || xsh.opening || '';
      const fullTxt = xsh.text || briefTxt;
      if (hasYaku) {
        // 現代語訳（参考）: 漢文原文の長い府州に、原文の展開を追った現代日本語訳を表示
        const g = document.createElement('div');
        g.className = 'sg-gist sg-yaku';
        const paras = String(xsh.yaku).split(/\n+/).filter((s) => s.trim())
          .map((s) => `<p>${esc(s)}</p>`).join('');
        g.innerHTML = `<span class="sg-gist-label">現代語訳（参考）</span><div class="sg-yaku-text">${paras}</div>`;
        wrap.appendChild(g);
      } else if (xsh.gist) {
        const g = document.createElement('div');
        g.className = 'sg-gist';
        g.innerHTML = `<span class="sg-gist-label">日本語要約（参考）</span>${esc(xsh.gist)}`;
        wrap.appendChild(g);
      }
      if (xsh.keywords && xsh.keywords.length) {
        const kw = document.createElement('div');
        kw.className = 'sg-kw-row';
        kw.innerHTML = `<span class="sg-kw-label">要害語</span>` + xsh.keywords.map((k) => `<span class="sg-kw">${esc(k)}</span>`).join('');
        wrap.appendChild(kw);
      }

      // 漢文原文へのリンク（現代語訳がある府州は「漢文原文を読む」で開閉）＋ Wikisource 原文リンク
      const wsUrl = fu.wikisource_url || '';
      const wsVol = fu.vol_zh || xsh.vol || fu.vol || '';
      const origId = 'sg-orig-' + (++sgOrigUid);
      const tools = document.createElement('div');
      tools.className = 'sg-orig-tools';
      const toggleLabel = `▸ 漢文原文を読む（${fullTxt.length.toLocaleString()}字）`;
      tools.innerHTML =
        (hasYaku
          ? `<button type="button" class="sg-orig-link" data-sg-toggle-orig="1" aria-expanded="false" aria-controls="${origId}" data-label-closed="${esc(toggleLabel)}">${esc(toggleLabel)}</button>`
          : '') +
        (wsUrl
          ? `<a class="sg-orig-ext" href="${esc(wsUrl)}" target="_blank" rel="noopener noreferrer" title="Wikisource で卷${esc(wsVol)} の原文を開く">Wikisource 卷${esc(wsVol)} 原文 ↗</a>`
          : '');
      if (tools.innerHTML) wrap.appendChild(tools);

      const ob = document.createElement('div');
      ob.className = 'sg-orig-block' + (hasYaku ? ' is-hidden' : '');
      if (hasYaku) ob.id = origId;
      let detHtml = '';
      if (fullTxt && fullTxt !== briefTxt) {
        detHtml = `<details class="fu-orig"><summary>原文全文を表示（${fullTxt.length.toLocaleString()}字・注記込み）</summary><p class="fu-orig-text">${esc(fullTxt)}</p></details>`;
      }
      ob.innerHTML =
        `<div class="sg-orig-label">『讀史方輿紀要』卷${esc(xsh.vol || fu.vol || '—')} 漢文原文（形勢論の抜粋・注記除去版）</div>` +
        `<p class="sg-orig-text sg-orig-brief">${esc(briefTxt)}</p>` + detHtml;
      wrap.appendChild(ob);
    } else {
      const emp = document.createElement('div');
      emp.className = 'meta-box is-warn';
      let reason = 'Wikisource 原文に独立した形勢論の段落が確認できませんでした。';
      if (fu.is_appendix_vol && fu.appendix_vol === 119) {
        reason = '雲南附巻（卷119・羈縻土司）の簡易記載のため、独立した形勢論の段落がありません。';
      } else if (sgKey === '貴州|五開衛') {
        reason = '黎平府と同城の衛所として併記されるため、独立した形勢論の段落がありません（黎平府條をご参照ください）。';
      } else if (sgKey === '貴州|烏撒衛') {
        reason = '四川・烏撒軍民府と同城の衛所として併記されるため、独立した形勢論の段落がありません（烏撒軍民府條をご参照ください）。';
      }
      emp.innerHTML =
        `<strong>形勢論なし（理由）</strong>：${esc(reason)}` +
        ` 原文は「考証」タブの Wikisource リンクからご確認ください。`;
      wrap.appendChild(emp);
    }

    // 2. この地の戦史年表（時代・子区分順に全件表示。クリックで地図の該当地点・戦役へ移動）
    const h2 = document.createElement('div');
    h2.className = 'fu-sec-title';
    const hereSites = SG ? SG.sites.filter((s) => s.state === sgKey) : [];
    const hereCamps = SG ? SG.campaigns.filter((c) => (c.states || []).indexOf(sgKey) !== -1) : [];
    h2.innerHTML = `<span>この地の戦史年表</span><span class="sg-count-badge">${hereSites.length + hereCamps.length}件</span>`;
    wrap.appendChild(h2);

    if (!hereSites.length && !hereCamps.length) {
      const none = document.createElement('p');
      none.className = 'muted-note';
      none.textContent = 'この府州に紐づく史跡・戦役ルートは登録されていません。周辺の史跡は地図の「形勢・戦史レイヤー」で確認できます。';
      wrap.appendChild(none);
    } else {
      const subOrder = {};
      (SG ? SG.eras : []).forEach((e) => (e.subEras || []).forEach((se, i) => { subOrder[se.id] = i; }));
      const items = [];
      hereSites.forEach((s) => {
        items.push({
          kind: 'site', site: s,
          sortEra: eraIdx(sgSiteEraId(s) || (s.eras || [])[0]),
          sortSub: subOrder[s.subEra] != null ? subOrder[s.subEra] : 99,
          sortYear: typeof s.year === 'number' ? s.year : 0,
          sortKind: 1,
        });
      });
      hereCamps.forEach((c) => {
        items.push({
          kind: 'campaign', camp: c,
          sortEra: eraIdx(c.era),
          sortSub: subOrder[c.subEra] != null ? subOrder[c.subEra] : 99,
          sortYear: typeof c.startYear === 'number' ? c.startYear : 0,
          sortKind: 0,
        });
      });
      items.sort((a, b) =>
        (a.sortEra - b.sortEra) || (a.sortSub - b.sortSub) || (a.sortYear - b.sortYear) ||
        (a.sortKind - b.sortKind) || (a.kind < b.kind ? -1 : 1));
      const intro = document.createElement('p');
      intro.className = 'sg-tl-intro';
      intro.textContent = '時代・子区分順に全件表示しています。地点名をクリックすると地図上の史跡へ、戦役名をクリックすると進軍ルートの再生へ移動します。';
      wrap.appendChild(intro);
      items.forEach((it) => {
        const row = document.createElement('div');
        if (it.kind === 'site') {
          const s = it.site;
          const kind = SG_KIND[s.kind] || { label: s.kind };
          const eraId = sgSiteEraId(s);
          const campBtn = (s.campaigns || []).map((cid) => {
            const c = sgCampaignById(cid);
            return c ? `<button type="button" class="sg-link-btn" data-sg-campaign="${esc(c.id)}">▶ ${esc(c.name)} の進軍ルートを再生</button>` : '';
          }).join('');
          row.className = 'sg-tl-item sg-tl-site';
          row.innerHTML =
            `<div class="sg-tl-head">` +
              `<span class="sg-kind-tag sg-kt-${esc(s.kind)}">${esc(kind.label)}</span>` +
              `<button type="button" class="sg-tl-name sg-tl-jump" data-sg-site="${esc(s.id)}" title="地図でこの史跡を開く">${esc(s.name)}</button>` +
              `<span class="sg-tl-year">${esc(sgYearLabel(s.year))}</span>` +
              sgSubEraBadgeHtml(s.subEra) +
              sgEraBadgeHtml(sgEraById(eraId), true) +
              (s.local ? `<span class="sg-local-badge">局地戦・史跡</span>` : `<span class="sg-major-badge">戦役構成地点</span>`) +
            `</div>` +
            (s.title ? `<div class="sg-tl-sub">${esc(s.title)}</div>` : '') +
            (s.summary ? `<p class="sg-tl-summary">${esc(s.summary)}</p>` : '') +
            sgSiteFactsHtml(s) +
            sgSiteSourceHtml(s) +
            `<div class="sg-note sg-note-geo"><span class="sg-note-label">なぜ狙われたか（地理的要因）</span><p>${esc(s.geo || '')}</p></div>` +
            `<div class="sg-note sg-note-result"><span class="sg-note-label">勝敗の分かれ目</span><p>${esc(s.result || '')}</p></div>` +
            `<div class="sg-btn-row">` +
              `<button type="button" class="sg-link-btn" data-sg-site="${esc(s.id)}">地図でこの地点を開く</button>` +
              campBtn +
            `</div>`;
        } else {
          const c = it.camp;
          const e = sgEraById(c.era);
          row.className = 'sg-tl-item sg-tl-campaign';
          const phases = (c.phases || []).map((ph) =>
            `<li class="sg-tl-phase">` +
              `<span class="sg-tl-phase-year">${esc(sgYearLabel(ph.year))}</span>` +
              `<span class="sg-tl-phase-name">${esc(ph.name)}</span>` +
              `<div class="sg-phase-battles">${sgBattleLinksHtml(ph.battle_ids)}</div>` +
            `</li>`).join('');
          row.innerHTML =
            `<div class="sg-tl-head">` +
              `<span class="sg-kind-tag sg-kt-campaign">戦役</span>` +
              `<button type="button" class="sg-tl-name sg-tl-jump" data-sg-campaign="${esc(c.id)}" title="進軍ルートを再生">${esc(c.name)}</button>` +
              `<span class="sg-tl-year">${esc(c.years || '')}</span>` +
              sgEraBadgeHtml(e, true) + sgSubEraBadgeHtml(c.subEra) +
            `</div>` +
            (c.summary ? `<p class="sg-tl-summary">${esc(c.summary)}</p>` : '') +
            (c.lesson ? `<div class="sg-note sg-note-result"><span class="sg-note-label">勝敗の分かれ目</span><p>${esc(c.lesson)}</p></div>` : '') +
            (phases ? `<details class="sg-tl-phases"><summary>時系列の段階と局地戦（${(c.phases || []).length}段階）</summary><ol class="sg-tl-phase-list">${phases}</ol></details>` : '') +
            `<div class="sg-tl-basis">ルート根拠：${esc(c.routeBasis || '—')}</div>` +
            `<div class="sg-btn-row"><button type="button" class="sg-link-btn" data-sg-campaign="${esc(c.id)}">▶ 進軍ルートを再生</button></div>`;
        }
        wrap.appendChild(row);
      });
    }

    // 3. レイヤー案内
    const foot = document.createElement('div');
    foot.className = 'sg-detail-foot' + (state.layers.battleSites ? ' is-on' : '');
    foot.innerHTML = state.layers.battleSites
      ? `<span>地図の戦史レイヤー: ON（時代フィルター・戦役は「出典レイヤー」から切替）</span>`
      : `<span>地図の戦史レイヤーは OFF です。</span><button type="button" class="sg-enable-layer-btn">地図に表示する</button>`;
    wrap.appendChild(foot);

    const setFootOn = () => {
      const f = wrap.querySelector('.sg-detail-foot');
      if (!f) return;
      f.className = 'sg-detail-foot is-on';
      f.innerHTML = `<span>地図の戦史レイヤー: ON（時代フィルター・戦役は「出典レイヤー」から切替）</span>`;
    };

    wrap.addEventListener('click', (ev) => {
      const ot = ev.target.closest('[data-sg-toggle-orig]');
      if (ot) {
        ev.preventDefault();
        const body = wrap.querySelector('.sg-orig-block');
        if (body) {
          const opening = body.classList.contains('is-hidden');
          body.classList.toggle('is-hidden', !opening);
          ot.setAttribute('aria-expanded', String(opening));
          ot.textContent = opening ? '▾ 漢文原文を閉じる' : (ot.getAttribute('data-label-closed') || '▸ 漢文原文を読む');
        }
        return;
      }
      const sb = ev.target.closest('[data-sg-site]');
      if (sb) {
        ev.preventDefault();
        activateStrategySite(sb.getAttribute('data-sg-site'));
        setFootOn();
        return;
      }
      const cb = ev.target.closest('[data-sg-campaign]');
      if (cb) {
        ev.preventDefault();
        activateStrategyCampaign(cb.getAttribute('data-sg-campaign'));
        setFootOn();
        return;
      }
      const eb = ev.target.closest('.sg-enable-layer-btn');
      if (eb) {
        state.layers.battleSites = true;
        refreshStrategy({ animate: false });
        eb.textContent = '表示しました（ON）';
        eb.disabled = true;
      }
    });
    return wrap;
  }

  /* 出典レイヤーパネルを開き、形勢・戦史ブロックまでスクロールして注目させる */
  function openStrategyLayerPanel() {
    const btn = $('btn-toggle-layers');
    const body = $('layer-panel-body');
    if (!btn || !body) return;
    body.classList.remove('is-hidden');
    btn.setAttribute('aria-expanded', 'true');
    const block = body.querySelector('.sg-layer-block');
    if (!block) return;
    const br = body.getBoundingClientRect();
    const rr = block.getBoundingClientRect();
    if (br.height > 0 && rr.height > 0 && (rr.top < br.top + 4 || rr.bottom > br.bottom - 4)) {
      body.scrollTop += (rr.top - br.top) - 8;
    }
    block.classList.remove('is-attn');
    void block.offsetWidth;
    block.classList.add('is-attn');
    if (block._sgAttnTimer) clearTimeout(block._sgAttnTimer);
    block._sgAttnTimer = setTimeout(() => block.classList.remove('is-attn'), 1900);
  }

  /* 史跡カードのヘッダーをドラッグハンドルにして、マウス／タッチで移動できるようにする */
  function setupStrategySiteCardDrag() {
    const card = $('sg-site-card');
    const handle = card ? card.querySelector('.sg-site-card-header') : null;
    const frame = $('viewport-frame');
    if (!card || !handle || !frame) return;
    let drag = null;

    function endDrag(ev) {
      if (!drag) return;
      if (ev && ev.pointerId !== undefined && ev.pointerId !== drag.pointerId) return;
      const pointerId = drag.pointerId;
      drag = null;
      card.classList.remove('is-dragging');
      document.body.classList.remove('sg-site-card-dragging');
      try {
        if (handle.hasPointerCapture && handle.hasPointerCapture(pointerId)) handle.releasePointerCapture(pointerId);
      } catch (e) { /* noop */ }
    }

    handle.addEventListener('pointerdown', (ev) => {
      if (card.classList.contains('is-hidden')) return;
      if (ev.button !== undefined && ev.button !== 0) return;
      if (ev.isPrimary === false) return;
      if (ev.target.closest('button, a, input, select, textarea')) return;
      const fr = frame.getBoundingClientRect();
      const cr = card.getBoundingClientRect();
      if (fr.width <= 0 || fr.height <= 0 || cr.width <= 0 || cr.height <= 0) return;
      if (ev.cancelable) ev.preventDefault();
      drag = {
        pointerId: ev.pointerId,
        startX: ev.clientX,
        startY: ev.clientY,
        left: cr.left - fr.left,
        top: cr.top - fr.top,
        width: cr.width,
        height: cr.height,
        frameW: fr.width,
        frameH: fr.height,
      };
      state.strategy.siteCardPos = { left: drag.left, top: drag.top };
      card.style.left = drag.left + 'px';
      card.style.top = drag.top + 'px';
      card.style.right = 'auto';
      card.style.bottom = 'auto';
      card.style.transform = 'none';
      card.classList.add('is-dragging');
      document.body.classList.add('sg-site-card-dragging');
      try { handle.setPointerCapture(ev.pointerId); } catch (e) { /* noop */ }
    });

    window.addEventListener('pointermove', (ev) => {
      if (!drag || ev.pointerId !== drag.pointerId) return;
      const maxLeft = Math.max(0, drag.frameW - drag.width);
      const maxTop = Math.max(0, drag.frameH - drag.height);
      const left = Math.max(0, Math.min(maxLeft, drag.left + (ev.clientX - drag.startX)));
      const top = Math.max(0, Math.min(maxTop, drag.top + (ev.clientY - drag.startY)));
      card.style.left = left + 'px';
      card.style.top = top + 'px';
      state.strategy.siteCardPos = { left: left, top: top };
      if (ev.cancelable) ev.preventDefault();
    });
    window.addEventListener('pointerup', endDrag);
    window.addEventListener('pointercancel', endDrag);
    window.addEventListener('blur', () => endDrag());
    handle.addEventListener('lostpointercapture', endDrag);
  }

  /* ---------- UI 初期化（時代チップ・戦役セレクト・パネル操作） ---------- */
  function setupStrategyUI() {
    if (!SG) {
      const chk = $('chk-layer-strategy');
      if (chk) chk.disabled = true;
      if ($('lsrc-strategy')) $('lsrc-strategy').textContent = 'データ未読込（js/strategy_data.js を確認してください）';
      const quick = $('chip-strategy-toggle');
      if (quick) quick.classList.add('is-hidden');
      return;
    }
    const meta = SG.meta || {};
    if ($('lsrc-strategy')) {
      const localCount = SG.sites.filter((s) => s.local).length;
      const subCount = SG.eras.reduce((n, e) => n + (e.subEras || []).length, 0);
      const xsAll = meta.xingshi_extracted || Object.keys(SG.xingshi || {}).length;
      const xsSub = typeof meta.xingshi_subordinate_count === 'number' ? meta.xingshi_subordinate_count : 0;
      $('lsrc-strategy').textContent =
        `史跡 ${SG.sites.length}件（うち局地戦・史跡 ${localCount}件）／戦役 ${SG.campaigns.length}件・時代${SG.eras.length}区分・子区分${subCount}／` +
        `形勢論 ${xsAll}件（トップレベル府州${xsAll - xsSub}${xsSub ? `＋順寧府屬州・雲州${xsSub}` : ''}。原文抽出＋参考要約）`;
    }

    // 時代チップ
    const chips = $('sg-era-chips');
    if (chips) {
      const defs = [{ id: ALL_ERA, label: 'すべて', color: '' }].concat(
        SG.eras.map((e) => ({ id: e.id, label: e.label, color: e.color }))
      );
      defs.forEach((d) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'sg-era-chip';
        b.setAttribute('data-era', d.id);
        b.setAttribute('aria-pressed', 'false');
        if (d.id === ALL_ERA) {
          b.title = '時代フィルターを解除（全史跡を薄く表示・ルートなし）';
        } else {
          const e = sgEraById(d.id);
          b.title = e
            ? `${e.label}（${e.span}）: ${e.note}／子区分：${(e.subEras || []).map((x) => x.label).join('・')}`
            : d.label;
        }
        b.innerHTML = (d.color ? `<i class="sg-era-dot" style="background:${esc(d.color)}"></i>` : '') + `<span>${esc(d.label)}</span>`;
        b.addEventListener('click', () => setEra(d.id));
        chips.appendChild(b);
      });
    }

    // 戦役セレクト（選択肢は syncStrategyControls → populateSgCampaignSelect が時代・子区分で組み立てる）
    const sel = $('sg-campaign-select');
    if (sel) sel.addEventListener('change', () => setCampaign(sel.value || null));

    // レイヤーON/OFF
    const chk = $('chk-layer-strategy');
    if (chk) {
      chk.addEventListener('change', () => {
        state.layers.battleSites = chk.checked;
        refreshStrategy({ animate: false });
      });
    }

    // 解説パネルの操作
    const replay = $('act-sg-replay');
    if (replay) replay.addEventListener('click', () => {
      if (state.strategy.campaignId) renderStrategyRoutes(true);
    });
    const closeCamp = $('act-sg-close-campaign');
    if (closeCamp) closeCamp.addEventListener('click', () => setCampaign(null));
    const collapse = $('act-sg-collapse');
    if (collapse) collapse.addEventListener('click', () => {
      const next = !state.strategy.panelCollapsed;
      state.strategy.panelCollapsed = next;
      // 自動折りたたみ中にユーザーが手動で展開した場合は、その状態を優先する
      state.strategy.autoCollapsed = false;
      state.strategy.userOverride = !next;
      applyPanelCollapsedUI();
      layoutStrategyOverlays();
    });
    const panelEl = $('sg-campaign-panel');
    if (panelEl) panelEl.addEventListener('click', (ev) => {
      const sb = ev.target.closest('[data-sg-site]');
      if (sb) { activateStrategySite(sb.getAttribute('data-sg-site')); return; }
      const cb = ev.target.closest('[data-sg-campaign]');
      if (cb) { activateStrategyCampaign(cb.getAttribute('data-sg-campaign')); return; }
      const st = ev.target.closest('[data-sg-state]');
      if (st && !st.disabled) selectStateKey(st.getAttribute('data-sg-state'), null, null, Math.max(camera.k, 1.9));
    });
    const siteBody = $('sg-site-card-body');
    if (siteBody) siteBody.addEventListener('click', (ev) => {
      const sb = ev.target.closest('[data-sg-site]');
      if (sb) { activateStrategySite(sb.getAttribute('data-sg-site')); return; }
      const cb = ev.target.closest('[data-sg-campaign]');
      if (cb) { activateStrategyCampaign(cb.getAttribute('data-sg-campaign')); return; }
      const st = ev.target.closest('[data-sg-open-state]');
      if (st) {
        const s = sgSiteById(state.strategy.focusSiteId);
        if (s) selectStateKey(s.state, null, null, Math.max(camera.k, 1.9));
      }
    });
    const closeSite = $('act-close-site');
    if (closeSite) closeSite.addEventListener('click', closeStrategySiteCard);
    setupStrategySiteCardDrag();

    // 右パネルの簡易解説カード内「× 戦役表示を解除」
    const briefEl = $('sg-side-brief');
    if (briefEl) briefEl.addEventListener('click', (ev) => {
      const cb = ev.target.closest('[data-sg-clear-campaign]');
      if (cb) { ev.preventDefault(); setCampaign(null); }
    });

    // 左上ステータスバーの戦史クイックバッジ：OFF→ON（＋出典レイヤーの戦史ブロックを開く）／ON→OFF
    const quick = $('chip-strategy-toggle');
    if (quick) quick.addEventListener('click', (ev) => {
      ev.stopPropagation(); // 出典レイヤーパネル外クリックによる自動閉鎖を防ぐ
      const next = !state.layers.battleSites;
      state.layers.battleSites = next;
      refreshStrategy({ animate: false });
      if (next) openStrategyLayerPanel();
    });

    // 狭幅では解説パネルを折りたたんだ状態で開始
    state.strategy.panelCollapsed = isNarrow();

    // 初期描画（レイヤーOFFでもマーカーは生成しておき、ONで即表示）
    renderStrategySites();
    renderStrategyRoutes(false);
    renderStrategyPanel();
    syncStrategyControls();
  }

  /* ---------- Nav dock ---------- */
  function renderDock() {
    const dock = $('prov-dock-list');
    dock.innerHTML = '';

    const allBtn = document.createElement('button');
    allBtn.className = 'prov-pill prov-pill-all' + (isAllProv() ? ' is-active' : '');
    allBtn.textContent = '全国';
    const totalUnits = (RG.meta && RG.meta.totals && RG.meta.totals.units) || 0;
    allBtn.title = `全国表示（方輿紀要十五部・全${totalUnits}ユニット）`;
    allBtn.addEventListener('click', () => setProvince(ALL_PROV));
    dock.appendChild(allBtn);

    RG.provinces.forEach((p, idx) => {
      const b = document.createElement('button');
      b.className = 'prov-pill' + (idx === state.activeProv ? ' is-active' : '');
      b.textContent = p.name;
      b.title = `${p.name}方輿紀要（${p.states.length}ユニット）`;
      b.addEventListener('click', () => setProvince(idx));
      dock.appendChild(b);
    });
  }

  function setProvince(idx) {
    if (idx < ALL_PROV || idx >= RG.provinces.length) return;
    state.activeProv = idx;
    state.selectedFu = null;
    state.selectedCounty = null;
    // 右パネルの絞り込み中に、該当項目の無い部へ移動した場合は絞り込みを解除して空一覧を避ける
    if (idx >= 0 && state.sideFilter) {
      const np = RG.provinces[idx];
      if (!np || !np.states.some((fu) => sideFilterMatches(np.name, fu))) state.sideFilter = null;
    }
    const prevBtn = $('act-prov-prev');
    const nextBtn = $('act-prov-next');
    if (prevBtn) prevBtn.disabled = (idx <= ALL_PROV);
    if (nextBtn) nextBtn.disabled = (idx >= RG.provinces.length - 1);
    highlightActiveProvinceRegion();
    renderDock();
    renderFus();
    renderCounties();
    renderSidebar();
    renderFuCard();
    const activePill = $('prov-dock-list').querySelector('.is-active');
    if (activePill && activePill.scrollIntoView) {
      activePill.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
    }
  }

  /* ---------- Search (府州・直隸州・屬州・屬縣・衛所・羈縻・史跡) ---------- */
  function buildIndex() {
    const idx = [];
    RG.provinces.forEach((p, pi) => {
      idx.push({ name: p.name + '方輿紀要', type: '部', pi, fi: null });
      p.states.forEach((s, fi) => {
        idx.push({ name: s.name, type: s.unit_type || '府州', pi, fi, vol: formatVolTag(s), unverifiedCoord: (s.lng == null || s.lat == null) });
        (s.sub_prefectures || []).forEach((z) => {
          idx.push({ name: z.name, type: '屬州', pi, fi, parent: s.name });
        });
        (s.counties || []).forEach((c) => {
          idx.push({ name: c.name, type: '屬縣', pi, fi, parent: s.name });
        });
        (s.garrisons || []).forEach((w) => {
          idx.push({ name: w.name, type: w.kind === '衛' ? '衛' : '衛所', pi, fi, parent: s.name });
        });
        (s.former_garrisons || []).forEach((w) => {
          idx.push({ name: w.name, type: '舊・廢衛所', pi, fi, parent: s.name });
        });
        (s.jimi_wei || []).forEach((w) => {
          idx.push({ name: w.name, type: '羈縻衛', pi, fi, parent: s.name });
        });
        (s.jimi_tusi || []).forEach((t) => {
          idx.push({ name: t.name, type: '羈縻', pi, fi, parent: s.name });
        });
      });
    });
    // 形勢・戦史レイヤーの史跡（古戦場・関隘・城塞・渡河点）も検索対象に含める。
    // クリック時は activateStrategySite() でレイヤーON・該当時代へ切替・地点カード表示を行う。
    if (SG && Array.isArray(SG.sites)) {
      SG.sites.forEach((site) => {
        const kindLbl = (SG_KIND[site.kind] && SG_KIND[site.kind].label) || '史跡';
        const stateTxt = site.state ? site.state.replace('|', '・') : '';
        const volTxt = (site.source && site.source.vol) ? `卷${site.source.vol}` : '';
        const sub = ['史跡・' + (site.local ? '局地戦 ' : '') + kindLbl]
          .concat(stateTxt ? [stateTxt] : [])
          .concat(volTxt ? [volTxt] : [])
          .join('・');
        idx.push({ name: site.name, type: '史跡', siteId: site.id, sub });
      });
    }
    return idx;
  }

  function normSearch(s) {
    return (s || '').replace(/鎮/g, '镇').replace(/衛/g, '卫').replace(/縣/g, '县')
      .replace(/廣/g, '广').replace(/東/g, '东').replace(/雲/g, '云').replace(/貴/g, '贵')
      .replace(/臨/g, '临').replace(/寧/g, '宁').replace(/開/g, '开').replace(/順/g, '顺')
      .replace(/慶/g, '庆').replace(/鳳/g, '凤').replace(/陽/g, '阳').replace(/懷/g, '怀')
      .replace(/澤/g, '泽').replace(/遼/g, '辽').replace(/兗/g, '兖').replace(/黃/g, '黄')
      .replace(/萬/g, '万').replace(/眞/g, '真').replace(/鎭/g, '镇').replace(/衞/g, '卫')
      // 史跡名（關隘・城塞など）で使う字の異体・簡体差を吸収
      .replace(/關/g, '关').replace(/関/g, '关').replace(/門/g, '门').replace(/劍/g, '剑')
      .replace(/嶺/g, '岭').replace(/陰/g, '阴').replace(/陘/g, '陉').replace(/渦/g, '涡')
      .replace(/軹/g, '轵').replace(/濟/g, '济').replace(/鄴/g, '邺').replace(/鄧/g, '邓')
      .replace(/歷/g, '历').replace(/頭/g, '头').replace(/陝/g, '陕').replace(/鄭/g, '郑');
  }

  function setupSearch() {
    const idx = buildIndex();
    const inp = $('inp-map-search');
    const box = $('map-search-results');

    inp.addEventListener('input', () => {
      const qRaw = inp.value.trim();
      if (!qRaw) { box.classList.add('is-hidden'); return; }
      const q = normSearch(qRaw);
      const hits = idx.filter((e) => normSearch(e.name).includes(q)).slice(0, 14);
      box.innerHTML = '';
      if (!hits.length) {
        const li = document.createElement('li');
        li.innerHTML = `<span class="muted-note">「${esc(qRaw)}」に一致する項目なし</span>`;
        box.appendChild(li);
        box.classList.remove('is-hidden');
        return;
      }
      hits.forEach((e) => {
        const li = document.createElement('li');
        const sub = e.siteId
          ? e.sub
          : `${e.type}・${RG.provinces[e.pi].name}` +
            (e.vol ? `・${e.vol}` : e.parent ? `・${e.parent}` : '') +
            (e.unverifiedCoord ? '・座標未登録' : '');
        li.innerHTML = `<span>${esc(e.name)}</span><span class="sres-sub">${esc(sub)}</span>`;
        li.addEventListener('click', () => {
          if (e.siteId) {
            activateStrategySite(e.siteId);
          } else if (e.fi == null) {
            setProvince(e.pi);
          } else {
            if (!isAllProv() && state.activeProv !== e.pi) setProvince(e.pi);
            selectFu(e.pi, e.fi);
          }
          inp.value = '';
          box.classList.add('is-hidden');
        });
        box.appendChild(li);
      });
      box.classList.remove('is-hidden');
    });

    document.addEventListener('click', (ev) => {
      if (!ev.target.closest('#map-search-box')) box.classList.add('is-hidden');
    });
  }

  /* ---------- Camera / zoom / pan ---------- */
  const camera = { k: 1, x: 0, y: 0 };
  let camAnimToken = 0;
  function flyToCamera(targetK, targetX, targetY, ms) {
    const token = ++camAnimToken;
    const dur = Math.max(0, ms == null ? 600 : ms);
    if (!dur || SG_REDUCED_MOTION) {
      camera.k = targetK; camera.x = targetX; camera.y = targetY;
      applyCamera();
      return;
    }
    const sk = camera.k, sx = camera.x, sy = camera.y;
    const t0 = performance.now();
    function step(now) {
      if (token !== camAnimToken) return;
      const p = Math.min(1, (now - t0) / dur);
      const e = p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
      camera.k = sk + (targetK - sk) * e;
      camera.x = sx + (targetX - sx) * e;
      camera.y = sy + (targetY - sy) * e;
      applyCamera();
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }
  let lastVectorScale = 1;
  let lastCountyVisible = false;
  let lastCountyLabelVisible = false;
  function applyScale() {
    const safeK = Math.max(camera.k, 0.0001);
    const inv = (state.fontScale || 1) / safeK;
    const invGeom = 1 / safeK;
    svg.style.setProperty('--inv-k', inv.toFixed(4));
    svg.style.setProperty('--inv-k-geom', invGeom.toFixed(4));
  }
  function applyCamera() {
    const rig = $('camera-rig');
    if (!rig) return;
    rig.setAttribute('transform', `translate(${camera.x.toFixed(2)},${camera.y.toFixed(2)}) scale(${camera.k.toFixed(4)})`);
    applyScale();
    const zoomChanged = Math.abs(camera.k - lastVectorScale) > 0.001;
    if (zoomChanged) {
      lastVectorScale = camera.k;
      const sel = getSelectedEntry();
      if (sel) renderSizhiVectors(sel.fu, sel.prov.name);
      updateStrategySiteVisibility();
    }
    const cVis = state.layers.counties && camera.k >= COUNTY_MIN_ZOOM;
    const cLblVis = state.layers.counties && camera.k >= COUNTY_LABEL_ZOOM;
    if (cVis !== lastCountyVisible || cLblVis !== lastCountyLabelVisible) {
      lastCountyVisible = cVis;
      lastCountyLabelVisible = cLblVis;
      renderCounties();
    } else if (zoomChanged && state.layers.counties && camera.k >= COUNTY_MIN_ZOOM && isAllProv()) {
      renderCounties();
    } else if (state.layers.counties && camera.k < COUNTY_MIN_ZOOM) {
      updateCountyStatusLabel(0);
    } else if (state.layers.counties) {
      // Update displayed zoom ratio label smoothly
      const shown = grpCounties ? grpCounties.childElementCount : 0;
      updateCountyStatusLabel(shown);
    }
    resolveLabelCollisions();
  }
  function zoomBy(factor, cx, cy) {
    camAnimToken++;
    const prevK = camera.k;
    const nk = Math.max(0.55, Math.min(24, camera.k * factor));
    const ax = cx != null ? cx : 500;
    const ay = cy != null ? cy : 380;
    camera.x = ax - (ax - camera.x) * (nk / prevK);
    camera.y = ay - (ay - camera.y) * (nk / prevK);
    camera.k = nk;
    applyCamera();
  }
  function resetCamera() {
    camAnimToken++;
    camera.k = 1; camera.x = 0; camera.y = 0;
    applyCamera();
  }
  function setupZoom() {
    $('act-zoom-in').addEventListener('click', () => zoomBy(1.3));
    $('act-zoom-out').addEventListener('click', () => zoomBy(1 / 1.3));
    $('act-reset-camera').addEventListener('click', () => {
      state.fontScale = 0.9;
      $('inp-font-scale').value = '90';
      $('lbl-font-scale').textContent = '90%';
      resetCamera();
    });

    svg.addEventListener('wheel', (ev) => {
      ev.preventDefault();
      const rect = svg.getBoundingClientRect();
      const cx = ((ev.clientX - rect.left) / rect.width) * 1000;
      const cy = ((ev.clientY - rect.top) / rect.height) * 760;
      zoomBy(ev.deltaY > 0 ? 1 / 1.13 : 1.13, cx, cy);
    }, { passive: false });

    let dragging = false, sx = 0, sy = 0, ox = 0, oy = 0;
    svg.addEventListener('mousedown', (ev) => {
      if (ev.button !== 0 || ev.target.closest('.fu-point, .sg-site')) return;
      camAnimToken++;
      dragging = true; sx = ev.clientX; sy = ev.clientY; ox = camera.x; oy = camera.y;
      svg.style.cursor = 'grabbing';
      ev.preventDefault();
    });
    window.addEventListener('mousemove', (ev) => {
      if (!dragging) return;
      const rect = svg.getBoundingClientRect();
      camera.x = ox + ((ev.clientX - sx) / rect.width) * 1000;
      camera.y = oy + ((ev.clientY - sy) / rect.height) * 760;
      applyCamera();
    });
    window.addEventListener('mouseup', () => {
      if (!dragging) return;
      dragging = false;
      svg.style.cursor = '';
      if (state.layers.counties && camera.k >= COUNTY_MIN_ZOOM && isAllProv()) {
        renderCounties();
      }
    });
    svg.addEventListener('dblclick', (ev) => {
      const rect = svg.getBoundingClientRect();
      const cx = ((ev.clientX - rect.left) / rect.width) * 1000;
      const cy = ((ev.clientY - rect.top) / rect.height) * 760;
      zoomBy(1.55, cx, cy);
      ev.preventDefault();
    });
  }

  /* ---------- Layer Panel ---------- */
  function setupLayerPanel() {
    const btn = $('btn-toggle-layers');
    const body = $('layer-panel-body');
    btn.addEventListener('click', (ev) => {
      ev.stopPropagation();
      const open = body.classList.toggle('is-hidden') === false;
      btn.setAttribute('aria-expanded', String(open));
    });
    document.addEventListener('click', (ev) => {
      if (!ev.target.closest('#layer-panel')) {
        body.classList.add('is-hidden');
        btn.setAttribute('aria-expanded', 'false');
      }
    });

    const binds = [
      ['chk-layer-terrain', 'terrain'],
      ['chk-layer-modern', 'modern'],
      ['chk-layer-hydro', 'hydro'],
      ['chk-layer-sizhi-vec', 'sizhiVec'],
      ['chk-layer-chgis', 'chgis'],
      ['chk-layer-fangyu', 'fangyu'],
      ['chk-layer-sizhi', 'sizhi'],
      ['chk-layer-verif', 'verif'],
      ['chk-layer-counties', 'counties'],
    ];
    binds.forEach(([id, key]) => {
      const chk = $(id);
      if (!chk) return;
      chk.addEventListener('change', () => {
        state.layers[key] = chk.checked;
        applyLayerVisibility();
        if (key === 'verif') {
          renderFus();
        } else if (key === 'counties') {
          lastCountyVisible = state.layers.counties && camera.k >= COUNTY_MIN_ZOOM;
          lastCountyLabelVisible = state.layers.counties && camera.k >= COUNTY_LABEL_ZOOM;
          renderCounties();
        }
      });
    });

    // Optional local GeoJSON override (browser-side only; never uploaded)
    const fileInp = $('inp-chgis-file');
    const clearBtn = $('btn-clear-chgis');
    if (fileInp) {
      fileInp.addEventListener('change', () => {
        const f = fileInp.files && fileInp.files[0];
        if (!f) return;
        const reader = new FileReader();
        reader.onload = () => {
          try {
            const parsed = JSON.parse(String(reader.result));
            const features = parsed.features || [];
            if (!features.length) throw new Error('FeatureCollection に features がありません');
            state.chgisData = {
              meta: Object.assign({ loaded: true, source: f.name, baseline_year: null }, parsed.meta || {}),
              features,
            };
            state.layers.chgis = true;
            if ($('chk-layer-chgis')) $('chk-layer-chgis').checked = true;
            renderChgisLayer();
            renderDataModal();
          } catch (err) {
            alert('GeoJSON の読込に失敗しました: ' + err.message);
          } finally {
            fileInp.value = '';
          }
        };
        reader.readAsText(f, 'utf-8');
      });
    }
    if (clearBtn) {
      clearBtn.addEventListener('click', () => {
        state.chgisData = CHGIS_BUILTIN;
        renderChgisLayer();
        renderDataModal();
      });
    }
  }

  /* ---------- Font scale widget ---------- */
  function setupFontWidget() {
    const inp = $('inp-font-scale'), lbl = $('lbl-font-scale');
    inp.addEventListener('input', () => {
      state.fontScale = parseInt(inp.value, 10) / 100;
      lbl.textContent = inp.value + '%';
      applyScale();
      resolveLabelCollisions();
    });
  }
  function stepFont(delta) {
    const inp = $('inp-font-scale'), lbl = $('lbl-font-scale');
    let v = Math.max(60, Math.min(170, parseInt(inp.value, 10) + (delta || 0)));
    inp.value = v;
    state.fontScale = v / 100;
    lbl.textContent = v + '%';
    applyScale();
    resolveLabelCollisions();
  }

  /* ---------- Source & Verification Modal (with synced detailed notice & missing_directions_breakdown) ---------- */
  function renderDataModal() {
    const t = (RG.meta && RG.meta.totals) || {};
    const mdb = (RG.meta && RG.meta.missing_directions_breakdown) || null;
    const lm = LAYER_META || {};
    const body = $('data-modal-body');

    let breakdownHtml = '';
    if (mdb) {
      const ov = mdb.overlap_with_unverified_coords || {};
      const cd = mdb.core_vol_vs_sizhi_diff || {};
      const rs = mdb.reason_structural || {};
      const rp = mdb.reason_parser_review || {};
      const rows = []
        .concat((mdb.legacy_5 || []).map((x) => ({ ...x, group: '旧5件' })))
        .concat((mdb.restored_7 || []).map((x) => ({ ...x, group: '新規7件' })));

      const rowHtml = rows.map((r) => {
        const vlabel = r.vol ? `卷${r.vol}` : (r.appendix_vol ? `附卷${r.appendix_vol}` : '—');
        const stLabel = r.source_status === 'partial_no_distance' ? '至先・程のみ（里数なし）' : '独立四至なし';
        return `<tr><td>${esc(r.group)}</td><td>${esc(r.province)}／${esc(r.unit)}</td><td>${esc(vlabel)}</td><td>${esc(stLabel)}</td><td>${esc(r.note || '—')}</td></tr>`;
      }).join('');

      breakdownHtml =
        `<h3 style="color:var(--vermilion);font-size:13px;margin:12px 0 4px;">四至欠損 ${mdb.total}件の内訳（<code>missing_directions_breakdown</code> 自動同期）</h3>` +
        `<p class="muted-note" style="margin:2px 0 6px;">` +
          `旧171府州側：<strong>${mdb.legacy_5_count}件</strong> ／ 追加復元ユニット側：<strong>${mdb.restored_7_count}件</strong> ｜ ` +
          `構造的欠損：<strong>${rs.count || 0}件</strong>（独立四至なし ${rs.no_sizhi_same_city_or_ref_count || 0}・土司里数なし ${rs.tusi_boundary_no_li_count || 0}） ／ パーサー要確認：<strong>${rp.count || 0}件</strong><br/>` +
          `本巻照合済（${cd.core_vol_count || 0}）と四至数値照合済（${cd.sizhi_verified_count || 0}）の差分：<strong>${cd.diff_count || 0}件</strong> ｜ ` +
          `座標未確認（${ov.unverified_coords_count || 0}）との重複：<strong>${ov.intersection_count || 0}件</strong>（四至欠損のみ ${ov.missing_sizhi_only_count || 0}件）` +
        `</p>` +
        `<table class="audit-table"><thead><tr><th>区分</th><th>部／ユニット</th><th>巻</th><th>状態</th><th>Wikisource原文根拠</th></tr></thead><tbody>${rowHtml}</tbody></table>`;
    }

    const cm = CHGIS_BUILTIN ? (CHGIS_BUILTIN.meta || {}) : {};
    let chgisNoteHtml = '';
    if (state.chgisData && state.chgisData === CHGIS_BUILTIN) {
      chgisNoteHtml =
        `<strong>明代両京十三省 概略境界（オープンライセンス・デフォルトON）</strong>：` +
        `読込済 <strong>${state.chgisData.features.length}省</strong>（北直隷・南直隷・山東・山西・河南・陝西・四川・湖廣・江西・浙江・福建・廣東・廣西・雲南・貴州）。` +
        `出典：<a href="${esc(cm.source_url || 'https://commons.wikimedia.org/wiki/File:China_Ming-Dynastie_zh-Hant.svg')}" target="_blank" rel="noopener noreferrer">Wikimedia Commons「China Ming-Dynastie zh-Hant」</a>` +
        `（Furfur 作、<a href="${esc(cm.license_url || 'https://creativecommons.org/licenses/by-sa/4.0/')}" target="_blank" rel="noopener noreferrer">CC BY-SA 4.0</a>。` +
        `Jason22「Ming Dynasty Administrative division.jpg」CC BY 2.5 に基づく原図を、両京十三省の面抽出・30制御点による緯経度へのジオリファレンス・簡略化により改変した派生データです）。` +
        `原図の年代表示は${esc(cm.source_period || '1407–1428年頃')}で、交州・奴兒干都司・遼陽都司・哈密・烏斯藏都司・朵甘都司は除外しています。` +
        `1600年時点の厳密な境界を示すものではなく、概略境界としてご利用ください。`;
    } else if (state.chgisData) {
      chgisNoteHtml =
        `<strong>外部GeoJSONレイヤー（ローカル読込で上書き中）</strong>：読込済 ${state.chgisData.features.length}件` +
        `（${esc((state.chgisData.meta && state.chgisData.meta.source) || 'ローカルGeoJSON')}）。` +
        `「出典レイヤー」→「既定に戻す」で同梱の明代両京十三省レイヤーに戻せます。`;
    } else {
      chgisNoteHtml =
        `<strong>明代両京十三省 概略境界</strong>：未読込。「出典レイヤー」→「ローカルGeoJSONで上書き」から任意のGeoJSONを重ね表示できます。`;
    }

    const typeCounts = {};
    (RG.provinces || []).forEach((p) => (p.states || []).forEach((s) => {
      const k = s.unit_type || '府';
      typeCounts[k] = (typeCounts[k] || 0) + 1;
    }));
    const typeSummary = Object.entries(typeCounts).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${k}${v}`).join('・');

    // 要考証55件の分類（座標未登録7＋現代比定地の要確認48）
    const nvb = (RG.meta && RG.meta.needs_verification_breakdown) || null;
    let needsVerifNote = '';
    if (nvb) {
      const unvNames = (nvb.unverified_coords_units || []).map((x) => x.split('/').pop()).join('・');
      const provCounts = (nvb.by_province || []).map((x) => `${x.province}${x.count}`).join('・');
      needsVerifNote =
        `「要考証」は比定の誤りを意味するものではなく、座標が概略値であることや遷治・水没・同城・現代市中心との乖離・羈縻土府等の確認を要する項目を示します。` +
        `要考証<strong>${nvb.total || 0}件</strong>は、座標未登録（地図非表示）<strong>${nvb.unverified_coords_count || 0}件</strong>` +
        `（${esc(unvNames)}）と、現代比定地はあるが要確認の` +
        `<strong>${nvb.coord_review_count || 0}件</strong>（部別：${esc(provCounts)}）の合計です。個別理由は各府州カードの座標・境界欄に表示しています。`;
    } else {
      needsVerifNote =
        `要考証<strong>${t.needs_verification_coords || 0}件</strong>は、座標未確定の<strong>${t.unverified_coords || 0}件</strong>を含みます。`;
    }

    // 形勢論204件（トップレベル府州203＋順寧府の屬州・雲州1）
    const xsObj = (SG && SG.xingshi) || {};
    const xsTotal = (SG && SG.meta && SG.meta.xingshi_extracted) || Object.keys(xsObj).length;
    const xsSubCount = (SG && SG.meta && typeof SG.meta.xingshi_subordinate_count === 'number')
      ? SG.meta.xingshi_subordinate_count
      : (Object.keys(xsObj).includes('雲南|雲州') ? 1 : 0);
    const xsTopCount = Math.max(0, xsTotal - xsSubCount);
    const campaignList = (SG && Array.isArray(SG.campaigns))
      ? SG.campaigns.map((c) => `${c.name}（${c.years || '年未詳'}）`).join('、')
      : '';
    const eraCounts = (SG && Array.isArray(SG.eras))
      ? SG.eras.map((e) => `${e.label}${(SG.sites || []).filter((s) => (s.eras || []).includes(e.id)).length}`).join('・')
      : '';
    const eraTagTotal = (SG && Array.isArray(SG.sites))
      ? SG.sites.reduce((n, s) => n + (Array.isArray(s.eras) ? s.eras.length : 0), 0)
      : 0;
    const eraOverlap = (SG && Array.isArray(SG.sites)) ? Math.max(0, eraTagTotal - SG.sites.length) : 0;
    const appBuild = (document.querySelector('meta[name="app-build"]') || {}).content || '';
    const mismatchNames = [];
    (RG.provinces || []).forEach((p) => (p.states || []).forEach((s) => {
      if (s.count_verification && s.count_verification.status === 'mismatch') mismatchNames.push(`${p.name}／${s.name}`);
    }));

    body.innerHTML =
      `<h3 style="color:var(--vermilion);font-size:13px;margin:0 0 6px;">出典・データ処理に関する注記</h3>` +
      `<ul style="margin:0 0 10px;padding-left:18px;">` +
        `<li><strong>底本・対象範囲：</strong>顧祖禹『讀史方輿紀要』に基づく明代天下輿図（<a href="${esc((RG.meta && RG.meta.source_url) || 'https://zh.wikisource.org/wiki/讀史方輿紀要')}" target="_blank" rel="noopener noreferrer">Wikisource</a> 目次 revid: <code>${esc(RG.meta && RG.meta.source_toc_revid)}</code>）。旧171府州に直隸州・太平府・鎮衛等41ユニットを加えた全<strong>${t.units || 0}ユニット</strong>（本巻${t.core_vol_units || 0}・附巻${t.appendix_vol_units || 0}、屬州${t.sub_prefectures || 0}・屬縣${(t.counties || 0).toLocaleString()}・衛所${t.garrisons || 0}・羈縻衛${t.jimi_wei || 0}・羈縻土司${t.jimi_tusi || 0}）。</li>` +
        `<li><strong>集計基準：</strong>府州・鎮衛の内訳は${esc(typeSummary || '—')}。各件数は封域巻（巻10〜123）の記載に基づく抽出集計で、『明史』地理志の府159・州240・縣1,144（一説に1,214）とは底本・年代・集計単位が異なるため一致しません。屬州${t.sub_prefectures || 0}には、卷113封域で順寧府の屬州（順寧府「屬州一」）として列挙され卷118本文に「屬順寧府」と明記される雲州を含みます（トップレベル府州からは除外し、四至等の詳細を順寧府の屬州項目へ保持）。雲南附巻（卷119）の7件は附巻ユニット、卷112（安南等の外國附考）は両京十三省の外側にあたるため集計対象外です。地図の基準年は1600年（明・萬曆28年）で、府州名は明代の改置（尋甸府＝成化十二年改置、遵義府・平越軍民府＝播州の役後）を反映しています。</li>` +
        `<li><strong>衛所・土司の数え方：</strong>封域注記の「在郭內」「別見」「附見」に記された衛所も、原典の該当注記・詳細巻の見出しに基づいて抽出しています。遼東都司＝屬衛25（定遼五衛・東寧衛・廣寧三衛・廣寧後屯衛・廣寧左屯衛・遼海衛等の同城衛を含む）・屬州2（自在州・安樂州。卷37の見出しは「安東州」）、萬全都司＝現役屬衛15・屬所3（同城4衛・別見4衛・龍門所・廣昌所・美峪所）で、興和所（卷18「今所廢」）・舊開平衛・舊大寧衛は現役集計外の舊・廢衛所として別記、陝西行都司＝甘州五衛に分けた12衛（封域注記は「屬衛七」だが同巻一覧8衛・卷63本文12衛）・屬所4・羈縻衛5、四川行都司＝屬衛6・屬所8・長官司5としています。貴州の普安衛・五開衛・安莊衛・畢節衛・赤水衛の「屬所」15（樂民・平夷等）は羈縻土司ではなく千戶所として収録。封域一覧で「左能寨落恐甸」と連結された臨安府の土司は、卷115の見出し（左能寨長官司・落恐甸長官司）に従い2件に分割しています。屬州${t.sub_prefectures || 0}は遼東都司の2州を含みます。</li>` +
        `<li><strong>解析・監査方針：</strong>巻番号のズレ修正、屬州・屬縣・衛所の分離、四至と里程の抽出を行ったうえで、原文にない数値の推測補完は行っていません。各ユニットの<code>count_verification</code>は封域注記の宣言数（州・縣・衛・所・土司）と抽出リスト（屬州・屬縣・現役衛所・羈縻土司）を照合したものです。底本側の缺字・誤記疑い（京師・南京里程フラグ<strong>${t.capital_flags || 0}件</strong>、封域記載差<strong>${t.count_mismatches || 0}件</strong>${mismatchNames.length ? `：${esc(mismatchNames.join('、'))}` : ''}）、および独立した四至里数記述のない項目（全${t.units || 0}中<strong>${t.sizhi_missing || 0}件</strong>）は未確認・要照合フラグとして保持しています。記載差のあるものは注記と同巻一覧の食い違い、または注記と詳細巻の記載差で、抽出漏れではありません。</li>` +
        `<li><strong>位置・境界の信頼度：</strong>${needsVerifNote}境界線（部の凸包・四至里程ポリゴン）は可視化用の参考表示（自動生成仮ポリゴン・非外部史料）であり、厳密な史料境界を確定するものではありません。</li>` +
        `<li><strong>免責事項：</strong>本ページの解析結果・集計値・地図描画の正確性や完全性は保証しません。研究・刊行等に利用される場合は、必ず各巻の原文および校勘記と突き合わせてください。</li>` +
      `</ul>` +
      `<div class="stat-grid">` +
        `<div class="stat-cell"><div class="stat-num">${t.provinces || 15}</div><div class="stat-lbl">方輿紀要（部）</div></div>` +
        `<div class="stat-cell"><div class="stat-num">${t.units || 0}</div><div class="stat-lbl">府州・鎮衛</div></div>` +
        `<div class="stat-cell"><div class="stat-num">${t.sub_prefectures || 0}</div><div class="stat-lbl">屬州（分離）</div></div>` +
        `<div class="stat-cell"><div class="stat-num">${(t.counties || 0).toLocaleString()}</div><div class="stat-lbl">屬縣（分離）</div></div>` +
        `<div class="stat-cell"><div class="stat-num">${t.garrisons || 0}</div><div class="stat-lbl">衛所（分離）</div></div>` +
        `<div class="stat-cell"><div class="stat-num">${t.jimi_wei || 0}</div><div class="stat-lbl">羈縻衛</div></div>` +
        `<div class="stat-cell"><div class="stat-num">${t.jimi_tusi || 0}</div><div class="stat-lbl">羈縻・土司</div></div>` +
        `<div class="stat-cell"><div class="stat-num">${t.sizhi_verified || 0}</div><div class="stat-lbl">四至照合済</div></div>` +
        `<div class="stat-cell"><div class="stat-num">${t.sizhi_missing || 0}</div><div class="stat-lbl">四至欠損</div></div>` +
      `</div>` +
      breakdownHtml +
      `<h3 style="color:var(--vermilion);font-size:13px;margin:10px 0 4px;">背景レイヤー出典</h3>` +
      `<ul style="margin:0;padding-left:18px;">` +
        `<li><strong>地形陰影</strong>：${esc(lm.terrain ? lm.terrain.source : 'assets/terrain_relief.webp')}（2320×1560、59.92°E–148.08°E / 10.44°N–57.04°N に再投影した概略背景）</li>` +
        `<li><strong>現代省界</strong>：${esc(lm.modern_provinces ? lm.modern_provinces.source : '現代省界データ')}（参考用）</li>` +
        `<li><strong>明代水系</strong>：${esc(lm.hydro_geometry ? lm.hydro_geometry.source : 'Natural Earth（Public Domain）＋1600年基準流路補正')}</li>` +
        `<li><strong>山川ラベル</strong>：${esc(lm.hydro_labels ? lm.hydro_labels.source : '『讀史方輿紀要』準拠・繁體字統一（Public Domain）')}</li>` +
        `<li><strong>原文四至ベクトル（デフォルトON）</strong>：『讀史方輿紀要』の点・方位・里数を忠実に描画（実線＝収録治所へ連結、破線＝方位角投影）。</li>` +
        `<li><strong>底本・ライセンス一覧</strong>：コードおよび編集部解説は MIT License（リポジトリ直下 <code>LICENSE</code> 参照）。Wikisource 原典本文はパブリックドメイン、ページ編集・構成は CC BY-SA 4.0。CHGIS v6 本体は再配布不可ライセンスのため未同梱（ローカル上書き機能 <code>scripts/import_chgis.py</code> のみ提供）。</li>` +
        `<li>${chgisNoteHtml}</li>` +
        (CP && CP.meta ? `<li><strong>属県ポイントレイヤー（デフォルトOFF・拡大${COUNTY_MIN_ZOOM}×以上で表示）</strong>：配置済<strong>${CP.meta.placed_count.toLocaleString()} / 全${CP.meta.total.toLocaleString()}属県</strong>（府直轄${CP.meta.direct_fu_count}・州配下${CP.meta.under_zhou_count}）／内訳：照合済 <strong>${CP.meta.coords_verified}</strong>・要考証配置 <strong>${CP.meta.needs_verification - CP.meta.unverified_null}</strong>・未配置非表示 <strong>${CP.meta.unverified_null}</strong>（<code>needs_verification</code> 計${CP.meta.needs_verification}）。出典：${esc(CP.meta.source)}</li>` : '') +
        (SG ? `<li><strong>形勢・戦史レイヤー（初期表示OFF・左上「⚔ 戦役 ${SG.campaigns.length}件」からもON可）</strong>：形勢論 <strong>${xsTotal}</strong>件（トップレベル府州<strong>${xsTopCount}</strong>＋順寧府の屬州・雲州<strong>${xsSubCount}</strong>。Wikisource原文から自動抽出・OpenCC s2t 正規化、日本語要約 gist は全抽出項目に人手付与）／史跡 <strong>${SG.sites.length}</strong>件（古戦場・関隘・城塞・渡河点。うち局地戦・史跡 <strong>${SG.sites.filter((s) => s.local).length}</strong>件）／戦役 <strong>${SG.campaigns.length}</strong>件（パネルと同一の収録データから生成／時代<strong>${SG.eras.length}</strong>区分・子区分<strong>${SG.eras.reduce((n, e) => n + (e.subEras || []).length, 0)}</strong>${campaignList ? `：${esc(campaignList)}` : ''}）。「すべて」は全史跡を薄く表示（ルートなし。低倍率では主要のみ、拡大${SG_SITE_ALL_ZOOM}×以上で全件）、時代選択では該当史跡とその時代の戦役ルートを細い破線で背景表示、戦役選択では選択戦役のルートのみ太い実線＋矢印＋番号＋アニメーションで表示し同時代の他戦役を薄い背景にします（他時代は生成しません）。史跡914件はすべて『讀史方輿紀要』に地名・記事の記載がある地点で、原典抜粋は紀要本文（ビルド時に原文と部分一致を検証）、年・対戦勢力・結果・位置には正史等による補完を含みます。史跡は戦役構成地点${SG.sites.filter((s) => !s.local).length}件と局地戦・史跡${SG.sites.filter((s) => s.local).length}件に分かれ、後者は進軍ルートを持たない地点です。史跡には複数の時代タグを持つものがあり、時代別件数は延べ数で合計が史跡数（${SG.sites.length}件）を超えます（${esc(eraCounts)}＝延べ${eraTagTotal}、重複${eraOverlap}）。同一・近接座標でも別の地名・事件・時代は別項目として登録し、名称が完全に同じ重複はありません。史跡・戦役には年・対戦勢力・結果・出典巻・府州キー・原典抜粋・位置確度・ルート根拠（原文記述／地形推定）を付与しています。背景地図・座標は明代基準の比定であり、時代別レイヤーは戦史・要衝の抽出表示で当時の国境線・勢力範囲ではありません。${esc((SG.meta && SG.meta.note) || '')}</li>` : '') +
      (appBuild ? `<li><strong>表示データ版：</strong><code>${esc(appBuild)}</code>（キャッシュ更新の確認用）</li>` : '') +
      `</ul>`;
  }

  function setupModal() {
    renderDataModal();
    $('act-data-modal').addEventListener('click', () => $('data-modal').classList.remove('is-hidden'));
    $('act-close-modal').addEventListener('click', () => $('data-modal').classList.add('is-hidden'));
    $('data-modal').addEventListener('click', (ev) => { if (ev.target.id === 'data-modal') $('data-modal').classList.add('is-hidden'); });
  }

  /* ---------- Init ---------- */
  function init() {
    renderHeaderChips();
    renderBase();
    renderChgisLayer();
    renderAllProvinceRegions();
    setProvince(ALL_PROV);
    setupSearch();
    setupZoom();
    setupLayerPanel();
    setupStrategyUI();
    setupFontWidget();
    setupModal();

    // 右パネル上部のクイック絞り込み（すべて／形勢論あり／戦史あり）
    const sideFilters = $('side-quick-filters');
    if (sideFilters) sideFilters.addEventListener('click', (ev) => {
      const btn = ev.target.closest('[data-side-filter]');
      if (!btn || btn.disabled) return;
      const id = btn.getAttribute('data-side-filter') || '';
      state.sideFilter = id === '' ? null : (state.sideFilter === id ? null : id);
      renderSidebar();
      if (state.sideFilter) {
        const aside = $('chronicle-pane');
        if (aside) {
          try { aside.scrollTo({ top: 0, behavior: SG_REDUCED_MOTION ? 'auto' : 'smooth' }); }
          catch (e) { aside.scrollTop = 0; }
        }
      }
    });

    $('act-prov-prev').addEventListener('click', () => setProvince(state.activeProv - 1));
    $('act-prov-next').addEventListener('click', () => setProvince(state.activeProv + 1));
    $('act-close-card').addEventListener('click', (ev) => {
      ev.stopPropagation();
      state.selectedFu = null;
      state.selectedCounty = null;
      highlightActiveProvinceRegion();
      renderFus();
      renderCounties();
      renderSidebar();
      renderFuCard();
    });
    $('act-dock-card').addEventListener('click', (ev) => {
      ev.stopPropagation();
      state.dockInSidebar = true;
      renderFuCard();
    });
    $('act-font-dec').addEventListener('click', () => stepFont(-5));
    $('act-font-inc').addEventListener('click', () => stepFont(5));

    window.addEventListener('resize', () => {
      if (state.selectedFu != null) renderFuCard();
      else layoutStrategyOverlays();
      resolveLabelCollisions();
      updateStrategySiteVisibility();
    });

    applyCamera();
  }

  document.addEventListener('DOMContentLoaded', init);
})();
