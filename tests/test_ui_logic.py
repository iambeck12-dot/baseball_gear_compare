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
  click() {}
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
        "  state.gear = __TEST_DATA__.gear; state.status = __TEST_DATA__.status; state.history = __TEST_DATA__.history;\n"
        "  prepareGroups();\n"
        "  migrateWishlist();\n"
        "  renderAll();\n"
        "  var __api = window.__api = { state: state, renderAll: renderAll, renderToolbar: renderToolbar, renderList: renderList, "
        "filteredGroups: filteredGroups, openDetail: openDetail, closeDetail: closeDetail, renderDetail: renderDetail, "
        "groupHistorySeries: groupHistorySeries, trendInfo: trendInfo, trendChartSvg: trendChartSvg, "
        "bestCtx: bestCtx, toggleWish: toggleWish, safeUrl: safeUrl, trendForGroup: trendForGroup, "
        "els: __els, tabs: __tabs, ageBtns: __ageBtns };\n"
    )
    script = script.replace(old, new)
    data = json.dumps({"gear": gear, "status": status, "history": history}, ensure_ascii=False)
    return HARNESS_JS + "\nvar __TEST_DATA__ = " + data + ";\n" + script


def make_test_data():
    """통합 테스트로 모은 표본 데이터에 3몰 비교·다일 이력을 넣어 만든 테스트 데이터."""
    sample = json.loads(Path("/workspace/tmp/ct2/gear.json").read_text(encoding="utf-8"))
    status = json.loads(Path("/workspace/tmp/ct2/status.json").read_text(encoding="utf-8"))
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


if __name__ == "__main__":
    unittest.main()
