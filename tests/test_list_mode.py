#!/usr/bin/env python3
"""목록 페이지 중심 전체 수집 전환(2026-12-21) 테스트.

- 고도몰 검색 목록: 할인율(%) 제거한 판매가·정가(취소선)·품절 아이콘
- 퍼스트몰 목록: 품절(SOLD OUT)·배송비(.besong) 표시 읽기
- 목록 데이터만으로 상품 항목 만들기: spec_source=list, 옵션 비움, 몰 기본 배송비(shipping_estimated)
- 몰 기본 배송비 정책: 무료·기준금액 이상 무료·미표시·목록 표시값 우선
- 가격을 읽지 못한 후보는 버리고 0건이면 오류
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
import collector  # noqa: E402


JJANG_LIST = """
<ul>
  <li>
    <div class="item_cont">
      <div class="item_photo_box">
        <a href="../goods/goods_view.php?goodsNo=358"><img src="https://cdn.example/358_main.jpg" /></a>
      </div>
      <div class="item_info_cont">
        <div class="item_tit_box">
          <span class="item_brand"><strong>[짱베이스볼]</strong></span>
          <a href="../goods/goods_view.php?goodsNo=358"><strong class="item_name">아디다스 야구화 테스트</strong></a>
        </div>
        <div class="item_money_box">
          <span class="jj_old"><del>6,000원</del></span>
          <strong class="item_price"><span class="jj_pct">35%</span> <span style="">3,900원 </span></strong>
        </div>
        <div class="item_icon_box"></div>
      </div>
    </div>
  </li>
  <li>
    <div class="item_cont">
      <div class="item_photo_box">
        <a href="../goods/goods_view.php?goodsNo=500"><img src="https://cdn.example/500_main.jpg" /></a>
      </div>
      <div class="item_info_cont">
        <div class="item_tit_box">
          <a href="../goods/goods_view.php?goodsNo=500"><strong class="item_name">품절 테스트 글러브</strong></a>
        </div>
        <div class="item_money_box">
          <strong class="item_price"><span>120,000원</span></strong>
        </div>
        <div class="item_icon_box"><img src="/data/icon/goods_icon/icon_soldout.gif" alt="품절" /></div>
      </div>
    </div>
  </li>
</ul>
"""

YAGOOSHOP_LIST = """
<div class="item_cont">
  <div class="item_photo_box"><a href="../goods/goods_view.php?goodsNo=1000000089"><img src="https://cdn.example/a.jpg" /></a></div>
  <div class="item_info_cont">
    <div class="item_tit_box"><a href="../goods/goods_view.php?goodsNo=1000000089"><strong class="item_name">웨이트레이드 알로이 야구 배트</strong></a></div>
    <div class="item_money_box">
      <strong class="item_price"><span style=""><em>320,000</em>원 </span></strong>
      <del style="color:#888;"><em>399,000</em>원 </del>
      <span class="item_dc_per">20%</span>
    </div>
    <div class="item_icon_box"></div>
  </div>
</div>
"""

FIRSTMALL_LIST = """
<ul>
<li class="goods_list_style1">
  <div class="item_img_area"><a href="/goods/view?no=9554"><img src="/data/goods/9554_list.jpg" alt="" /></a></div>
  <ul class="item_info_area">
    <li class="goods_name_area">
      <span class="brand_name">미즈노</span>
      <a href="/goods/view?no=9554"><span class="name">미즈노 포인트 인조잔디화 262001 야구화</span></a>
    </li>
    <li class="goods_price_area">
      <span class="sale_price"><b class="num">98,100</b>&#x20a9;</span>
      <span class="consumer_price"><span class="num">109,000</span>&#x20a9;</span>
    </li>
    <li class="goods_besong_area"><span class="besong">무료배송</span></li>
  </ul>
</li>
<li class="goods_list_style1">
  <div class="item_img_area"><a href="/goods/view?no=9269"><img src="/data/goods/9269_list.jpg" alt="" /></a>
    <span class="status_style type1"><em>SOLD OUT!</em></span></div>
  <ul class="item_info_area">
    <li class="goods_name_area"><a href="/goods/view?no=9269"><span class="name">품절 배트</span></a></li>
    <li class="goods_price_area"><span class="sale_price"><b class="num">88,000</b>&#x20a9;</span></li>
  </ul>
</li>
</ul>
"""


class ListParserTests(unittest.TestCase):
    def test_godomall_discount_percent_and_original_price(self):
        rows = collector.parse_search_page(JJANG_LIST, "jjangbaseball", collector.MALLS["jjangbaseball"])
        self.assertEqual(len(rows), 2)
        r = rows[0]
        self.assertEqual(r["goods_no"], "358")
        self.assertEqual(r["name"], "아디다스 야구화 테스트")
        self.assertEqual(r["list_price"], 3900)       # '35%' 를 가격으로 읽지 않는다
        self.assertEqual(r["list_price_orig"], 6000)  # 취소선 정가
        self.assertEqual(r["list_brand"], "짱베이스볼")
        self.assertFalse(r["sold_out"])
        self.assertTrue(rows[1]["sold_out"])           # .item_icon_box img[alt=품절]
        self.assertIsNone(rows[1]["list_price_orig"])

    def test_yagooshop_del_original_price(self):
        rows = collector.parse_search_page(YAGOOSHOP_LIST, "yagooshop", collector.MALLS["yagooshop"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["list_price"], 320000)
        self.assertEqual(rows[0]["list_price_orig"], 399000)

    def test_firstmall_soldout_and_shipping_badge(self):
        rows = collector.parse_firstmall_list(FIRSTMALL_LIST, "baseballm", collector.MALLS["baseballm"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["besong"], "무료배송")
        self.assertFalse(rows[0]["sold_out"])
        self.assertTrue(rows[1]["sold_out"])
        self.assertEqual(rows[1]["besong"], "")


class ListOnlyItemTests(unittest.TestCase):
    def _cand(self, price=3900, orig=6000, **kw):
        c = {"goods_no": "358", "name": "아디다스 아디제로 징스파이크 야구화", "url":
             "https://www.jjangbaseball.com/goods/goods_view.php?goodsNo=358", "list_price": price,
             "list_price_orig": orig, "image": "https://cdn.example/a.jpg", "list_brand": "아디다스",
             "sold_out": False}
        c.update(kw)
        return c

    def test_list_detail_from_mall_policy(self):
        d = collector._list_detail("jjangbaseball", collector.MALLS["jjangbaseball"], self._cand())
        self.assertEqual(d["spec_source"], "list")
        self.assertEqual(d["price"], 3900)
        self.assertEqual(d["list_price"], 6000)
        self.assertEqual(d["shipping_base_fee"], 2800)
        self.assertEqual(d["free_threshold"], 49000)
        self.assertEqual(d["shipping_fee"], 2800)  # 3,900 < 49,000
        self.assertTrue(d["shipping_estimated"])
        self.assertIn("(몰 기본)", d["shipping_note"])
        self.assertEqual(d["options"], [])
        # 기준금액 이상이면 배송비 0원
        d2 = collector._list_detail("jjangbaseball", collector.MALLS["jjangbaseball"], self._cand(price=60000, orig=62000))
        self.assertEqual(d2["shipping_fee"], 0)
        self.assertIn("49,000원 이상 무료", d2["shipping_note"])

    def test_free_and_unknown_and_list_only_malls(self):
        d = collector._list_detail("wilson", collector.MALLS["wilson"],
                                   self._cand(price=430000, orig=470000))
        self.assertEqual(d["shipping_fee"], 0)
        self.assertIn("무료배송", d["shipping_note"])
        self.assertTrue(d["shipping_estimated"])
        du = collector._list_detail("baseballds", collector.MALLS["baseballds"], self._cand())
        self.assertTrue(du["shipping_unknown"])
        self.assertIn("배송비 미표시", du["shipping_note"])
        # 베이스볼엠: 목록 .besong 무료배송은 그대로 쓰고, 없으면 미확인(유료 배송비는 상품별 상이)
        df = collector._list_detail("baseballm", collector.MALLS["baseballm"], self._cand(besong="무료배송"))
        self.assertEqual(df["shipping_fee"], 0)
        self.assertEqual(df["shipping_note"], "무료배송")
        self.assertFalse(df["shipping_estimated"])
        dn = collector._list_detail("baseballm", collector.MALLS["baseballm"], self._cand(besong=""))
        self.assertTrue(dn["shipping_unknown"])
        # 혼합 몰은 몰 기본 정책 + '상품별 상이' 문구
        dm = collector._list_detail("yagumania", collector.MALLS["yagumania"], self._cand(price=40000))
        self.assertEqual(dm["shipping_fee"], 3000)
        self.assertIn("상품별 상이", dm["shipping_note"])

    def test_make_item_from_list_only(self):
        cat = next(c for c in collector.CATEGORIES if c["key"] == "glove")
        cand = self._cand(price=132000, orig=220000,
                          name="제트 BPGK-5530 11.5인치 유소년 투수 올라운드 글러브 블랙/블루",
                          url="https://www.jjangbaseball.com/goods/goods_view.php?goodsNo=1", goods_no="1")
        d = collector._list_detail("jjangbaseball", collector.MALLS["jjangbaseball"], cand)
        it = collector._make_item("jjangbaseball", collector.MALLS["jjangbaseball"], cat, cand, d,
                                  "2026-12-21T22:00:00+09:00")
        self.assertEqual(it["spec_source"], "list")
        self.assertTrue(it["shipping_estimated"])
        self.assertEqual(it["options"], [])
        self.assertEqual(it["extra_options"], [])
        self.assertFalse(it["has_option_surcharge"])
        self.assertEqual(it["total"], 132000)            # 132,000 >= 49,000 → 무료배송
        self.assertEqual(it["discount_pct"], 40)
        self.assertEqual(it["age_group"], "유소년")
        self.assertEqual(it["attrs"]["glove_position"], "투수·올라운드")
        self.assertEqual(it["attrs"]["glove_material"], "미표기")  # 상세 설명 없이 이름 기반만

    def test_items_from_candidates_skips_missing_price(self):
        cat = next(c for c in collector.CATEGORIES if c["key"] == "glove")
        cands = [self._cand(price=None, orig=None, goods_no="1"), self._cand(goods_no="2")]
        items, missing = collector._items_from_candidates("jjangbaseball", collector.MALLS["jjangbaseball"],
                                                          cat, cands, 10, "2026-12-21T22:00:00+09:00")
        self.assertEqual(len(items), 1)
        self.assertEqual(missing, 1)
        self.assertEqual(items[0]["goods_no"], "2")


if __name__ == "__main__":
    unittest.main()
