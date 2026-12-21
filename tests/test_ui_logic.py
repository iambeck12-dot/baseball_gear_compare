#!/usr/bin/env python3
"""index.html 프론트 로직 테스트 (quickjs + 최소 DOM 스텁).

- 7개 품목 탭·정렬(낮은/높은 가격순·인기순)·성인/유소년 필터
- 슬림 카드: 몰로 바로 가는 링크가 카드에 없고, 클릭 시 상세 비교 창이 열림
- 상세 비교 창: 몰별 금액 리스트 + 몰 이동 링크 + 일별 가격 추이(1일치/다일치 오름·내림·유지)
`python3 -m unittest discover -s tests` 로 실행한다. (quickjs 없으면 건너뜀)
"""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "index.html").read_text(encoding="utf-8")

try:
    import quickjs  # type: ignore
except Exception:  # pragma: no cover
    quickjs = None


HARNESS_JS = r"""
var __els = {};
var __tabs = [];
var __ageBtns = [];
class El {
  constructor(id) {
    this.id = id || '';
    this.innerHTML = '';
    this.textContent = '';
    this.value = '';
    this.hidden = false;
    this.style = {};
    this.dataset = {};
    this.attrs = {};
    this.scrollTop = 0;
    this.offsetTop = 0;
    this._cls = new Set();
    this.listeners = {};
    const self = this;
    this.classList = {
      add: function(){ for (var i=0;i<arguments.length;i++) self._cls.add(arguments[i]); },
      remove: function(){ for (var i=0;i<arguments.length;i++) self._cls.delete(arguments[i]); },
      toggle: function(c, f){ var on = (f === undefined) ? !self._cls.has(c) : !!f; if (on) self._cls.add(c); else self._cls.delete(c); return on; },
      contains: function(c){ return self._cls.has(c); }
    };
  }
  addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return (k in this.attrs) ? this.attrs[k] : null; }
  querySelector(sel) { return sel === '.cnt' ? (this._cnt || (this._cnt = new El('cnt'))) : null; }
  querySelectorAll() { return []; }
  closest() { return null; }
  scrollTo() {}
  click() { var fns = this.listeners.click || []; for (var i = 0; i < fns.length; i++) fns[i]({ target: this }); }
  remove() {}
}
function __el(id) { return __els[id] || (__els[id] = new El(id)); }
__el('detailBody'); __el('list'); __el('countLine'); __el('hint'); __el('activeChips');
__el('filterPanel').hidden = true;
__el('filterCount').hidden = true;
['야구화','배팅장갑','글러브','배트','헬멧','보호대','기타용품','wish'].forEach(function(t){
  var b = new El('tab_' + t); b.dataset.tab = t; __tabs.push(b);
});
['', '성인', '유소년'].forEach(function(a){ var b = new El('age_' + a); b.dataset.age = a; __ageBtns.push(b); });
var document = {
  getElementById: __el,
  querySelector: function(sel){ return __el('qs:' + sel); },
  querySelectorAll: function(sel){
    if (sel === '#tabs .tab') return __tabs;
    if (sel === '#ageSeg button') return __ageBtns;
    return [];
  },
  addEventListener: function(){},
  createElement: function(){ return new El('created'); },
  body: { appendChild: function(){}, style: {} }
};
var localStorage = {
  _d: {},
  getItem: function(k){ return (k in this._d) ? this._d[k] : null; },
  setItem: function(k, v){ this._d[k] = String(v); }
};
var window = {
  addEventListener: function(){},
  scrollTo: function(){}
};
var navigator = {};
var fetch = function(){ return Promise.resolve({ ok: true, json: function(){ return Promise.resolve({}); } }); };
var Blob = function(){};
var URL = { createObjectURL: function(){ return 'blob:x'; }, revokeObjectURL: function(){} };
var setTimeout = function(){ return 0; };
var clearTimeout = function(){};
"""


def build_script(gear: dict, status: dict, history: dict) -> str:
    m = re.search(r"<script>(.*)</script>", HTML, re.S)
    script = m.group(1)
    old = "  loadStore();\n  prepareGroups();\n  renderAll();\n  loadData(false);"
    assert old in script, "start block not found in index.html"
    new = (
        "  loadStore();\n"
        "  state.gear = __TEST_DATA__.gear; state.status = __TEST_DATA__.status; state.history = __TEST_DATA__.history; state.historyLoaded = true;\n"
        "  prepareGroups();\n"
        "  migrateWishlist();\n"
        "  renderAll();\n"
        "  var __api = window.__api = { state: state, renderAll: renderAll, renderHeader: renderHeader, renderToolbar: renderToolbar, renderList: renderList, "
        "filteredGroups: filteredGroups, openDetail: openDetail, closeDetail: closeDetail, renderDetail: renderDetail, "
        "prepareGroups: prepareGroups, sizesHtml: sizesHtml, PAGE_SIZE: PAGE_SIZE, "
        "groupHistorySeries: groupHistorySeries, trendInfo: trendInfo, trendChartSvg: trendChartSvg, "
        "bestCtx: bestCtx, toggleWish: toggleWish, safeUrl: safeUrl, trendForGroup: trendForGroup, mallRowDetailHtml: mallRowDetailHtml, "
        "els: __els, tabs: __tabs, ageBtns: __ageBtns };\n"
    )
    script = script.replace(old, new)
    data = json.dumps({"gear": gear, "status": status, "history": history}, ensure_ascii=False)
    return HARNESS_JS + "\nvar __TEST_DATA__ = " + data + ";\n" + script


def make_test_data():
    """통합 테스트로 모은 표본 데이터에 3몰 비교·다일 이력을 넣어 만든 테스트 데이터."""
    sample = json.loads((ROOT / "tests" / "fixtures" / "gear_sample.json").read_text(encoding="utf-8"))
    status = json.loads((ROOT / "tests" / "fixtures" / "status_sample.json").read_text(encoding="utf-8"))
    items = [it for it in sample["items"] if not it.get("stale")]
    # 1) 3몰 비교가 되는 그룹 하나 만들기: jjangbaseball 글러브 1개를 복제해 야구메타·스타디움샵 상품 추가
    base = next(it for it in items if it["mall"] == "jjangbaseball" and it["category"] == "글러브")
    base["group_id"] = "glove:TESTGROUP"
    clone_a = dict(base)
    clone_a.update({"id": "baseballmeta:TESTA", "mall": "baseballmeta", "mall_name": "야구메타", "goods_no": "TESTA",
                    "price": base["price"] - 5000, "total": base["total"] - 5000,
                    "url": "https://baseballmeta.com/goods/goods_view.php?goodsNo=TESTA", "popular_rank": 1})
    clone_b = dict(base)
    clone_b.update({"id": "yagooshop:TESTB", "mall": "yagooshop", "mall_name": "스타디움샵", "goods_no": "TESTB",
                    "price": base["price"] + 3000, "total": base["total"] + 3000, "sold_out": False,
                    "url": "https://www.yagooshop.com/goods/goods_view.php?goodsNo=TESTB", "popular_rank": None})
    items.extend([clone_a, clone_b])
    # 2) 같은 그룹에 다일 이력(내림세): 12.19 55,000 → 12.20 52,000 → 12.21 현재 최저가
    cur = min(clone_a["total"], base["total"], clone_b["total"])
    history = {"version": 1, "latest": {}, "lowest": {}, "series": {
        "baseballmeta:TESTA": [
            {"d": "2026-12-19", "p": 87000, "t": 90000},
            {"d": "2026-12-20", "p": 84000, "t": 87000},
            {"d": "2026-12-21", "p": clone_a["price"], "t": clone_a["total"]},
        ],
        "jjangbaseball:" + base["goods_no"]: [
            {"d": "2026-12-19", "p": base["price"] + 6000, "t": base["total"] + 6000},
            {"d": "2026-12-21", "p": base["price"], "t": base["total"]},
        ],
        # 3) 오름세 그룹용: 헬멧 jjangbaseball 상품
        # (아래 test_ 에서 별도로 세팅)
    }}
    # 3) 오름세/유지/1일치 그룹: 헬멧 그룹 하나에 각각 이력
    helmets = [it for it in items if it["category"] == "헬멧"]
    h_up = helmets[0]
    h_up["group_id"] = "helmet:UP"
    h_up["total"] = 50000
    history["series"][h_up["id"]] = [{"d": "2026-12-19", "p": 40000, "t": 44000}, {"d": "2026-12-20", "p": 45000, "t": 49000}, {"d": "2026-12-21", "p": 46000, "t": 50000}]
    h_flat = helmets[1] if len(helmets) > 1 else None
    if h_flat:
        h_flat["group_id"] = "helmet:FLAT"
        history["series"][h_flat["id"]] = [{"d": "2026-12-20", "p": h_flat["price"], "t": h_flat["total"]}, {"d": "2026-12-21", "p": h_flat["price"], "t": h_flat["total"]}]
    h_one = helmets[2] if len(helmets) > 2 else None
    if h_one:
        h_one["group_id"] = "helmet:ONE"
        history["series"][h_one["id"]] = [{"d": "2026-12-21", "p": h_one["price"], "t": h_one["total"]}]
    gear = {"version": 2, "updated_at": "2026-12-21T18:30:00+09:00", "collected_date": "2026-12-21",
            "categories": sample["categories"], "malls": sample["malls"], "excluded_malls": sample.get("excluded_malls", []),
            "items": items}
    history["updated_at"] = "2026-12-21T18:30:00+09:00"
    return gear, status, history


@unittest.skipIf(quickjs is None, "quickjs not installed")
class UiLogicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gear, cls.status, cls.history = make_test_data()
        cls.ctx = quickjs.Context()
        cls.script = build_script(cls.gear, cls.status, cls.history)
        cls.ctx.eval(cls.script)

    def js(self, code):
        return self.ctx.eval(code.replace('__api', 'window.__api'))

    def jval(self, expr):
        """JS 표현식 결과를 JSON으로 받아 Python 객체로 돌려준다."""
        return json.loads(self.ctx.eval('JSON.stringify(' + expr.replace('__api', 'window.__api') + ')'))

    def test_01_all_seven_tabs_and_excluded_mall(self):
        tabs = self.jval("__api.tabs.map(function(b){return b.dataset.tab;})")
        self.assertEqual(tabs[:7], ["야구화", "배팅장갑", "글러브", "배트", "헬멧", "보호대", "기타용품"])
        self.assertIn("wish", tabs)
        badges = self.js("__api.els['mallBadges'].innerHTML")
        for name in ["짱베이스볼", "야구메타", "스타디움샵", "야구랜드", "야구일번지", "야구백화점", "야수베이스볼 · 수집 제외"]:
            self.assertIn(name, badges)

    def test_02_slim_card_has_no_direct_mall_link(self):
        self.js("__api.state.tab='글러브'; __api.state.sort='compare'; __api.renderToolbar(); __api.renderList();")
        html = self.js("__api.els['list'].innerHTML")
        self.assertIn("data-open=", html)
        self.assertIn("card-wish", html)
        self.assertIn("몰별 가격·차트 보기", html)
        self.assertNotIn("보러가기", html)
        self.assertNotIn("타 몰 비교", html)
        # 카드 영역에는 외부 쇼핑몰 링크(href="http...)가 없어야 한다
        self.assertNotRegex(html, r'href="https?://')

    def test_03_sort_price_asc_desc_and_popular(self):
        self.js("__api.state.tab='헬멧'; __api.state.sort='total'; __api.state.age=''; __api.state.hideSoldout=true; __api.renderToolbar(); __api.renderList();")
        totals = self.jval("__api.filteredGroups().map(function(r){return r.ctx.total;})")
        self.assertGreater(len(totals), 3)
        self.assertEqual(totals, sorted(totals))
        self.js("__api.state.sort='total_desc'; __api.renderToolbar(); __api.renderList();")
        totals = self.jval("__api.filteredGroups().map(function(r){return r.ctx.total;})")
        self.assertEqual(totals, sorted(totals, reverse=True))
        self.js("__api.state.sort='popular'; __api.renderToolbar(); __api.renderList();")
        ranks = self.jval("__api.filteredGroups().map(function(r){return r.g.popularRank;})")
        known = [r for r in ranks if r is not None]
        self.assertTrue(known, "인기순 순위가 있는 상품이 있어야 한다")
        self.assertEqual(known, sorted(known))
        # 인기순 정보가 없는 상품은 뒤에
        first_none = next((i for i, r in enumerate(ranks) if r is None), len(ranks))
        self.assertTrue(all(r is None for r in ranks[first_none:]))
        hint = self.js("__api.els['hint'].innerHTML")
        self.assertIn("인기순", hint)
        self.assertIn("sort=sellcnt", hint)

    def test_04_age_filter(self):
        self.js("__api.state.tab='글러브'; __api.state.sort='compare'; __api.state.age='유소년'; __api.renderToolbar(); __api.renderList();")
        rows = self.js("__api.filteredGroups().length")
        total_rows = self.js("__api.state.age=''; __api.renderToolbar(); __api.filteredGroups().length")
        self.assertGreater(rows, 0)
        self.assertLess(rows, total_rows)
        self.assertIn("유소년용", self.js("__api.els['countLine'].textContent"))
        # 성인 필터: 유소년 전용 그룹은 빠져야 한다
        self.js("__api.state.age='성인'; __api.renderToolbar(); __api.renderList();")
        adult_rows = self.js("__api.filteredGroups().length")
        self.assertGreater(adult_rows, 0)
        # 필터 해제 칩
        chips = self.js("__api.els['activeChips'].innerHTML")
        self.assertIn('data-clear="age"', chips)
        self.js("__api.state.age=''; __api.renderToolbar(); __api.renderList();")

    def test_05_detail_modal_mall_list_and_links(self):
        self.js("__api.state.tab='글러브'; __api.state.age=''; __api.state.sort='compare'; __api.renderToolbar(); __api.renderList();")
        self.js("__api.openDetail('glove:TESTGROUP');")
        html = self.js("__api.els['detailBody'].innerHTML")
        for s in ["야구메타", "짱베이스볼", "스타디움샵", "이 몰에서 보기 ↗", "쇼핑몰별 금액", "일별 최저가 추이", "내림세", "tc-line"]:
            self.assertIn(s, html)
        # 몰 링크는 상세 창 안에서만, 최저가 몰(야구메타)이 먼저
        self.assertIn("https://baseballmeta.com/goods/goods_view.php?goodsNo=TESTA", html)
        self.assertIn("https://www.yagooshop.com/goods/goods_view.php?goodsNo=TESTB", html)
        self.assertLess(html.index("야구메타"), html.index("짱베이스볼"))
        self.assertLess(html.index("짱베이스볼"), html.index("스타디움샵"))
        self.assertIn("dmall best", html)
        self.assertIn("open", self.js("__api.els['detailBg'].classList.contains('open') ? 'open' : ''"))
        # 첫날 1일치 그룹 안내
        self.js("__api.openDetail('helmet:ONE');")
        html1 = self.js("__api.els['detailBody'].innerHTML")
        self.assertIn("내일 수집부터 일별 추이가 쌓입니다", html1)
        self.assertIn("첫 수집", html1)
        self.assertIn("(오늘)", html1)
        # 오름세 / 유지
        self.js("__api.openDetail('helmet:UP');")
        self.assertIn("오름세", self.js("__api.els['detailBody'].innerHTML"))
        if self.js("!!__api.state.groupById.get('helmet:FLAT')"):
            self.js("__api.openDetail('helmet:FLAT');")
            self.assertIn("유지", self.js("__api.els['detailBody'].innerHTML"))
        self.js("__api.closeDetail();")
        self.assertFalse(self.js("__api.els['detailBg'].classList.contains('open')"))

    def test_05b_unknown_shipping_not_best_and_not_in_trend(self):
        # 배송비 미확인(야구백화점) 상품이 더 싸 보여도 최저가·추세는 배송비 확인된 몰 기준이어야 한다
        res = self.jval("""(function(){
          var base = __api.state.gear.items.filter(function(it){ return it.category === '배트'; })[0];
          var g = { items: [
            Object.assign({}, base, { id: 'baseballds:X', mall: 'baseballds', mall_name: '야구백화점', price: 1000, total: 1000, shipping_unknown: true, sold_out: false, stale: false }),
            Object.assign({}, base, { id: 'jjangbaseball:Y', mall: 'jjangbaseball', mall_name: '짱베스볼', price: 5000, total: 8000, shipping_unknown: false, sold_out: false, stale: false })
          ]};
          var ctx = __api.bestCtx(g.items, '배트');
          return { firstId: ctx.first.id, unknown: ctx.shippingUnknown };
        })()""")
        self.assertEqual(res["firstId"], "jjangbaseball:Y")
        self.assertFalse(res["unknown"])

    def test_06_wishlist_kept(self):
        self.js("__api.toggleWish('glove:TESTGROUP');")
        self.assertTrue(self.js("!!__api.state.wishlist['glove:TESTGROUP']"))
        html = self.js("__api.els['list'].innerHTML")
        self.assertIn('card-wish on', html)
        self.assertIn('aria-pressed="true"', html)
        self.js("__api.toggleWish('glove:TESTGROUP');")
        self.assertFalse(self.js("!!__api.state.wishlist['glove:TESTGROUP']"))

    def test_07_chart_svg_variants(self):
        down = self.jval("__api.trendInfo([{d:'2026-12-19',v:60000},{d:'2026-12-20',v:55000},{d:'2026-12-21',v:50000}])")
        self.assertEqual(down["kind"], "down")
        up = self.jval("__api.trendInfo([{d:'2026-12-19',v:50000},{d:'2026-12-20',v:55000}])")
        self.assertEqual(up["kind"], "up")
        flat = self.jval("__api.trendInfo([{d:'2026-12-19',v:50000},{d:'2026-12-20',v:50000}])")
        self.assertEqual(flat["kind"], "flat")
        one = self.jval("__api.trendInfo([{d:'2026-12-21',v:50000}])")
        self.assertEqual(one["kind"], "first")
        self.assertIn("내일 수집부터", one["detail"])
        svg = self.js("__api.trendChartSvg([{d:'2026-12-19',v:60000},{d:'2026-12-20',v:55000},{d:'2026-12-21',v:50000}])")
        self.assertIn("<polyline", svg)
        self.assertIn("50000원", svg)
        svg1 = self.js("__api.trendChartSvg([{d:'2026-12-21',v:50000}])")
        self.assertIn("circle", svg1)
        self.assertNotIn("<polyline", svg1)

    def test_08_category_filters_for_all_categories(self):
        for tab in ["야구화", "배팅장갑", "글러브", "배트", "헬멧", "보호대", "기타용품"]:
            self.js(f"__api.state.tab='{tab}'; __api.renderToolbar(); __api.renderList();")
            html = self.js("__api.els['catFilters'].innerHTML")
            self.assertIn("select", html, tab)
            n = self.js("__api.filteredGroups().length")
            self.assertGreater(n, 0, tab)

    def test_09_source_panel_collapsed_by_default_and_toggle(self):
        # 상단 출처(몰별 건수)는 기본 접힘 1줄 토글이고, 누르면 펼쳐진다.
        self.js("__api.renderHeader();")
        self.assertTrue(self.js("__api.els['mallBadges'].hidden === true"))
        self.assertEqual(self.js("__api.els['btnSources'].getAttribute('aria-expanded')"), "false")
        summary = self.js("__api.els['sourceSummary'].textContent")
        self.assertIn("출처 ·", summary)
        self.assertIn("개 몰", summary)
        self.js("__api.els['btnSources'].click();")
        self.assertFalse(self.js("__api.els['mallBadges'].hidden === true"))
        self.assertEqual(self.js("__api.els['btnSources'].getAttribute('aria-expanded')"), "true")
        badges = self.js("__api.els['mallBadges'].innerHTML")
        self.assertIn("짱베이스볼", badges)
        self.assertIn("야수베이스볼 · 수집 제외", badges)
        # 다시 누르면 접힌다
        self.js("__api.els['btnSources'].click();")
        self.assertTrue(self.js("__api.els['mallBadges'].hidden === true"))

    def test_10_skipped_and_official_mall_display(self):
        # status 에 건너뜀(skipped) 몰과 공식몰 항목을 넣어 출처 패널과 안내 배너를 확인
        res = self.jval("""(function(){
          var st = JSON.parse(JSON.stringify(__api.state.status));
          st.malls.wilson = { name: '윌슨 코리아', ok: true, count: 12, official: true, duration_sec: 3 };
          st.malls.mizuno = { name: '미즈노 코리아', ok: false, skipped: true, skip_reason: '온라인에 야구 상품 없음', official: true, count: 0 };
          __api.state.status = st;
          var gear = __api.state.gear;
          gear.malls.push({ id: 'wilson', name: '윌슨 코리아', url: 'https://kr.wilson.com', type: 'wilson', official: true });
          __api.renderHeader();
          return {
            summary: __api.els['sourceSummary'].textContent,
            badges: __api.els['mallBadges'].innerHTML,
            banners: __api.els['banners'].innerHTML
          };
        })()""")
        self.assertIn("건너뜀 1", res["summary"])
        self.assertIn("윌슨 코리아 · 공식몰 ✓ 12건", res["badges"])
        self.assertIn("미즈노 코리아 · 공식몰 · 건너뜀", res["badges"])
        self.assertIn("온라인에 야구 상품 없음", res["badges"])
        self.assertNotIn("미즈노 코리아", res["banners"])
        # 공식몰 상품 행에는 '공식몰' 배지와 정가 기준 안내가 붙는다
        row = self.js("__api.mallRowDetailHtml({ id: 'wilson:1', mall: 'wilson', mall_name: '윌슨 코리아', is_official: true, price: 430000, total: 430000, shipping_fee: 0, shipping_unknown: false, options: [], soldout_options: [], url: 'https://kr.wilson.com/shop/detail.php?pno=ABC' }, null)")
        self.assertIn("badge official", row)
        self.assertIn("공식몰 정가 기준", row)
        # 신규 몰 상품 링크 허용, 그 외 도메인은 막는다
        for u in ["https://m.yagumania.net/product/detail.html?product_no=1", "https://m.whatbaseball.com/product/a/1/category/1/display/1/",
                  "https://m.yaguholic.com/product/detail.html?product_no=1", "https://m.ideesports.com/product/detail.html?product_no=1",
                  "https://skylinebaseball.com/product/detail.html?product_no=1", "https://www.goldballpark.co.kr/goods/goods_view.php?goodsNo=1",
                  "https://baseballm.com/goods/view?no=1", "https://kr.wilson.com/shop/detail.php?pno=ABC"]:
            self.assertEqual(self.js(f"__api.safeUrl({json.dumps(u)})"), u)
        self.assertEqual(self.js("__api.safeUrl('https://evil.example/shop')"), "#")
        self.assertEqual(self.js("__api.safeUrl('https://www.wilson.com.evil.example/')"), "#")

    def test_12_history_d2_and_basis_trend_and_hidden_filter(self):
        res = self.jval("""(function(){
          var g = { items: [{ id: 'x:1', mall: 'x', name: '테스트', price: 100000, total: 102800, shipping_unknown: false, shipping_mixed: false, shipping_estimated: true, spec_source: 'list', category: '글러브', category_key: 'glove', options: [], soldout_options: [], stale: false, sold_out: false, mall_name: 'X', attrs: {} }] };
          __api.state.history = { series: { 'x:1': [
            { d: '2026-12-19', p: 100000, t: 102800, b: 'estimated', d2: '2026-12-20' },
            { d: '2026-12-21', p: 90000, t: 92800, b: 'estimated', d2: '2026-12-21' }
          ]}};
          var s = __api.groupHistorySeries(g);
          var tr = __api.trendForGroup(g, s);
          var out = { dates: s.map(function(p){return p.d;}), kind: tr.kind };
          // 기준이 바뀐 히스토리: detail(전날) → estimated(오늘), 판매가가 같으면 변동 없음
          __api.state.history = { series: { 'x:1': [
            { d: '2026-12-20', p: 100000, t: 102800, b: 'detail' },
            { d: '2026-12-21', p: 100000, t: 100000, b: 'estimated' }
          ]}};
          var s2 = __api.groupHistorySeries(g);
          var tr2 = __api.trendForGroup(g, s2);
          out.kind2 = tr2.kind;
          return out;
        })()""")
        self.assertEqual(len(res["dates"]), 3)
        self.assertIn("2026-12-20", res["dates"])
        self.assertEqual(res["kind"], "down")
        self.assertEqual(res["kind2"], "flat")

        # 목록 수집 데이터에서 값이 거의 '미표기'인 필터(글러브 소재)는 드롭다운을 숨긴다
        self.js("""
          __api.state.gear.items.forEach(function(it){ if (it.category_key === 'glove') { it.attrs = it.attrs || {}; it.attrs.glove_material = '미표기'; it.attrs.glove_position = '내야'; } });
          __api.state.tab = '글러브'; __api.state.catFilters = {}; __api.prepareGroups(); __api.renderToolbar();
        """)
        cat_html = self.js("__api.els['catFilters'].innerHTML")
        self.assertNotIn('data-fkey="material"', cat_html)
        self.assertIn('data-fkey="position"', cat_html)

    def test_11_pagination_more_button_and_list_mode_notes(self):
        # 수천 개 상품 대비: 처음 PAGE_SIZE(40)개만 그리고 '더 보기'로 늘린다.
        self.assertEqual(self.js("__api.PAGE_SIZE"), 40)
        self.js("""
          var base = __api.state.gear.items[0];
          for (var i = 0; i < 60; i++) {
            var c = JSON.parse(JSON.stringify(base));
            c.id = 'extra:' + i; c.goods_no = 'X' + i; c.group_id = 'glove:EXTRA' + i;
            c.category = '글러브'; c.category_key = 'glove'; c.name = '테스트 글러브 ' + i;
            c.mall = 'jjangbaseball'; c.mall_name = '짱베이스볼'; c.spec_source = 'list';
            c.options = []; c.soldout_options = []; c.option_groups = []; c.extra_options = [];
            c.has_option_surcharge = false; c.shipping_unknown = false; c.shipping_estimated = true;
            c.shipping_fee = 0; c.total = c.price; c.shipping_note = '무료배송(몰 기본)';
            __api.state.gear.items.push(c);
          }
          __api.state.tab = '글러브'; __api.state.sort = 'total'; __api.state.age = ''; __api.state.brand = '';
          __api.state.priceBand = ''; __api.state.onlyDeal = false; __api.state.hideSoldout = true;
          __api.state.sizeOnly = false; __api.state.catFilters = {}; __api.state.listKey = '';
          __api.prepareGroups(); __api.renderToolbar(); __api.renderList();
        """)
        total = self.js("__api.filteredGroups().length")
        self.assertGreater(total, 40)
        html = self.js("__api.els['list'].innerHTML")
        cards = html.count('class="card gcard')
        self.assertEqual(cards, 40)
        self.assertIn('data-more="1"', html)
        self.assertIn('더 보기 (40 /', html)
        self.assertIn('맨 위로', html)
        self.assertIn('개씩 표시 중', self.js("__api.els['countLine'].textContent"))
        # '더 보기'를 누르면 표시 개수가 늘어난다(이벤트 위임 핸들러 직접 호출)
        self.js("""
          __api.els['list'].listeners.click[0]({ target: { closest: function(sel){
            return sel === '[data-more]' ? {} : null; } } });
        """)
        html2 = self.js("__api.els['list'].innerHTML")
        self.assertGreater(html2.count('class="card gcard'), 40)
        self.assertEqual(self.js("__api.state.shown"), 80)
        # 필터·정렬이 바뀌면 처음 40개부터 다시
        self.js("__api.state.sort = 'total_desc'; __api.renderList();")
        self.assertEqual(self.js("__api.state.shown"), 40)
        self.assertEqual(self.js("__api.els['list'].innerHTML").count('class="card gcard'), 40)

        # 목록 위주 수집 상품: 옵션·재고는 쇼핑몰에서 확인 안내
        row = self.js("__api.mallRowDetailHtml({ id: 'jjangbaseball:1', mall: 'jjangbaseball', mall_name: '짱베이스볼', price: 3900, total: 6700, shipping_fee: 2800, shipping_unknown: false, shipping_note: '기본 2,800원 · 49,000원 이상 무료(몰 기본)', shipping_estimated: true, spec_source: 'list', options: [], soldout_options: [], url: 'https://www.jjangbaseball.com/goods/goods_view.php?goodsNo=1' }, null)")
        self.assertIn('옵션·재고는 쇼핑몰에서 확인', row)
        self.assertIn('배송비 추정', row)
        self.assertIn('(몰 기본)', row)
        sizes = self.js("__api.sizesHtml({ category: '야구화', name: '테스트 야구화', options: [], soldout_options: [], spec_source: 'list' })")
        self.assertIn('옵션·재고는 쇼핑몰에서 확인', sizes)
        # 상세 모달에도 목록 페이지 기준 안내가 붙는다
        self.js("__api.openDetail('glove:EXTRA0');")
        dhtml = self.js("__api.els['detailBody'].innerHTML")
        self.assertIn('목록 기준', dhtml)
        self.assertIn('옵션·재고는 쇼핑몰에서 확인', dhtml)
        self.assertIn('배송비 추정', dhtml)
        self.js("__api.closeDetail();")
        # 배송비 추정·상품별 상이 몰이 경쟁 중이면 ≈ 최저가(배송비 확인 필요)로 표시한다
        approx_res = self.jval("""(function(){
          var a = { id: 'a:1', mall: 'yagumania', mall_name: '야구매니아', price: 100000, total: 103000, shipping_fee: 3000, shipping_base_fee: 3000, shipping_unknown: false, shipping_estimated: true, shipping_mixed: true, sold_out: false, stale: false };
          var b = { id: 'b:1', mall: 'jjangbaseball', mall_name: '짱베이스볼', price: 101000, total: 101000, shipping_fee: 0, shipping_base_fee: 2800, shipping_unknown: false, shipping_estimated: true, shipping_mixed: false, sold_out: false, stale: false };
          var ctx = __api.bestCtx([a, b], '글러브');
          return { approx: ctx.approx, first: ctx.first.id };
        })()""")
        self.assertTrue(approx_res["approx"])
        self.assertEqual(approx_res["first"], "b:1")


if __name__ == "__main__":
    unittest.main()
