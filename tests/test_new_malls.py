#!/usr/bin/env python3
"""신규 9몰 확장(2026-12-21) 골든 테스트.

- 카페24 모바일 prdList 스킨(왓베이스볼·야구홀릭) 목록 파서
- 카페24 모바일 카테고리 목록(이데스포츠·스카이라인) 파서
- 골드볼파크(고도몰5) 상세 가격 fallback(set_goods_price)
- 베이스볼엠(퍼스트몰) 목록·상세 파서
- 윌슨 코리아 자체몰 목록·상세 파서 및 품목 분류
- 카페24 상세 공통화(배송 비용 문구·2단 옵션·버튼형 옵션·품절)
- 챌린지(봇 차단) 감지·robots.txt 차단 시 몰 단위 SkipMall
- 공식몰 is_official 필드
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
import collector  # noqa: E402


WHATBASEBALL_LIST = """
<ul class="prdList grid2">
  <li class="item xans-record-" id="anchorBoxId_16846">
    <div class="thumbnail"><div class="prdImg">
      <a href="/product/ssk-bs6309r/16846/category/1997/display/1/"><img src="//m.whatbaseball.com/web/product/medium/202612/a.jpg"></a>
    </div></div>
    <div class="description">
      <strong class="name"><a href="/product/ssk-bs6309r/16846/category/1997/display/1/"><span class="title displaynone"> :</span> SSK BS6309R 교체형 징스파이크</a></strong>
      <ul class="xans-element- xans-search xans-search-listitem spec">
        <li class="xans-record-"><strong class="title displaynone"><span>상품요약정보</span> :</strong> <span>매장 DP 상품</span></li>
        <li class="xans-record-"><strong class="title displaynone"><span>판매가</span> :</strong> <span>39,000원</span></li>
        <li class="xans-record-"><strong class="title displaynone"><span>소비자가</span> :</strong> <span>99,000원</span></li>
      </ul>
    </div>
  </li>
</ul>
"""

YAGUHOLIC_LIST = """
<ul class="prdList grid2">
  <li class="item xans-record-" id="anchorBoxId_25934">
    <div class="thumbnail"><a href="/product/detail.html?product_no=25934&cate_no=125&display_group=1#start">
      <img src="//m.yaguholic.com/web/product/medium/202611/b.png"></a></div>
    <div class="description">
      <p class="name"><a href="/product/detail.html?product_no=25934&cate_no=125&display_group=1#start"><span class="title displaynone"> :</span> SSK 프로엣지 RIG UP 20 징 야구화</a></p>
      <ul class="xans-element- xans-search xans-search-listitem">
        <li class="xans-record-"><strong class="title displaynone"><span>제조사</span> :</strong> <span>SSK(사사키)</span></li>
        <li class="xans-record-"><strong class="title displaynone"><span>소비자가</span> :</strong> <span>176,000원</span></li>
        <li class="xans-record-"><strong class="title displaynone"><span>판매가</span> :</strong> <span>176,000원</span></li>
      </ul>
    </div>
  </li>
</ul>
"""

SKYLINE_LIST = """
<ul class="prdList grid4">
  <li class="swiper-slide xans-record-" id="anchorBoxId_6213">
    <div class="thumbnail"><div class="prdImg"><a href="/product/ssk-superpro-z0410/6213/category/602/display/1/">
      <img src="//skylinebaseball.com/web/product/medium/202612/c.jpg"></a></div></div>
    <div class="description" ec-data-custom="" ec-data-price="159000">
      <strong class="name"><a href="/product/ssk-superpro-z0410/6213/category/602/display/1/"><span class="title displaynone"><span>상품명</span> :</span> <span>SSK | Superpro Z0410 올라운드 11.75인치</span></a></strong>
      <ul class="spec nth01"><li class="display판매가"><strong class="title displaynone"><span>판매가</span> :</strong> <span>159,000원</span></li></ul>
    </div>
  </li>
  <li class="swiper-slide xans-record-" id="anchorBoxId_6201">
    <div class="thumbnail"><div class="prdImg"><a href="/product/soldout-item/6201/category/602/display/1/">
      <img src="//skylinebaseball.com/web/product/medium/202612/d.jpg"></a></div></div>
    <div class="description" ec-data-price="89000">
      <strong class="name"><a href="/product/soldout-item/6201/category/602/display/1/">SSK 품절 배트</a></strong>
      <ul class="spec nth01"><li class="display판매가"><span>89,000원</span></li></ul>
      <div class="promotion"><img src="//img.echosting.cafe24.com/design/skin/admin/ko_KR/ico_product_soldout.gif" class="icon_img" alt="품절"></div>
    </div>
  </li>
</ul>
"""

IDEESPORTS_LIST = """
<ul class="grid2">
  <li class="xans-record-">
    <div class="thumbnail"><a href="/product/detail.html?product_no=2795&cate_no=346&display_group=1">
      <img src="//m.ideesports.com/web/product/medium/202306/e.jpg"></a></div>
    <div class="information">
      <p class="name"><a href="/product/detail.html?product_no=2795&cate_no=346&display_group=1">FILA 선수모델 인조잔디화 00006 흰곤 야구화</a></p>
      <p class="icon"><img alt="품절" class="icon_img" src="//img.echosting.cafe24.com/design/common/icon_sellout.gif"></p>
      <p class="price">116,100<span>원</span></p>
      <p class="price sale displaynone"><span>원</span></p>
    </div>
  </li>
</ul>
"""

CAFE24_DETAIL_FREE_SHIPPING = """
<html><body>
<div class="xans-product-detail">
  <table>
    <tr><th>상품명</th><td>SSK 프로엣지 징 야구화</td></tr>
    <tr><th>소비자가</th><td>176,000원</td></tr>
    <tr><th>판매가</th><td>176,000원</td></tr>
    <tr><th>배송정보</th><td>배송 방법 : 택배 배송 비용 : 무료 배송 기간 : 1일 ~ 3일</td></tr>
  </table>
  <select name="option1" class="ProductOption0">
    <option value="*">- [필수] 옵션을 선택해 주세요 -</option>
    <option value="블랙">블랙</option>
  </select>
  <select name="option2" class="ProductOption0">
    <option value="*">- [필수] 옵션을 선택해 주세요 -</option>
    <option value="255" disabled="disabled">255</option>
    <option value="280">280</option>
  </select>
</div>
</body></html>
"""

CAFE24_DETAIL_PAID_SHIPPING = """
<html><body>
<div class="xans-product-detail">
  <table>
    <tr><th>판매가</th><td>159,000원</td></tr>
    <tr><th>배송정보</th><td>배송 방법 : 택배 배송 비용 : 3,000원 배송 기간 : 2일 ~ 7일</td></tr>
  </table>
  <select name="option1" class="ProductOption0">
    <option value="우투(LH)">우투(LH)</option>
    <option value="좌투(RH)" disabled="disabled">좌투(RH)</option>
  </select>
</div>
</body></html>
"""

CAFE24_DETAIL_BUTTON_OPTS_SOLDOUT = """
<html><body>
<div class="xans-product-detail">
  <table>
    <tr><th>판매가</th><td>116,100원</td></tr>
    <tr><th>배송비</th><td>무료</td></tr>
  </table>
  <ul class="ec-product-button">
    <li class="" option_value="250"><a href="#none"><span>250</span></a></li>
    <li class="soldout" option_value="275"><a href="#none"><span>275</span></a></li>
  </ul>
  <div class="btnArea type3 displaynone"><button class="btnSubmit">품절</button></div>
  <div class="btnArea type3"><button type="button" class="btnSubmit">SOLD OUT</button></div>
</div>
</body></html>
"""

GOLDBALL_DETAIL = """
<html><body>
<div class="item_price_cont">
  <input type="hidden" name="set_goods_price" value="119000" />
  <input type="hidden" id="set_goods_fixedPrice" name="set_goods_fixedPrice" value="119000.00" />
</div>
<div class="item_add_option_box">
  <select name="optionSnoInput">
    <option value="">= 옵션 : 가격 =</option>
    <option value="15029||0||||14^|^250">250</option>
    <option value="15030||0||||15^|^255">255</option>
  </select>
</div>
<div class="delivery_cont">기본배송료는 3,000원 이며 50,000원 이상 구매 시 무료 배송</div>
<div class="delivery_layer">
  <ul>
    <li>0원 이상 ~ 50,000원 미만 3,000원</li>
    <li>50,000원 이상 0원</li>
  </ul>
</div>
</body></html>
"""

FIRSTMALL_LIST = """
<ul>
<li class="goods_list_style1">
  <div class="item_img_area">
    <a href="/goods/view?no=9554"><img src="/data/goods/1/2026/04/9554_list.jpg" alt="" /></a>
  </div>
  <ul class="item_info_area">
    <li class="goods_name_area">
      <span class="brand_name">미즈노</span>
      <a href="/goods/view?no=9554"><span class="name">미즈노 포인트 인조잔디화 262001 야구화</span></a>
    </li>
    <li class="goods_price_area">
      <span class="sale_price"><b class="num">98,100</b>&#x20a9;</span>
      <span class="consumer_price"><span class="num">109,000</span>&#x20a9;</span>
      <span class="discount_rate"><b class="num">10</b>%</span>
    </li>
    <li class="goods_besong_area"><span class="besong">무료배송</span></li>
  </ul>
</li>
</ul>
"""

FIRSTMALL_DETAIL = """
<html><body>
<div class="goods_spec_sections">
  <ul>
    <li class="th"><span>브랜드</span></li>
    <li><a href="./brand?code=0048">미즈노</a></li>
  </ul>
  <p class="dst_th_size"><s><span class="num">109,000</span></s>&#x20a9;</p>
  <p class="sale_price"><span class="num">98,100</span><span class="price_won">&#x20a9;</span></p>
</div>
<select name="viewOptions[]" id="0">
  <option value="">- 사이즈 선택 -</option>
  <option value="260" price="98100.00" consumer_price="109000.00" opt1="260" class="soldout">260 (품절)</option>
  <option value="275" price="98100.00" consumer_price="109000.00" opt1="275" class="">275</option>
</select>
<ul class="detail_spec_table sub shipping_set_area"><li><div class="std">무료배송</div></li></ul>
<div class="goods_description">상품 설명 텍스트</div>
</body></html>
"""

WILSON_LIST_FRAGMENT = """
<li><div class="box  " data-product-code="14038">
  <div class="img"><div class="prdimg swiper"><div class="swiper-slide chg"><a href="https://kr.wilson.com/shop/detail.php?pno=AAA&ctype=1&cno1=1072">
    <img src="https://cdn.kr.wilson.com/_data/product/a_w600.webp" alt=""></a></div></div>
    <div class="soldout">SOLD OUT</div>
  </div>
  <div class="info">
    <p class="name"><a href="https://kr.wilson.com/shop/detail.php?pno=AAA&ctype=1&cno1=1072">윌슨 2026 CLASSIC A2000 1789 11.5" 내야수 글러브</a></p>
    <div class="price"><a href="https://kr.wilson.com/shop/detail.php?pno=AAA&ctype=1&cno1=1072">
      <div class="prc_after"><p class="sell sell text">₩<span>430,000</span></p></div>
      <div class="prc_before"><p class="sell sell text">₩<span>470,000</span></p></div>
    </a></div>
  </div>
</div></li>
<li><div class="box out" data-product-code="11014">
  <div class="img"><div class="prdimg"><div class="swiper-slide chg"><a href="https://kr.wilson.com/shop/detail.php?pno=BBB&ctype=1&cno1=1072">
    <img src="https://cdn.kr.wilson.com/_data/product/b_w600.webp" alt=""></a></div></div></div>
  <div class="info">
    <p class="name"><a href="https://kr.wilson.com/shop/detail.php?pno=BBB&ctype=1&cno1=1072">이보쉴드 게임 데이 더플백</a></p>
    <div class="price"><div class="prc_after"><p class="sell sell text">₩<span>140,000</span></p></div></div>
  </div>
</div></li>
"""

WILSON_DETAIL = """
<html><body>
<div class="price_top"><div class="price">
  <span class="discount discount">₩<strong>470,000</strong></span>
  <span class="sell sell">₩<strong>430,000</strong></span>
</div></div>
<ul class="opt_detail">
  <ul class="text_option"><li><a class="optChipSet1" onclick="selectOptionChip(1, '우투::0::0::35204::cpx0::0', this);return false;">우투</a></li></ul>
</ul>
<div class="detail_info">특징 1957년에 출시된 A2000은 프로스탁 가죽을 사용합니다.</div>
<div class="prd_detail_info">상품 고시정보 소재 : 소가죽</div>
</body></html>
"""


class NewMallListParserTests(unittest.TestCase):
    def test_whatbaseball_list(self):
        rows = collector.parse_cafe24_prdlist_search(WHATBASEBALL_LIST, "whatbaseball", collector.MALLS["whatbaseball"])
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["goods_no"], "16846")
        self.assertEqual(r["name"], "SSK BS6309R 교체형 징스파이크")
        self.assertEqual(r["list_price"], 39000)
        self.assertEqual(r["list_price_orig"], 99000)
        self.assertEqual(r["url"], "https://m.whatbaseball.com/product/ssk-bs6309r/16846/category/1997/display/1/")
        self.assertTrue(r["image"].startswith("https://m.whatbaseball.com/web/product/medium/"))

    def test_yaguholic_list(self):
        rows = collector.parse_cafe24_prdlist_search(YAGUHOLIC_LIST, "yaguholic", collector.MALLS["yaguholic"])
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["goods_no"], "25934")
        self.assertEqual(r["name"], "SSK 프로엣지 RIG UP 20 징 야구화")
        self.assertEqual(r["list_price"], 176000)
        self.assertEqual(r["list_price_orig"], 176000)
        self.assertEqual(r["list_brand"], "SSK(사사키)")
        self.assertIn("product_no=25934", r["url"])

    def test_skyline_list(self):
        rows = collector.parse_cafe24_category_list(SKYLINE_LIST, "skyline", collector.MALLS["skyline"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["goods_no"], "6213")
        self.assertEqual(rows[0]["name"], "SSK | Superpro Z0410 올라운드 11.75인치")  # '상품명 :' 접두 제거
        self.assertEqual(rows[0]["list_price"], 159000)
        self.assertFalse(rows[0]["sold_out"])
        self.assertTrue(rows[1]["sold_out"])
        self.assertEqual(rows[1]["list_price"], 89000)

    def test_ideesports_list(self):
        rows = collector.parse_cafe24_category_list(IDEESPORTS_LIST, "ideesports", collector.MALLS["ideesports"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["goods_no"], "2795")
        self.assertEqual(rows[0]["list_price"], 116100)
        self.assertTrue(rows[0]["sold_out"])

    def test_firstmall_list(self):
        rows = collector.parse_firstmall_list(FIRSTMALL_LIST, "baseballm", collector.MALLS["baseballm"])
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["goods_no"], "9554")
        self.assertEqual(r["name"], "미즈노 포인트 인조잔디화 262001 야구화")
        self.assertEqual(r["list_price"], 98100)
        self.assertEqual(r["list_price_orig"], 109000)
        self.assertEqual(r["list_brand"], "미즈노")
        self.assertEqual(r["url"], "https://baseballm.com/goods/view?no=9554")

    def test_wilson_list_and_fragment(self):
        rows = collector.parse_wilson_list(WILSON_LIST_FRAGMENT, "wilson", collector.MALLS["wilson"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["goods_no"], "14038")
        self.assertEqual(rows[0]["list_price"], 430000)
        self.assertEqual(rows[0]["list_price_orig"], 470000)
        self.assertFalse(rows[0]["sold_out"])  # .soldout div 는 숨김 표시일 뿐, .box.out 만 품절
        self.assertTrue(rows[1]["sold_out"])   # .box.out


class NewMallDetailParserTests(unittest.TestCase):
    def test_cafe24_free_shipping_and_two_level_options(self):
        d = collector.parse_yaguland_detail(CAFE24_DETAIL_FREE_SHIPPING)
        self.assertEqual(d["price"], 176000)
        self.assertEqual(d["shipping_fee"], 0)
        self.assertEqual(d["shipping_note"], "무료배송")
        # 2단 옵션: option2 의 disabled 는 다른 옵션 선택 전 잠금일 수 있어 품절로 단정하지 않는다.
        # 사이즈가 주 옵션(options)으로, 색상은 option_groups 로 분리된다.
        self.assertEqual(d["options"], ["255", "280"])
        self.assertEqual(d["option_groups"], [["블랙"]])
        self.assertEqual(d["soldout_options"], [])
        self.assertFalse(d["sold_out"])

    def test_cafe24_paid_shipping_and_single_select_disabled(self):
        d = collector.parse_yaguland_detail(CAFE24_DETAIL_PAID_SHIPPING)
        self.assertEqual(d["price"], 159000)
        self.assertEqual(d["shipping_fee"], 3000)
        self.assertEqual(d["shipping_note"], "배송비 3,000원")
        self.assertEqual(d["options"], ["우투(LH)"])
        self.assertEqual(d["soldout_options"], ["좌투(RH)"])

    def test_cafe24_threshold_shipping(self):
        html = """
        <html><body><div class="xans-product-detail"><table>
          <tr><th>소비자가</th><td>119,000원</td></tr>
          <tr><th>판매가</th><td>107,100원</td></tr>
          <tr><th>배송비</th><td>3,000원 (70,000원 이상 구매 시 무료)</td></tr>
        </table></div></body></html>
        """
        d = collector.parse_yaguland_detail(html)
        self.assertEqual(d["free_threshold"], 70000)
        self.assertEqual(d["shipping_base_fee"], 3000)
        self.assertEqual(d["shipping_fee"], 0)  # 107,100 >= 70,000 → 무료
        self.assertEqual(d["shipping_note"], "70,000원 이상 무료배송")
        low = html.replace("107,100원", "47,000원").replace("119,000원", "50,000원")
        d2 = collector.parse_yaguland_detail(low)
        self.assertEqual(d2["shipping_fee"], 3000)
        self.assertEqual(d2["shipping_note"], "기본 3,000원 · 70,000원 이상 무료배송")

    def test_cafe24_button_options_and_soldout(self):
        d = collector.parse_yaguland_detail(CAFE24_DETAIL_BUTTON_OPTS_SOLDOUT)
        self.assertEqual(d["options"], ["250"])
        self.assertEqual(d["soldout_options"], ["275"])
        self.assertTrue(d["sold_out"])

    def test_godomall5_set_goods_price(self):
        d = collector.parse_detail_page(GOLDBALL_DETAIL)
        self.assertEqual(d["price"], 119000)
        self.assertEqual(d["options"], ["250", "255"])
        # 50,000원 이상 무료배송(119,000원 상품은 배송비 0)
        self.assertEqual(d["free_threshold"], 50000)
        self.assertEqual(d["shipping_base_fee"], 3000)
        self.assertEqual(d["shipping_fee"], 0)

    def test_firstmall_detail(self):
        d = collector.parse_firstmall_detail(FIRSTMALL_DETAIL)
        self.assertEqual(d["price"], 98100)
        self.assertEqual(d["list_price"], 109000)
        self.assertEqual(d["brand"], "미즈노")
        self.assertEqual(d["options"], ["275"])
        self.assertEqual(d["soldout_options"], ["260"])
        self.assertEqual(d["shipping_fee"], 0)
        self.assertEqual(d["shipping_note"], "무료배송")
        self.assertFalse(d["shipping_unknown"])

    def test_wilson_detail(self):
        d = collector.parse_wilson_detail(WILSON_DETAIL)
        self.assertEqual(d["price"], 430000)
        self.assertEqual(d["list_price"], 470000)
        self.assertEqual(d["options"], ["우투"])
        self.assertEqual(d["shipping_fee"], 0)
        self.assertEqual(d["shipping_note"], "무료배송")
        self.assertIn("소가죽", d["desc_text"])

    def test_wilson_category_of(self):
        cases = [
            ("윌슨 2026 CLASSIC A2000 1789 11.5\" 내야수 글러브", "glove"),
            ("윌슨 A360 31.5\" 포수 미트", "glove"),
            ("이보쉴드 슬라이딩 미트 2.0", "protector"),
            ("이보쉴드 게임 데이 더플백", "etc"),
            ("윌슨 야구 글러브 주머니", "etc"),
            ("드마리니 배트가방 1입", "etc"),
            ("윌슨 배트링", "bat"),
        ]
        for name, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(collector.wilson_category_of(name), expected)


class OfficialAndSkipTests(unittest.TestCase):
    def test_is_official_flag(self):
        cat = next(c for c in collector.CATEGORIES if c["key"] == "glove")
        cand = {"goods_no": "14038", "name": "윌슨 2026 CLASSIC A2000 1789 11.5\" 내야수 글러브",
                "url": "https://kr.wilson.com/shop/detail.php?pno=AAA", "list_price": 430000,
                "image": "", "list_brand": "", "sold_out": False}
        detail = {"price": 430000, "list_price": 430000, "shipping_fee": 0, "shipping_note": "무료배송",
                  "options": ["우투"], "soldout_options": [], "desc_text": ""}
        it = collector._make_item("wilson", collector.MALLS["wilson"], cat, cand, detail, "2026-12-21T22:00:00+09:00")
        self.assertTrue(it["is_official"])
        self.assertEqual(it["mall_name"], "윌슨 코리아")
        it2 = collector._make_item("jjangbaseball", collector.MALLS["jjangbaseball"], cat, cand, detail,
                                   "2026-12-21T22:00:00+09:00")
        self.assertFalse(it2["is_official"])

    def test_challenge_detection(self):
        class Resp:
            def __init__(self, status, url, body):
                self.status_code = status
                self.url = url
                self.content = body.encode("utf-8")

        self.assertIn("카페24", collector._challenge_reason(Resp(200, "https://veritas-hub.cafe24.com/challenge?auth=x", "<html></html>")))
        self.assertIn("카페24", collector._challenge_reason(Resp(200, "https://m.yagumania.net/", "<script>var slowAES=1</script>")))
        self.assertIn("Cloudflare", collector._challenge_reason(Resp(403, "https://x.com/", "<title>Just a moment...</title>")))
        self.assertIn("429", collector._challenge_reason(Resp(429, "https://x.com/", "Too Many Requests")))
        self.assertIsNone(collector._challenge_reason(Resp(200, "https://m.yagumania.net/product/search.html", "<html>상품</html>")))

    def test_robots_block_skips_mall(self):
        class FakeFetcher:
            def __init__(self, status, text):
                self.status, self.text = status, text

            def fetch_raw(self, url, headers=None):
                return self.status, self.text

        blocked = FakeFetcher(200, "User-agent: *\nDisallow: /\n")
        ok, why = collector.robots_allows(blocked, collector.MALLS["baseballm"])
        self.assertFalse(ok)
        self.assertIn("robots.txt", why)
        allowed = FakeFetcher(200, "User-agent: *\nDisallow: /admin\nAllow: /\n")
        ok2, _ = collector.robots_allows(allowed, collector.MALLS["baseballm"])
        self.assertTrue(ok2)
        # robots.txt 없음(404) → 허용
        ok3, _ = collector.robots_allows(FakeFetcher(404, "not found"), collector.MALLS["skyline"])
        self.assertTrue(ok3)
        # 경로별 차단: 목록 경로가 Disallow 면 차단
        probe_blocked = FakeFetcher(200, "User-agent: *\nDisallow: /product/\n")
        ok4, why4 = collector.robots_allows(probe_blocked, collector.MALLS["yagumania"])
        self.assertFalse(ok4)
        self.assertIn("/product/search.html", why4)


class ReviewFollowupTests(unittest.TestCase):
    def test_wilson_pattern_codes(self):
        self.assertEqual(collector.wilson_pattern_codes('윌슨 2026 CLASSIC A2000 1789 11.5" 내야수 글러브'), {'A2000-1789'})
        self.assertEqual(collector.wilson_pattern_codes('윌슨 2026 A2000 SC 1786 11.5" 내야수 글러브'), {'A2000-1786'})
        self.assertEqual(collector.wilson_pattern_codes('윌슨 2026 KOR A2K 1799 12.75" 외야수 글러브'), {'A2K-1799'})
        self.assertEqual(collector.wilson_pattern_codes('윌슨 A360 31.5" 포수 미트'), set())
        self.assertEqual(collector.wilson_pattern_codes('윌슨 A500 11" 내야수 글러브'), set())

    def test_official_only_matched_by_code(self):
        base = {"category": "글러브", "category_key": "glove", "price": 100000, "total": 100000,
                "options": [], "soldout_options": [], "stale": False, "shipping_unknown": False}
        official = dict(base, id="wilson:1", mall="wilson", name='윌슨 프로스탁 내야수 글러브 11.5인치',
                        brand="", is_official=True)
        # 코드가 없는 같은 이름·토큰의 편집숍 상품은 공식몰과 묶지 않는다(토큰 매칭 제외)
        shop_tokens = dict(base, id="jjangbaseball:2", mall="jjangbaseball", name='윌슨 프로스탁 내야수 글러브 11.5인치',
                           brand="", is_official=False)
        items = [official, shop_tokens]
        collector.assign_product_groups(items)
        self.assertNotEqual(items[0]["group_id"], items[1]["group_id"])
        # 둘 다 비공식몰이면 기존처럼 토큰 매칭으로 묶인다
        a = dict(official, id="yaguland:9", mall="yaguland", is_official=False)
        b = dict(shop_tokens)
        items_t = [a, b]
        collector.assign_product_groups(items_t)
        self.assertEqual(items_t[0]["group_id"], items_t[1]["group_id"])
        # 윌슨 '라인-패턴' 코드가 같으면 다른 몰과 묶인다
        shop_code = dict(base, id="yaguland:3", mall="yaguland", name='윌슨 A2000 1789 11.5인치 내야 글러브',
                         brand="윌슨", is_official=False)
        items2 = [dict(official, id="wilson:10", name='윌슨 2026 CLASSIC A2000 1789 11.5" 내야수 글러브'), shop_code]
        collector.assign_product_groups(items2)
        self.assertEqual(items2[0]["group_id"], items2[1]["group_id"])
        self.assertEqual(items2[0]["group_id"], "glove:A2000-1789")

    def test_stale_max_age_72h(self):
        from datetime import timedelta
        now = collector.now_kst()
        fresh = {"collected_at": (now - timedelta(hours=10)).isoformat(timespec="seconds")}
        old = {"collected_at": (now - timedelta(hours=100)).isoformat(timespec="seconds")}
        old2 = {"collected_at": (now - timedelta(days=4)).isoformat(timespec="seconds")}
        self.assertTrue(collector._young_enough(fresh, now))
        self.assertFalse(collector._young_enough(old, now))
        self.assertFalse(collector._young_enough(old2, now))
        self.assertFalse(collector._young_enough({}, now))

    def test_challenge_reason_cf_mitigated_header(self):
        class Resp:
            def __init__(self, status, url, body, headers=None):
                self.status_code = status
                self.url = url
                self.content = body.encode("utf-8")
                self.headers = headers or {}
        r = Resp(200, "https://x.com/", "<html>ok</html>", {"cf-mitigated": "challenge"})
        self.assertIn("Cloudflare", collector._challenge_reason(r))
        # 정상 상품 페이지(큰 본문)에 turnstile 위젯 문자열이 있어도 오탐하지 않는다
        big = "<html>" + ("가" * 20000) + "cf-turnstile challenges.cloudflare.com</html>"
        r2 = Resp(200, "https://x.com/", big)
        self.assertIsNone(collector._challenge_reason(r2))


if __name__ == "__main__":
    unittest.main()
